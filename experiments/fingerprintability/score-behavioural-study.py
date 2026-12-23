"""Score the client-visible traces without consulting TANNER internals."""
import csv
import itertools
import json
import sys
from collections import defaultdict
from pathlib import Path

CONTROLS = ("reference", "aiohttp")
KNOWN = (1, 2)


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
            prev["status"] is not None and
            (prev["status"], prev.get("sha256")) == (post["status"], post.get("sha256"))
            for prev, post in restart_pairs),
        exploratory_unchanged_after_baseline=(
            len({(r["phase"], r["path"]) for r in current if r["status"] == 200 and r["edition"] in KNOWN}) == 6
            and all(r["edition"] == 1 for r in current)
        ) if config in ("A", "B") else None,
    )


def main(ab, c):
    traces = (ab / "ab-requests.jsonl", c / "c-before.jsonl", c / "c-restarted.jsonl")
    rows = [json.loads(line) for path in traces for line in path.read_text().splitlines()]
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
    scored = [dict(config=config, scenario=scenario, site=site,
                   **score_group(config, scenario, site, subset, canonical))
              for (config, scenario, site), subset in sorted(groups.items())]
    dest = ab / "behaviour-metrics.json"
    dest.write_text(json.dumps(scored, indent=2), encoding="utf-8")
    metrics = [key for key, value in scored[0].items() if isinstance(value, dict)]
    with (ab / "behaviour-comparison.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["configuration", "scenario", "site", *metrics, "exploratory_unchanged"])
        for row in scored:
            values = [f"{row[key]['count']}/{row[key]['total']}" if row[key]["total"] else "N/A"
                      for key in metrics]
            writer.writerow([row["config"], row["scenario"], row["site"], *values,
                             row["exploratory_unchanged_after_baseline"]])


if __name__ == "__main__":
    main(*(Path(value) for value in sys.argv[1:]))
