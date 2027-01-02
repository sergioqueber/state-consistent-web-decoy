"""Verify the paired HTML comparison and archive response digests and coverage."""

import argparse
import json
from pathlib import Path
import runpy


ROOT = Path(__file__).resolve().parents[1]
HELPERS = runpy.run_path(str(ROOT / "response-fidelity" / "summarize-comparison.py"))
load, digest, coverage, rows, clone_run, provenance = (
    HELPERS[name] for name in ("load", "digest", "coverage", "rows", "clone_run", "provenance")
)


def indexed_rows(path):
    observations = rows(path)
    if any(row["execution"] != "completed" for row in observations):
        raise ValueError(f"{path} contains unsuccessful HTTP executions")
    keys = [(row["site"], row["step"]) for row in observations]
    if len(set(keys)) != len(keys):
        raise ValueError(f"Duplicated observations in {path}")
    return dict(zip(keys, observations))


def main(args):
    records = {name: clone_run(path) for name, path in (("task2", args.before), ("task3", args.after))}
    old, new = (indexed_rows(path) for path in (args.before, args.after))
    if old.keys() != new.keys() or load(args.before / "plan.json") != load(args.after / "plan.json"):
        raise ValueError("Before and after plans or observed slots differ")
    if records["task2"]["inputs"]["fixture_sha256"] != records["task3"]["inputs"]["fixture_sha256"]:
        raise ValueError("Fixture hashes differ across conditions")
    if records["task3"]["provenance"]["warnings"]:
        raise ValueError("Candidate deployment does not match the checkout")
    fields = ("path", "status", "location", "media_type", "body_sha256", "horizontal_rule")
    comparison = {}
    for (site, step), row in new.items():
        if site != "extended":
            if any(row.get(field) != old[site, step].get(field) for field in fields):
                raise ValueError(f"Control outcome differs: {site}, {step}")
            continue
        selected = {
            "genuine": new["reference-fixture", step], "original": new["snare", step],
            "task2": old[site, step], "task3": row,
        }
        comparison[step] = {condition: {field: item.get(field) for field in fields}
                            for condition, item in selected.items()}
    check_keys = ("configuration", "phase", "site", "check")
    before_outcomes, after_outcomes = (
        {tuple(row[key] for key in check_keys): row["outcome"] for row in load(path / "comparisons.json")}
        for path in (args.http_baseline, args.http)
    )
    if before_outcomes.keys() != after_outcomes.keys():
        raise ValueError("HTTP comparison check coverage differs")
    earlier = load(ROOT / "response-fidelity" / "evidence.json")["clone_runs"]
    output = {"matched_clone_runs": records, "response_comparison": comparison,
              "earlier_independent_conditions": {
                  name: {"run": earlier[name]["raw_directory"], "coverage": earlier[name]["coverage"],
                         "extended_service": earlier[name]["provenance"]["services"]["extended"]}
                  for name in ("sergio", "task1")
              },
              "profile": {"run": args.profile.name, "coverage": coverage(args.profile),
                          "requests_sha256": digest(args.profile / "requests.jsonl"),
                          "provenance": provenance(args.profile / "provenance.json")},
              "publication": {"run": args.http.name, "baseline": args.http_baseline.name,
                              "coverage": coverage(args.http), "comparisons": len(after_outcomes),
                              "changed": [dict(zip(check_keys, key), baseline=before_outcomes[key], candidate=value)
                                          for key, value in after_outcomes.items() if before_outcomes[key] != value],
                              "ab_provenance": provenance(args.http / "ab" / "provenance.json"),
                              "c_provenance": provenance(args.http / "c" / "provenance.json")},
              "benchmark": {"task2": load(args.benchmark_before), "task3": load(args.benchmark_after)}}
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(output, file, indent=2)
        file.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for parameter in ("before", "after", "profile", "http", "http_baseline",
                      "benchmark_before", "benchmark_after", "output"):
        parser.add_argument(parameter, type=Path)
    main(parser.parse_args())
