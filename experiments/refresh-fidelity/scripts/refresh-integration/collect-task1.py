"""Verify and aggregate Task 1 observations from separate raw experiment archives."""

import argparse
import json
from pathlib import Path
import runpy


helpers = runpy.run_path(str(Path(__file__).resolve().parents[1] / "cache-fidelity" / "collect-evidence.py"))
load, rows, compare, completeness = (helpers[key] for key in ("load", "rows", "compare", "completeness"))


def main(args):
    root = args.runs
    lab = args.historical_lab / "experiments" / "fingerprintability" / "runs"
    clone = args.clone
    profile, http = (lab / name for name in (args.profile, args.http))
    live = args.live
    wire = load(root / "targeted-final.json")
    if not wire["complete"] or wire["planned"] != wire["observed"] or len(wire["plan"]) != len(wire["observations"]):
        raise ValueError("Incomplete targeted wire evidence")
    status = load(live / "settings.json")
    if status["state"] != "complete":
        raise ValueError("Incomplete live publication experiment")
    client = load(live / "client.json")
    if not client["session_continuity"] or not all(client["session_continuity"].values()):
        raise ValueError("Unverified visitor continuity")
    profile_metrics = completeness(profile)
    if not profile_metrics["telemetry_drained"] or profile_metrics["telemetry_pending"] != 0:
        raise ValueError("Incomplete historical profile telemetry")
    return {
        "targeted": wire,
        "live_refresh": {"archive": live.name, "settings": status, "metrics": client,
                         "provenance": load(live / "provenance.json")},
        "historical_profile": {"archive": profile.name, **profile_metrics},
        "historical_http": {"archive": http.name, **completeness(http), "comparison": compare(
            load(args.http_baseline / "comparisons.json"), load(http / "comparisons.json"),
            ("configuration", "phase", "site", "check"), ("outcome",),
        )},
        "historical_clone": {"archive": clone.name, **completeness(clone), "comparison": compare(
            rows(args.clone_baseline / "requests.jsonl"), rows(clone / "requests.jsonl"), ("site", "client", "step"),
            ("execution", "status", "media_type", "location", "body_sha256", "cache_control", "etag"),
        )},
        "benchmark": load(root / "benchmark.json"),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runs", "historical_lab", "clone", "live", "http_baseline", "clone_baseline", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--http", required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(main(args), indent=2) + "\n", encoding="utf-8")
