"""Verify the paired wire and lab archives and emit header-fidelity evidence."""

import argparse
import json
from pathlib import Path
import runpy


ROOT = Path(__file__).resolve().parents[1]
HELPERS = runpy.run_path(str(ROOT / "response-fidelity" / "summarize-comparison.py"))
load, digest, coverage, rows, clone_run, provenance = (
    HELPERS[name] for name in ("load", "digest", "coverage", "rows", "clone_run", "provenance")
)


def wire(path):
    source = load(path)
    if source["observed"] != len(source["planned"]):
        raise ValueError(f"Incomplete wire comparison: {path}")
    result = {"observed": source["observed"], "planned": source["planned"], "manifest_bytes": source["manifest_bytes"],
              "wire_sha256": digest(path), "manifest_header_names": {
                  key: [name for fields in entry["headers"] for name in fields]
                  for key, entry in source["manifest"].items()
              }}
    for role in ("genuine", "replay"):
        if [[row["method"], row["path"]] for row in source[role]] != source["planned"]:
            raise ValueError(f"Wire slots are missing, duplicated or out of order: {path}")
        result[role] = [
            dict(row, headers=[
                [name, value.split("=", 1)[0] + "=<redacted>" if name.lower() == "set-cookie" else value]
                for name, value in row["headers"]
            ]) for row in source[role]
        ]
    return result


def indexes(directory):
    observations = rows(directory)
    index = {(row["site"], row["step"]): row for row in observations}
    if len(index) != len(observations) or any(row["execution"] != "completed" for row in observations):
        raise ValueError(f"Incomplete or duplicated comparison rows: {directory}")
    return index


def main(args):
    before, after = (wire(path) for path in (args.wire_before, args.wire_after))
    if before["planned"] != after["planned"]:
        raise ValueError("Wire plans differ")
    clone = {}
    for name, path in (("task3", args.clone_before), ("task4", args.clone_after)):
        clone[name] = clone_run(path)
    if clone["task4"]["provenance"]["warnings"]:
        raise ValueError("Candidate deployment does not match the checkout")
    if clone["task3"]["inputs"]["fixture_sha256"] != clone["task4"]["inputs"]["fixture_sha256"]:
        raise ValueError("Fixtures differ across conditions")
    old, new = (indexes(path) for path in (args.clone_before, args.clone_after))
    if old.keys() != new.keys():
        raise ValueError("Clone plans differ")
    fields = ("status", "location", "body_sha256", "media_type")
    unchanged = all(all(row.get(field) == new[key].get(field) for field in fields) for key, row in old.items())
    comparisons = []
    labels = ("configuration", "phase", "site", "check")
    for path in (args.http_baseline, args.http):
        coverage(path)
        comparisons.append({tuple(row[key] for key in labels): row["outcome"]
                            for row in load(path / "comparisons.json")})
    if comparisons[0].keys() != comparisons[1].keys():
        raise ValueError("HTTP comparison check coverage differs")
    earlier = load(ROOT / "response-fidelity" / "evidence.json")["clone_runs"]
    output = {
        "wire_comparison": {"task3": before, "task4": after},
        "matched_clone_runs": clone,
        "matched_clone_status_location_media_and_body_unchanged": unchanged,
        "earlier_independent_conditions": {
            name: {"run": earlier[name]["raw_directory"], "coverage": earlier[name]["coverage"],
                   "extended_service": earlier[name]["provenance"]["services"]["extended"]}
            for name in ("sergio", "task1", "task2")
        },
        "profile": {"run": args.profile.name, "coverage": coverage(args.profile),
                    "requests_sha256": digest(args.profile / "requests.jsonl"),
                    "provenance": provenance(args.profile / "provenance.json")},
        "publication": {"run": args.http.name, "baseline": args.http_baseline.name,
                        "coverage": {key: coverage(args.http)[key] for key in
                                     ("planned", "observed", "execution_counts", "comparison_counts")},
                        "compared_outcomes": len(comparisons[1]),
                        "outcome_changes": [dict(zip(labels, key), baseline=comparisons[0][key], candidate=value)
                                            for key, value in comparisons[1].items() if comparisons[0][key] != value],
                        "ab_provenance": provenance(args.http / "ab" / "provenance.json"),
                        "c_provenance": provenance(args.http / "c" / "provenance.json")},
        "benchmark": {"task3": load(args.benchmark_before), "task4": load(args.benchmark_after)},
    }
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(output, file, indent=2)
        file.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for parameter in ("wire_before", "wire_after", "clone_before", "clone_after", "profile", "http",
                      "http_baseline", "benchmark_before", "benchmark_after", "output"):
        parser.add_argument(parameter, type=Path)
    main(parser.parse_args())
