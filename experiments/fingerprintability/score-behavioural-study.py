"""Validate and score the archived behavioural protocol without starting its runner."""
import argparse
import csv
import hashlib
import itertools
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

CONTROLS = ("reference", "aiohttp")
KNOWN = (1, 2)
SLOT_FIELDS = ("config", "scenario", "site", "phase", "visitor", "role", "path")
PHASES = ("before", "middle", "restarted")
SITES = CONTROLS + ("snare", "extended", "opencanary")
STATIC_SITES = ("nginx-control", "apache-control", "snare", "extended", "opencanary")
CURRENT = (("current", "/"), ("current", "/release-notes"))


def slots(config, scenario, sites, phases, paths):
    for phase in phases:
        # The archived protocol uses six returning slots and six fresh slots.
        visitors = [f"return-{i}" for i in range(6)] + [f"{phase}-fresh-{i}" for i in range(6, 12)]
        for site, visitor, (role, path) in itertools.product(sites, visitors, paths):
            yield (config, scenario, site, phase, visitor, role, path)


def expected_traces(ab, c):
    """Derive coverage from the archived run plan, independently of response data."""
    paths = CURRENT + (("bookmark", "/releases/1"),)
    yield ab / "ab-requests.jsonl", {
        slot for config, scenario in itertools.product(("A", "B"), ("steady", "publication", "staggered"))
        for slot in slots(config, scenario, SITES, PHASES, paths)
    } | set(slots("S", "legitimate-session", ("flask-stable", "flask-rotate"), PHASES[:2], CURRENT[:1]))
    for phase in ("before", "restarted"):
        yield c / f"c-{phase}.jsonl", set(slots("C", "static", STATIC_SITES, (phase,), CURRENT[:1]))


def validate(ab, c):
    rows = []
    reports = []
    for path, expected in expected_traces(ab, c):
        seen = Counter()
        malformed = []
        present = path.is_file()
        digest = None
        if present:
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            for number, line in enumerate(data.splitlines(), 1):
                try:
                    row = json.loads(line.decode("utf-8"))
                    if not isinstance(row, dict):
                        raise ValueError("Observation must be an object")
                    slot = tuple(row[field] for field in SLOT_FIELDS)
                    if not all(isinstance(value, str) for value in slot):
                        raise ValueError("Slot fields must be strings")
                    status, edition, body, jar = (row[key] for key in ("status", "edition", "text", "jar"))
                    if not isinstance(jar, dict) or not all(isinstance(value, str) for value in jar.values()):
                        raise ValueError("Cookie jar must map names to strings")
                    if edition is not None and type(edition) is not int:
                        raise ValueError("Edition must be an integer or null")
                    body_digest = row.get("sha256")
                    if status is None:
                        if body_digest is not None or edition is not None or body is not None:
                            raise ValueError("Transport failure must not contain response evidence")
                    else:
                        if type(status) is not int or not 100 <= status <= 599:
                            raise ValueError("HTTP status must be an integer between 100 and 599")
                        if not isinstance(body_digest, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", body_digest):
                            raise ValueError("HTTP response must contain a valid SHA-256 digest")
                        if not isinstance(body, str):
                            raise ValueError("HTTP response text must be a string")
                except (ValueError, KeyError, TypeError) as error:
                    malformed.append(dict(line=number, error=str(error)))
                    continue
                seen[slot] += 1
                if slot in expected and seen[slot] == 1:
                    rows.append(row)
        missing = expected - seen.keys()
        unexpected = seen.keys() - expected
        duplicates = {slot: count for slot, count in seen.items() if count > 1}
        reports.append(dict(
            trace=str(path), present=present, sha256=digest, expected=len(expected), observed=len(expected & seen.keys()),
            missing=[dict(zip(SLOT_FIELDS, slot)) for slot in sorted(missing)],
            unexpected=[dict(zip(SLOT_FIELDS, slot)) for slot in sorted(unexpected)],
            duplicates=[dict(zip(SLOT_FIELDS, slot), count=count) for slot, count in sorted(duplicates.items())],
            malformed=malformed,
        ))
    complete = not any(report[key] for report in reports
                       for key in ("missing", "unexpected", "duplicates", "malformed"))
    return rows, dict(protocol="archived-behavioural-pilot-v1",
                      status="complete" if complete else "incomplete", traces=reports)


def fraction(values):
    values = list(values)
    return {"count": sum(values), "total": len(values),
            "rate": sum(values) / len(values) if values else None}


def edition_expected(scenario, site, phase):
    if site not in CONTROLS or phase == "before" or scenario == "steady":
        return 1
    return 1 if scenario == "staggered" and site == "aiohttp" and phase == "middle" else 2


def score_group(config, scenario, site, rows, canonical):
    by_visitor = defaultdict(list)
    by_visit = defaultdict(dict)
    for row in rows:
        visitor = (row["phase"], row["visitor"]) if config == "C" else row["visitor"]
        by_visitor[visitor].append(row)
        by_visit[row["phase"], row["visitor"]][row["path"]] = row
    current = [r for r in rows if r["role"] == "current"]
    bookmarks = [r for r in rows if r["role"] == "bookmark"]
    baseline = {r["visitor"]: r for r in bookmarks
                if r["phase"] == "before" and r["status"] == 200 and r["edition"] == 1}
    historical = [r for r in bookmarks if r["phase"] != "before"]
    paired_pages = [(v["/"], v["/release-notes"]) for v in by_visit.values()
                    if "/" in v and "/release-notes" in v]
    comparable = [(a, b) for a, b in paired_pages
                  if a["status"] == b["status"] == 200 and a["edition"] in KNOWN and b["edition"] in KNOWN]
    transitions = [(a, b) for visitor in by_visitor.values() for a, b in itertools.pairwise(visitor)
                   if a["status"] == b["status"] == 200 and a["jar"]]
    visible_ids = {name: {(key, value) for r in visitor if r["status"] == 200
                         for key, value in r["jar"].items()} for name, visitor in by_visitor.items()}
    identifiable = [ids for ids in visible_ids.values() if ids]
    fresh_first = defaultdict(list)
    for (phase, visitor), visit in by_visit.items():
        home = visit.get("/")
        if home and "-fresh-" in visitor and home["status"] == 200 and home["jar"]:
            fresh_first[phase].append(set(home["jar"].items()))
    restart_pairs = [(prev, post) for (phase, visitor), visit in by_visit.items() if phase == "middle"
                     for path, prev in visit.items()
                     if (post := by_visit.get(("restarted", visitor), {}).get(path)) is not None]
    if scenario == "staggered" and site == "aiohttp":
        restart_pairs = []
    if config == "C":
        restart_pairs = [(prev["/"], post["/"]) for (phase, visitor), prev in by_visit.items()
                         if phase == "before" and (post := by_visit.get(("restarted", visitor)))]
    post_publication = [r for r in current if r["phase"] != "before" and
                        r["status"] == 200 and r["edition"] in KNOWN]
    # Compare against a canonical genuine response for the expected edition and path.
    expected_checks = (r["status"] == 200 and
                       r["edition"] == edition_expected(scenario, site, r["phase"]) and
                       r["text"] == canonical.get((r["edition"], r["path"]))
                       for r in current)
    return dict(
        observations=len(rows), transport_failures=sum(r["status"] is None for r in rows),
        expected_content=fraction(expected_checks) if config in ("A", "B") else fraction(()),
        shared_schedule_staleness=fraction(r["edition"] == 1 for r in post_publication)
        if scenario in ("publication", "staggered") else fraction(()),
        paired_page_coverage=fraction(a["status"] == b["status"] == 200 and
                                      a["edition"] in KNOWN and b["edition"] in KNOWN
                                      for a, b in paired_pages),
        cross_page_disagreement=fraction(a["edition"] != b["edition"] for a, b in comparable),
        cross_page_shared_text_disagreement=fraction(
            not (a["text"] and (b["text"] == a["text"] or b["text"].startswith(a["text"] + " ")))
            for a, b in comparable),
        historical_preservation=fraction(r["status"] == 200 and r["edition"] == 1 and
                                         r["text"] == baseline.get(r["visitor"], next(iter(baseline.values())))["text"]
                                         for r in historical) if baseline else fraction(()),
        cookie_stability=fraction(all(b["jar"].get(k) == v for k, v in a["jar"].items())
                                  for a, b in transitions),
        returning_cookie_stability=fraction(
            all(b["jar"].get(k) == v for k, v in a["jar"].items())
            for name, visitor in by_visitor.items() if config != "C" and name.startswith("return-")
            for a, b in itertools.pairwise(visitor) if a["status"] == b["status"] == 200 and a["jar"]),
        returning_phase_boundary_stability=fraction(
            all(b["jar"].get(k) == v for k, v in a["jar"].items())
            for name, visitor in by_visitor.items() if config != "C" and name.startswith("return-")
            for a, b in itertools.pairwise(visitor)
            if a["phase"] != b["phase"] and a["status"] == b["status"] == 200 and a["jar"]),
        cross_jar_overlap=fraction(bool(a & b) for a, b in itertools.combinations(identifiable, 2))
        if config != "C" else fraction(()),
        same_phase_fresh_cookie_overlap=fraction(
            bool(a & b) for ids in fresh_first.values() for a, b in itertools.combinations(ids, 2)),
        restart_representation_preservation=fraction(
            prev["status"] is not None and prev["status"] == post["status"] and
            prev["sha256"].lower() == post["sha256"].lower()
            for prev, post in restart_pairs),
        exploratory_unchanged_after_baseline=(
            len({(r["phase"], r["path"]) for r in current if r["status"] == 200 and r["edition"] in KNOWN}) == 6
            and all(r["edition"] == 1 for r in current)
        ) if config in ("A", "B") else None,
    )


def score(rows):
    canonical = {}
    groups = defaultdict(list)
    for row in rows:
        groups[row["config"], row["scenario"], row["site"]].append(row)
        if row["config"] in ("A", "B") and row["site"] in CONTROLS and row["status"] == 200:
            key = row["edition"], row["path"]
            if canonical.setdefault(key, row["text"]) != row["text"]:
                raise ValueError(f"Genuine content mismatch at {key}")
            wanted = edition_expected(row["scenario"], row["site"], row["phase"])
            if row["role"] == "current" and row["edition"] != wanted:
                raise ValueError(f"Genuine publication state mismatch: {row}")
    return [dict(config=config, scenario=scenario, site=site,
                 **score_group(config, scenario, site, subset, canonical))
            for (config, scenario, site), subset in sorted(groups.items())]


def main(ab, c, output):
    rows, report = validate(ab, c)
    output.mkdir(parents=True)
    validation = output / "completeness.json"
    validation.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if report["status"] == "incomplete":
        print(f"Incomplete behavioural experiment. See {validation}. No scores were written.")
        return 1
    try:
        scored = score(rows)
    except ValueError as error:
        report["scoring_error"] = str(error)
        validation.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Behavioural observations are complete, but the reference is invalid. See {validation}.")
        return 1
    dest = output / "behaviour-metrics.json"
    dest.write_text(json.dumps(scored, indent=2), encoding="utf-8")
    metrics = [key for key, value in scored[0].items() if isinstance(value, dict)]
    with (output / "behaviour-comparison.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["configuration", "scenario", "site", *metrics, "exploratory_unchanged"])
        for row in scored:
            values = [f"{row[key]['count']}/{row[key]['total']}" if row[key]["total"] else "N/A"
                      for key in metrics]
            writer.writerow([row["config"], row["scenario"], row["site"], *values,
                             row["exploratory_unchanged_after_baseline"]])
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ab", type=Path)
    parser.add_argument("c", type=Path)
    parser.add_argument("--output", required=True, type=Path, help="new directory for validation and scores")
    args = parser.parse_args()
    raise SystemExit(main(args.ab, args.c, args.output))
