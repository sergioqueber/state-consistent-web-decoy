"""Verify matched observation slots and summarize Task 5 archives."""

import argparse
import hashlib
import json
from pathlib import Path


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()]


def index(records, fields):
    result = {tuple(row[field] for field in fields): row for row in records}
    if not result or len(result) != len(records):
        raise ValueError(f"Missing or duplicate observation keys for {fields}")
    return result


def compare(before, after, key_fields, result_fields):
    baseline = index(before, key_fields)
    candidate = index(after, key_fields)
    if baseline.keys() != candidate.keys():
        raise ValueError(f"Comparison slot mismatch for {key_fields}")
    changes = []
    for key, original in baseline.items():
        current = candidate[key]
        fields = {field: [original[field], current[field]]
                  for field in result_fields if original[field] != current[field]}
        if fields:
            changes.append({"slot": key, "changes": fields})
    return {"compared": len(baseline), "changed": changes}


def completeness(path):
    record = load(path / "completeness.json")
    if not record["complete"] or record["planned"] != record["observed"]:
        raise ValueError(f"Incomplete archive: {path.name}")
    return {key: record[key] for key in ("complete", "planned", "observed", "telemetry_collected",
                                          "telemetry_pending", "telemetry_drained", "comparison_counts") if key in record}


def main(args):
    wires = {version: load(args.runs / f"{version}-wire-final.json") for version in ("task4", "task5")}
    for version, wire in wires.items():
        if wire["observed"] != len(wire["plan"]) or any(
            [row["step"] for row in wire[site]] != wire["plan"] for site in ("genuine", "replay")
        ):
            raise ValueError(f"Incomplete wire sequence: {version}")
    if wires["task4"]["plan"] != wires["task5"]["plan"]:
        raise ValueError("Wire plans differ")
    archive_paths = {"clone_before": args.clone_before, "clone_after": args.clone_after,
                     "http_before": args.http_before, "http_after": args.http_after, "profile": args.profile}
    return {
        "measure_sha256": hashlib.sha256(Path(__file__).with_name("measure.py").read_bytes()).hexdigest(),
        "archives": {label: {"run": path.name, **completeness(path)} for label, path in archive_paths.items()},
        "wire": wires,
        "clone_comparison": compare(
            rows(args.clone_before / "requests.jsonl"), rows(args.clone_after / "requests.jsonl"),
            ("site", "client", "step"), ("execution", "status", "media_type", "location", "body_sha256",
                                        "cache_control", "etag"),
        ),
        "http_comparison": compare(
            load(args.http_before / "comparisons.json"), load(args.http_after / "comparisons.json"),
            ("configuration", "phase", "site", "check"), ("outcome",),
        ),
        "profile_and_clone_provenance": {
            label: load(archive_paths[label] / "provenance.json") for label in ("profile", "clone_after")
        },
        "clone_settings": load(args.clone_after / "response-settings.json"),
        "benchmark": load(args.runs / "benchmark.json"),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runs", "clone-before", "clone-after", "http-before", "http-after", "profile", "output"):
        parser.add_argument(name.replace("-", "_"), type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(main(args), indent=2) + "\n", encoding="utf-8")
