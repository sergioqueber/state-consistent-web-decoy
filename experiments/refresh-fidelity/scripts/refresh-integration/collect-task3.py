"""Validate complete Task 3 archives and summarize wire and historical results."""

import argparse
from collections import Counter
import json
from pathlib import Path
import runpy


previous = runpy.run_path(str(Path(__file__).with_name("collect-task1.py")))
load = previous["load"]


def collect(args):
    wire = load(args.runs / "query-wire-final.json")
    plan = Counter(map(tuple, wire["planned"]))
    response_slots = Counter((row["step"], row["target"], row["method"]) for row in wire["responses"])
    if not wire["complete"] or not plan or plan != response_slots or any(count != 1 for count in plan.values()):
        raise ValueError("Missing, unexpected or duplicate query HTTP observations")
    if (Counter((row["probe"], row["target"], row["status"]) for row in wire["responses"])
            != Counter((event["probe"], event["path"], event["status"]) for event in wire["events"])):
        raise ValueError("Query wire events do not match responses")
    compatibility = {action: load(args.runs / f"compat-{action}.json") for action in ("write", "restore-final")}
    old, restored = compatibility.values()
    if (not old["complete"] or not restored["complete"] or not restored["offline"]
            or any(old[key] != restored[key] for key in ("schema", "identity", "digest", "etag", "origin_etag", "context"))):
        raise ValueError("Task 2 path-only compatibility audit did not reproduce")
    matched = load(args.runs / "targeted-final.json")
    if not matched["complete"] or matched["planned"] != matched["observed"]:
        raise ValueError("Incomplete historical refresh wire test")
    lab = args.historical_lab / "experiments" / "fingerprintability" / "runs"
    http = lab / args.http
    clone = args.runs / args.clone
    profile = lab / args.profile
    completeness = previous["completeness"]
    historical = {label: dict(archive=path.name, **completeness(path))
                  for label, path in (("http", http), ("clone", clone), ("profile", profile))}
    historical["http"]["comparison"] = previous["compare"](
        load(args.http_baseline / "comparisons.json"), load(http / "comparisons.json"),
        ("configuration", "phase", "site", "check"), ("outcome",),
    )
    rows = previous["rows"]
    historical["clone"]["comparison"] = previous["compare"](
        rows(args.clone_baseline / "requests.jsonl"), rows(clone / "requests.jsonl"), ("site", "client", "step"),
        ("execution", "status", "media_type", "location", "body_sha256", "cache_control", "etag"),
    )
    live = args.runs / args.live
    settings = load(live / "settings.json")
    client = load(live / "client.json")
    if (settings["state"] != "complete" or not settings["query_visitor"] or settings["state_after"]["pending"]
            or len(settings["query_visitor"]) != len(settings["query_telemetry"]) or not client["distinct_visitor_sessions"]
            or not all(client["session_continuity"].values())):
        raise ValueError("Incomplete live TANNER evidence")
    return {
        "targeted_path_only": {"planned": matched["planned"], "observed": matched["observed"]},
        "historical": historical,
        "compatibility": compatibility,
        "query_wire": {"planned": len(plan), "observed": len(response_slots), "correlated_events": len(wire["events"]),
                       "per_step": dict(Counter(row["step"] for row in wire["responses"])),
                       "mapping": wire["resources"],
                       "representative_responses": [row for row in wire["responses"] if row["step"] in (
                           "matching", "cross", "updated", "stable", "metadata", "absent", "retained-on-failure",
                           "offline-returning", "offline-fresh", "recovered",
                       )]},
        "live": {"archive": live.name, "settings": settings, "provenance": load(live / "provenance.json"),
                 "client_metrics": {key: client[key] for key in ("first_complete_s", "interrupted_origin_503s",
                     "interrupted_rounds_with_content_change", "session_continuity", "distinct_visitor_sessions")}},
        "benchmark": load(args.runs / "benchmark.json"),
        "image_verification": {"final": load(args.runs / "image-source-final.log"),
                               "historical_runtime": load(args.runs / "image-source-production-baseline.log")},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runs", "historical_lab", "http_baseline", "clone_baseline", "output"):
        parser.add_argument(name, type=Path)
    for name in ("http", "profile", "clone", "live"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(collect(args), indent=2) + "\n", encoding="utf-8")
