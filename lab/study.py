"""Five-site publication study. Keep the original paired-page pilot available."""
import fcntl
import json
import os
import tempfile
import time
from collections import defaultdict
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen
from uuid import uuid4

from .experiment import EditionParser, SESSIONS, fetch, wait_ready

CONTROLS = ("reference", "aiohttp")
SENSORS = ("snare", "extended")
TARGETS = CONTROLS + SENSORS + ("opencanary",)
PHASES = ("before", "middle", "restarted")
PATHS = ("/", "/release-notes", "/releases/1")


class Page(EditionParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.in_paragraph = False

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.in_paragraph = True
        if tag == "main" and dict(attrs).get("data-release") in ("1", "2"):
            super().handle_starttag(tag, attrs)

    def handle_data(self, data):
        if self.in_paragraph:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "p":
            self.in_paragraph = False


def visit(browser, site, path, phase, visitor):
    key = uuid4().hex
    req = Request(f"http://{site}{path}", headers={"X-Lab-Id": key})
    try:
        response = browser.open(req, timeout=10)
    except HTTPError as error:
        response = error
    with response:
        page = Page()
        page.feed(response.read().decode("utf-8", errors="replace"))
        return dict(id=key, site=site, phase=phase, visitor=visitor, path=path, method="GET",
                    sets_cookie=bool(response.headers.get_all("Set-Cookie")),
                    status=response.status, upstream=response.headers.get("X-Lab-Upstream"),
                    edition=page.edition, text=" ".join(" ".join(page.text).split()))


def events_by_request(events):
    by_id = defaultdict(list)
    for event in events:
        by_id[event["id"]].append(event)
    return by_id


def duplicate_counts(by_id):
    total = repeated = distinct_extras = 0
    for records in by_id.values():
        ids = [r["event_id"] for r in records if r.get("event_id")]
        distinct = len(set(ids))
        total += len(records) - 1
        repeated += len(ids) - distinct
        distinct_extras += max(0, distinct - 1)
    return dict(duplicates=total, repeated_event_ids=repeated,
                extra_distinct_events=distinct_extras,
                unclassified_duplicates=total - repeated - distinct_extras)


def reconcile(requests, events):
    by_id = events_by_request(events)
    eligible = [r for r in requests if r["upstream"]]
    matched = [r for r in eligible if r["id"] in by_id]
    sessions = defaultdict(set)
    visitors = defaultdict(set)
    complete = defaultdict(int)
    history = defaultdict(list)
    for row in matched:
        records = by_id[row["id"]]
        if len(records) == 1 and records[0]["session"]:
            sid = records[0]["session"]
            sessions[row["visitor"]].add(sid)
            visitors[sid].add(row["visitor"])
            complete[row["visitor"]] += 1
            history[row["visitor"]].append(sid)
    returning = {r["visitor"] for r in requests if r["visitor"].startswith("return-")}
    anonymous = sum(len(by_id[r["id"]]) == 1 and by_id[r["id"]][0].get("anonymous") is True
                    and by_id[r["id"]][0]["session"] is None for r in matched)
    valid = [v for v in returning if complete[v] == len(PHASES) * len(PATHS)]
    return dict(requests=len(requests), edge_only=len(requests)-len(eligible),
                eligible=len(eligible), matched=len(matched),
                coverage=len(matched)/len(eligible) if eligible else None,
                missing=[r["id"] for r in eligible if r["id"] not in by_id],
                **duplicate_counts(by_id),
                method_mismatches=sum(e["method"] != r["method"] for r in matched for e in by_id[r["id"]]),
                path_mismatches=sum(e["path"] != r["path"] for r in matched for e in by_id[r["id"]]),
                historical_matched=sum(r["path"] == PATHS[2] for r in matched),
                historical_eligible=sum(r["path"] == PATHS[2] for r in eligible),
                returning_sequences={v: dict(observations=len(history[v]), distinct_ids=len(sessions[v]),
                                             id_changes=sum(a != b for a, b in zip(history[v], history[v][1:])))
                                     for v in sorted(valid)},
                anonymous_requests=anonymous,
                returning=len(returning), complete_returning=len(valid),
                stable_returning_rate=sum(len(sessions[v]) == 1 for v in valid) / len(valid) if valid else None,
                stable_returning=sum(len(sessions[v]) == 1 for v in valid),
                shared_session_ids=sum(len(group) > 1 for group in visitors.values()))


def read_events(site, ids):
    with Path(f"/events/{site}/events.jsonl").open() as stream:
        for line in stream:
            if not line.endswith("\n"):
                break
            event = json.loads(line)
            key = event["headers"].get("x-lab-id")
            if key in ids:
                message = event["response_msg"]["response"]["message"]
                yield dict(id=key, event_id=event.get("event_id"), site=site, method=event["method"], path=event["path"],
                           publication_edition=event.get("publication_edition"),
                           anonymous=event.get("anonymous") is True, session=message.get("sess_uuid"))


def behavior(rows, expected):
    def correct(r):
        edition, text = expected[r["phase"], r["path"]]
        return r["status"] == 200 and (r["edition"], r["text"]) == (edition, text)

    return {phase: {path: sum(correct(r) for r in rows if r["phase"] == phase and r["path"] == path)
                    for path in PATHS} for phase in PHASES}


def save_rows(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def run(output, scenario):
    if scenario not in ("publication", "steady"):
        raise ValueError("SCENARIO must be publication or steady")
    for site in TARGETS:
        control = f"http://{site}-app:9000"
        wait_ready(control + "/health")
        fetch(control + "/reset", b"")
        wait_ready(f"http://{site}/", expected=None)

    browsers = {}
    rows = []
    for phase in PHASES:
        if phase == "middle" and scenario == "publication":
            fetch("http://extended-app:9000/publish", b"")
            for site in CONTROLS:
                fetch(f"http://{site}-app:8000/_publish", b"")
        if phase == "restarted":
            for site in TARGETS:
                fetch(f"http://{site}-app:9000/restart", b"")
        for site in TARGETS:
            for index in range(SESSIONS):
                visitor = f"return-{index}" if index < SESSIONS // 2 else f"{phase}-{index}"
                key = site, visitor
                if key not in browsers:
                    browsers[key] = build_opener(HTTPCookieProcessor(CookieJar()))
                for path in PATHS:
                    rows.append(visit(browsers[key], site, path, phase, visitor))

    supplied = os.environ.get("STUDY_DIRECTORY")
    if supplied and Path(supplied).name != supplied:
        raise ValueError("STUDY_DIRECTORY must be a run directory name")
    directory = output / supplied if supplied else Path(tempfile.mkdtemp(prefix=f"study-{scenario}-", dir=output))
    save_rows(directory / "requests.jsonl", rows)
    expected = {}
    for row in rows:
        if row["site"] != "reference":
            continue
        edition = 1 if scenario == "steady" or row["phase"] == "before" or row["path"] == PATHS[2] else 2
        key = row["phase"], row["path"]
        if row["status"] != 200 or row["edition"] != edition or not row["text"]:
            raise ValueError(f"Invalid reference at {key}")
        if expected.setdefault(key, (edition, row["text"])) != (edition, row["text"]):
            raise ValueError(f"Inconsistent reference at {key}")
    summary = {"scenario": scenario, "visitors_per_phase": SESSIONS, "behavior": {}, "telemetry": {}}
    deadline = time.monotonic() + 30
    while True:
        with urlopen("http://extended-app:9000/telemetry/pending", timeout=3) as response:
            pending = int(response.read())
        if pending == 0 or time.monotonic() >= deadline:
            break
        time.sleep(0.25)
    summary["extended_pending_at_collection"] = pending
    for site in TARGETS:
        subset = [r for r in rows if r["site"] == site]
        summary["behavior"][site] = behavior(subset, expected)
        # Keep denominators and observed editions visible even for fixed snapshots.
        breakdown = {}
        for phase in PHASES:
            breakdown[phase] = {}
            for path in PATHS:
                sample = [r for r in subset if r["phase"] == phase and r["path"] == path]
                editions = defaultdict(int)
                for row in sample:
                    editions[str(row["edition"])] += 1
                policy_phase = "before" if site in ("snare", "opencanary") else phase
                configured = expected[policy_phase, path]
                breakdown[phase][path] = dict(reads=len(sample), responses_setting_cookies=sum(r["sets_cookie"] for r in sample), expected_edition=expected[phase, path][0],
                                              configured_edition=configured[0],
                                              matches_configured_policy=sum(r["status"] == 200 and
                                                  (r["edition"], r["text"]) == configured for r in sample),
                                              observed_editions=dict(editions), http_200=sum(r["status"] == 200 for r in sample))
        summary.setdefault("observations", {})[site] = dict(
            publication_policy="fixed snapshot" if site in ("snare", "opencanary") else "publisher enabled",
            phases=breakdown)
        if site in SENSORS:
            events = list(read_events(site, {r["id"] for r in subset}))
            save_rows(directory / f"{site}-events.jsonl", events)
            summary["telemetry"][site] = reconcile(subset, events)
    summary["provenance"] = "provenance.json" if (directory / "provenance.json").is_file() else None
    (directory / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Saved results/{directory.name}/")


if __name__ == "__main__":
    output = Path("/results")
    with (output / ".experiment.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        run(output, os.environ.get("SCENARIO", "publication"))
