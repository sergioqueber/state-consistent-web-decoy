"""Separate origin-refresh study. Host runs isolated Compose projects."""
import hashlib
import json
import math
from itertools import product
from http.client import HTTPException
from datetime import datetime, timezone
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import CookieJar
from http.cookies import SimpleCookie
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import uuid4

from .experiment import fetch, wait_ready
from .performance import STACKS, sample_resources
from .provenance import ROOT, save
from .refresh_report import write_report
from .study import Page, save_rows

ORIGIN = "http://refresh-origin:8000"
PATHS = ("/", "/release-notes", "/releases/1", "/releases/2")


class LinkedPage(Page):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag == "a":
            self.links.append(dict(attrs).get("href"))


def browser(jar=None):
    return build_opener(HTTPCookieProcessor(CookieJar() if jar is None else jar))


def probe(visitor, site, path, method="GET"):
    start = time.monotonic()
    key = uuid4().hex
    row = dict(id=key, path=path, method=method, status=None, edition=None)
    try:
        req = Request(f"http://{site}{path}", method=method,
                      headers={"X-Lab-Observer": "1", "X-Lab-Id": key})
        try:
            response = visitor.open(req, timeout=3)
        except HTTPError as error:
            response = error
        with response:
            row["status"] = response.status
            # Stock can keep same-named cookies on several paths, so read what was issued, not the jar.
            cookies = SimpleCookie()
            for header in response.headers.get_all("Set-Cookie", []):
                cookies.load(header)
            if "sess_uuid" in cookies:
                row["issued_session_sha256"] = hashlib.sha256(cookies["sess_uuid"].value.encode()).hexdigest()
            body = response.read().decode("utf-8", errors="replace")
            if response.headers.get_content_type() == "application/json":
                row["body"] = json.loads(body)
            else:
                page = LinkedPage()
                page.feed(body)
                row.update(edition=page.edition, paragraphs=page.text, links=page.links)
    except (OSError, HTTPException, ValueError) as exc:
        row["error"] = str(exc)
    row["latency_ms"] = 1000 * (time.monotonic() - start)
    return row


def correct(row, reference):
    return (row["status"] == reference["status"] == 200 and row["edition"] == reference["edition"]
            and row.get("paragraphs") == reference.get("paragraphs"))


def returning_session_ids(requests):
    seen, phases = set(), {}
    for row in requests:
        if row["visitor"] != "returning":
            continue
        counts = phases.setdefault(row["phase"], dict(requests=0, new_ids=0))
        counts["requests"] += 1
        issued = row.get("issued_session_sha256")
        if issued and issued not in seen:
            seen.add(issued)
            counts["new_ids"] += 1
    return phases


def latency(rows):
    times = sorted(r["latency_ms"] for r in rows if r["status"] == 200 and "error" not in r)
    return dict(requests=len(rows), successes=len(times),
                transport_errors=sum("error" in r for r in rows),
                http_errors=sum((r["status"] or 0) >= 400 for r in rows),
                median_success_ms=statistics.median(times) if times else None,
                p95_success_ms=times[math.ceil(.95 * len(times))-1] if times else None)


def client(condition, scenario, output):
    site = "extended" if condition == "automatic" else "snare"
    publish = scenario == "publication"
    jars = {"returning": CookieJar(), "independent": CookieJar()}
    alice, bob, observer = browser(jars["returning"]), browser(jars["independent"]), browser()
    wait_ready(f"http://{site}/", expected=None)
    time.sleep(8)
    origin = "refresh-origin:8000"
    initial = [probe(observer, origin, p) for p in PATHS]
    before = [probe(observer, site, p) for p in PATHS]
    if (not all(correct(r, ref) for r, ref in zip(before[:3], initial[:3]))
            or before[-1]["status"] != 404):
        raise RuntimeError(f"Invalid starting snapshot: {before}")

    requests, workflows = [], []
    start = time.monotonic()
    phase = "before"

    def read(visitor, name, path, method="GET"):
        offset = time.monotonic() - start
        row = dict(visitor=name, phase=phase, offset_s=offset, **probe(visitor, site, path, method))
        requests.append(row)
        return row

    def browse(visitor, name):
        home = read(visitor, name, "/")
        notes = None
        link = None
        if home["status"] == 200 and "/release-notes" in home.get("links", []):
            notes = read(visitor, name, "/release-notes")
            link = next((h for h in notes.get("links", []) if h in PATHS[2:]), None)
        target = read(visitor, name, link) if link else None
        ok = bool(target and notes["status"] == 200 and notes["edition"] in (1, 2)
                  and link == f"/releases/{notes['edition']}" and correct(target, notes))
        workflows.append(dict(phase=phase, visitor=name, workflow="advertised-link", ok=ok,
                              request_ids=[r["id"] for r in (home, notes, target) if r]))
        return link if ok else None

    bookmark = browse(alice, "returning")
    if bookmark != "/releases/1":
        bookmark = None

    def selection(visitor, name, method, expected):
        row = read(visitor, name, "/reading-list/current", method)
        body = row.get("body")
        ok = row["status"] == 200 and isinstance(body, dict) and body.get("saved_edition", False) == expected
        token = next((c.value for c in jars[name] if c.name == "sess_uuid"), None)
        row["session_sha256"] = hashlib.sha256(token.encode()).hexdigest() if token else None
        ok = ok and token is not None
        workflows.append(dict(phase=phase, visitor=name, workflow="reading-list", expected=expected,
                              ok=ok, request_ids=[row["id"]]))
        return ok

    if site == "extended":
        selection(alice, "returning", "POST", 1)
        selection(bob, "independent", "GET", None)

    def visit_round():
        browse(browser(), "fresh")
        row = read(alice, "returning", bookmark) if bookmark else None
        workflows.append(dict(phase=phase, visitor="returning", workflow="bookmark",
                              ok=bool(row and correct(row, initial[2])),
                              request_ids=[row["id"]] if row else []))
        return [read(observer, "snapshot", p) for p in PATHS]

    def observe_for(seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            visit_round()
            time.sleep(.5)

    observe_for(5)
    traffic_before = json.loads(fetch(ORIGIN + "/_traffic"))
    if publish:
        fetch(ORIGIN + "/_break", b"")
        fetch(ORIGIN + "/_publish", b"")
    transition = time.monotonic()
    traffic_start_wall = time.time()
    recovered = first_complete = traffic_blocked = None
    blocked_changes = mixed = stale = moving_reads = 0
    reference = None
    try:
        while time.monotonic() - transition < 32:
            offset = time.monotonic() - transition
            if offset >= 12 and recovered is None:
                traffic_blocked = json.loads(fetch(ORIGIN + "/_traffic"))
                if publish:
                    fetch(ORIGIN + "/_recover", b"")
                recovered = time.monotonic() - transition
                if publish:
                    reference = [probe(observer, origin, p) for p in PATHS]
                    if [r["edition"] for r in reference] != [2, 2, 1, 2]:
                        raise RuntimeError("Origin failed publication")
            phase = "early" if recovered is None else "late"
            group = visit_round()
            editions = [r["edition"] for r in group]
            if publish and recovered is None and any(
                    r["status"] is not None and (r["status"], r["edition"], r.get("paragraphs")) !=
                    (old["status"], old["edition"], old.get("paragraphs")) for r, old in zip(group, before)):
                blocked_changes += 1
            mixed += int(None not in editions[:2] and editions[0] != editions[1])
            stale += sum(e == 1 for e in editions[:2])
            moving_reads += 2
            if reference and first_complete is None and all(correct(r, ref) for r, ref in zip(group, reference)):
                first_complete = time.monotonic() - transition
            time.sleep(.5)
        traffic = json.loads(fetch(ORIGIN + "/_traffic"))
        elapsed = time.monotonic() - transition
        traffic_end_wall = time.time()
        phase = "after"
        observe_for(5)
        if site == "extended":
            selection(alice, "returning", "GET", 1)
            selection(bob, "independent", "GET", None)
    finally:
        if publish:
            fetch(ORIGIN + "/_recover", b"")
        save_rows(output / "requests.jsonl", requests)
        save_rows(output / "workflows.jsonl", workflows)
    counts = {}
    for row in workflows:
        by_phase = counts.setdefault(row["phase"], {})
        count = by_phase.setdefault(row["visitor"] + "/" + row["workflow"], dict(attempts=0, passed=0))
        count["attempts"] += 1
        count["passed"] += int(row["ok"])
    continuity = isolation = None
    if site == "extended":
        sessions = {name: [r["session_sha256"] for r in requests
                           if r["visitor"] == name and "session_sha256" in r] for name in jars}
        continuity = {name: bool(first and first == last) for name, (first, last) in sessions.items()}
        isolation = all(a and b and a != b for a, b in zip(*sessions.values()))
    delta = {k: traffic[k] - traffic_before.get(k, 0) for k in traffic}
    return dict(condition=condition, scenario=scenario, observed_seconds=elapsed,
                measurement_start_unix=traffic_start_wall, measurement_end_unix=traffic_end_wall,
                origin_recovered_s=recovered if publish else None, first_complete_s=first_complete,
                post_recovery_convergence_s=first_complete-recovered if first_complete is not None else None,
                stale_moving_reads=stale if publish else None, moving_reads=moving_reads,
                mixed_home_notes_rounds=mixed, interrupted_rounds_with_content_change=blocked_changes if publish else None,
                workflows_by_phase=counts, session_continuity=continuity, distinct_visitor_sessions=isolation,
                returning_session_ids=returning_session_ids(requests),
                visitor_latency_by_phase={p: latency([r for r in requests if r["phase"] == p and r["visitor"] != "snapshot"])
                                          for p in ("before", "early", "late", "after")},
                origin_traffic_delta=delta,
                interrupted_origin_503s=(traffic_blocked or {}).get("503", 0)-traffic_before.get("503", 0) if publish else None)


def run():
    output = ROOT / "results"
    output.mkdir(exist_ok=True)
    started = datetime.now(timezone.utc)
    bundle = Path(tempfile.mkdtemp(prefix=f"refresh-{started:%Y%m%dT%H%M%SZ}-", dir=output))
    summary = {}
    for condition, scenario in product(("fixed", "reclone", "automatic"), ("steady", "publication")):
        folder = bundle / condition / scenario
        folder.mkdir(parents=True)
        site = "extended" if condition == "automatic" else "snare"
        compose = ["docker", "compose", "-p", "refresh-" + uuid4().hex[:12], "-f", "compose.yaml",
                   "-f", "experiments/refresh/compose.yaml", "--profile", "study"]
        if condition == "reclone":
            compose.extend(["-f", "experiments/refresh/reclone.yaml"])

        def command(*args):
            return subprocess.check_output([*compose, *args], cwd=ROOT, text=True).strip()

        try:
            command("build", "study", site + "-app", "extended-tanner" if site == "extended" else "tanner", "refresh-origin")
            command("up", "-d", "--wait", site)
            save(folder / "provenance.json", compose, sensor=site,
                 manifest=ROOT / "experiments/refresh/profile.json" if site == "extended" else None)
            containers = {command("ps", "--format", "{{.Name}}", service): service for service in STACKS[site]}
            stop = threading.Event()
            with ThreadPoolExecutor(1) as pool:
                sampler_wall = time.time()
                sampler = pool.submit(sample_resources, containers, stop, time.monotonic())
                try:
                    command("run", "--rm", "-T", "--no-deps", "study", "python", "-m", "lab.refresh_study",
                            "--client", condition, scenario, "/results/" + str(folder.relative_to(output)))
                finally:
                    stop.set()
                resources = sampler.result()
            for sample in resources:
                sample["sampled_unix"] = sampler_wall + sample["offset_s"]
            save_rows(folder / "resources.jsonl", resources)
            data = json.loads((folder / "client.json").read_text())
            resources = [r for r in resources if data["measurement_start_unix"] <= r["sampled_unix"]
                         <= data["measurement_end_unix"]]
            cpu = statistics.mean(r["cpu_percent"] for r in resources) if resources else None
            data.update(resource_samples=len(resources),
                        mean_stack_cpu_percent=cpu,
                        estimated_stack_cpu_seconds=cpu * data["observed_seconds"] / 100 if cpu is not None else None,
                        peak_sampled_stack_mib=max((r["memory_mib"] for r in resources), default=None))
            summary.setdefault(condition, {})[scenario] = data
        finally:
            with (folder / "deployment.log").open("w") as log:
                subprocess.run([*compose, "logs", "--no-color"], cwd=ROOT, stdout=log, stderr=log)
            subprocess.run([*compose, "down", "-v"], cwd=ROOT, check=True)
    (bundle / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    report = write_report(bundle, started, datetime.now(timezone.utc), summary)
    print(report)
    print(bundle)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--client":
        out = Path(sys.argv[4])
        (out / "client.json").write_text(json.dumps(client(sys.argv[2], sys.argv[3], out), indent=2))
    else:
        run()
