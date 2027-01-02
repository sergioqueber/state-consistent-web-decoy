"""Reconcile new historical regression archives against the Task 3 checkpoint."""

import argparse
import json
from pathlib import Path
import runpy


helper = runpy.run_path(str(Path(__file__).resolve().parents[2] / "cache-fidelity" / "collect-evidence.py"))
completeness = helper["completeness"]
compare = helper["compare"]
load = helper["load"]
rows = helper["rows"]


def collect(args):
    provenance = {}
    for label, path in (("clone", args.clone_after / "provenance.json"),
                        ("publication", args.profile_after / "provenance.json"),
                        ("http_ab", args.http_after / "ab" / "provenance.json"),
                        ("http_c", args.http_after / "c" / "provenance.json")):
        record = load(path)
        if record["warnings"]:
            raise ValueError(f"{label} provenance did not pass: {record['warnings']}")
        provenance[label] = record
    clone = compare(rows(args.clone_before / "requests.jsonl"), rows(args.clone_after / "requests.jsonl"),
                    ("site", "client", "step"),
                    ("execution", "status", "media_type", "location", "body_sha256", "cache_control", "etag"))
    http = compare(load(args.http_before / "comparisons.json"), load(args.http_after / "comparisons.json"),
                   ("configuration", "phase", "site", "check"), ("outcome",))
    # Historical publication traces reuse visitor identifiers within each phase.
    # Verify the scored public outcomes and delivery completeness against both runs.
    profile_before = completeness(args.profile_before)
    profile_after = completeness(args.profile_after)
    profile_comparison = compare(rows(args.profile_before / "requests.jsonl"), rows(args.profile_after / "requests.jsonl"),
                                 ("site", "client", "step"),
                                 ("execution", "status", "media_type", "location", "body_sha256", "json_body",
                                  "visible_text", "links"))
    profile = dict(before=profile_before, after=profile_after, comparison=profile_comparison)
    if not profile_after["telemetry_drained"] or profile_after["telemetry_pending"] != 0:
        raise ValueError("Historical publication outbox did not drain")
    return dict(provenance=provenance, clone=dict(archive=args.clone_after.name,
                                                **completeness(args.clone_after), comparison=clone),
                http=dict(archive=args.http_after.name, **completeness(args.http_after), comparison=http),
                profile=dict(archive=args.profile_after.name, **profile))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("clone_before", "clone_after", "http_before", "http_after", "profile_before", "profile_after",
                "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(collect(args), sort_keys=True, indent=2) + "\n", encoding="utf-8")
