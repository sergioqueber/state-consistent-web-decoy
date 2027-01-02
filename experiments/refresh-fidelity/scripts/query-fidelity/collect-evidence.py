"""Verify completeness and compare Task 5 and Task 6 archives."""

import argparse
import hashlib
import json
import runpy
from pathlib import Path


helpers = runpy.run_path(str(Path(__file__).resolve().parents[1] / "cache-fidelity" / "collect-evidence.py"))
load, rows, compare, completeness = (helpers[key] for key in ("load", "rows", "compare", "completeness"))


def wire_results(run):
    plan, responses = run["plan"], run["responses"]
    if not plan or len({json.dumps(slot, sort_keys=True) for slot in plan}) != len(plan):
        raise ValueError("Invalid wire plan")
    if any(len(entries) != len(plan) for entries in responses.values()):
        raise ValueError("Incomplete wire run")
    genuine = responses["genuine"]
    results = {}
    for mode, observations in responses.items():
        mismatches = []
        for slot, expected, actual in zip(plan, genuine, observations):
            if any(expected[key] != actual[key] for key in ("status", "body_sha256")):
                mismatches.append(slot)
        results[mode] = {"observed": len(observations), "status_body_matches": len(plan) - len(mismatches),
                         "different_slots": mismatches}
    # This fixture uses ordinary paths with no legacy path aliases.
    manifest = run["manifest"]
    results["inferred_replay_keys"] = [
        {"target": target, "query": query if delimiter else None,
         "selected_key": target if target in manifest else path if path in manifest else None}
        for target, _, _ in plan for path, delimiter, query in [target.partition("?")]
    ]
    return results


def main(args):
    wires = {version: load(args.runs / f"{version}-wire-final.json") for version in ("task5", "task6")}
    if wires["task5"]["plan"] != wires["task6"]["plan"]:
        raise ValueError("Wire plans differ")
    cache = load(args.runs / "cache-wire.json")
    if any([entry["step"] for entry in cache[site]] != cache["plan"] for site in ("genuine", "replay")):
        raise ValueError("Incomplete cache regression")
    status = {site: [entry["status"] for entry in cache[site]] for site in ("genuine", "replay")}
    if status["genuine"] != status["replay"]:
        raise ValueError("Cache regression changed the status sequence")
    conditionals = [entry for entry in cache["replay"] if entry["status"] == 304]
    if len(conditionals) != 6 or any(entry["body_bytes"] or entry["headers"]["Content-Length"]
                                     for entry in conditionals):
        raise ValueError("Cache regression conditional framing differs")

    paths = {"clone_before": args.clone_before, "clone_after": args.clone_after,
             "http_before": args.http_before, "http_after": args.http_after, "profile": args.profile}
    archives = {key: {"run": path.name, **completeness(path)} for key, path in paths.items()}
    if not archives["profile"]["telemetry_drained"] or archives["profile"]["telemetry_pending"] != 0:
        raise ValueError("Profile telemetry not drained")
    return {
        "measure_sha256": hashlib.sha256(Path(__file__).with_name("measure.py").read_bytes()).hexdigest(),
        "archives": archives, "wire": wires, "wire_comparison": {key: wire_results(run) for key, run in wires.items()},
        "cache_regression": {"slots": len(cache["plan"]), "status": status, "empty_304": len(conditionals)},
        "clone_comparison": compare(
            rows(args.clone_before / "requests.jsonl"), rows(args.clone_after / "requests.jsonl"),
            ("site", "client", "step"), ("execution", "status", "media_type", "location", "body_sha256",
                                        "cache_control", "etag"),
        ),
        "http_comparison": compare(
            load(args.http_before / "comparisons.json"), load(args.http_after / "comparisons.json"),
            ("configuration", "phase", "site", "check"), ("outcome",),
        ),
        "lab_provenance": {key: load(path / "provenance.json") for key, path in
                           (("profile", args.profile), ("clone", args.clone_after),
                            ("http_ab", args.http_after / "ab"), ("http_c", args.http_after / "c"))},
        "clone_settings": load(args.clone_after / "response-settings.json"),
        "benchmark": load(args.runs / "benchmark.json"),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runs", "clone-before", "clone-after", "http-before", "http-after", "profile", "output"):
        parser.add_argument(name.replace("-", "_"), type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(main(args), indent=2) + "\n", encoding="utf-8")
