"""Export bounded HTTP observations and correlated telemetry as separate evidence."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def export(source, output, mode):
    output.mkdir()
    coverage = load(source / "completeness.json")
    rows = [json.loads(line) for line in (source / "requests.jsonl").read_text(encoding="utf-8").splitlines()]
    events = load(source / "events.json")
    row_by_id = {row["id"]: row for row in rows}
    for event in events:
        event["step"] = row_by_id[event["id"]]["step"]
    fields = ("site", "client", "step", "method", "path", "form", "execution", "status", "media_type", "location",
              "cache_control", "etag", "asset_header", "body_sha256", "visible_text", "links", "horizontal_rule",
              "json_body", "set_cookies", "cookie_changes", "id")
    with (output / "http.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: json.dumps(row[field]) if isinstance(row.get(field), (dict, list))
                             else row.get(field) for field in fields})
    provenance = load(source / "provenance.json")
    for service in provenance["services"].values():
        service.pop("container_id")
    linked = Counter(event["id"] for event in events)
    evidence = {"raw_directory": source.name, "coverage": coverage, "provenance": provenance,
                "executions": Counter(row["execution"] for row in rows),
                "telemetry": {"records": len(events), "matched_slots": len(linked),
                              "missing": [row["id"] for row in rows if row["site"] != "reference-fixture"
                                          and row["id"] not in linked],
                              "duplicate_slots": [key for key, count in linked.items() if count > 1]},
                "source_checksums": {name: hashlib.sha256((source / name).read_bytes()).hexdigest()
                                     for name in ("requests.jsonl", "events.json", "provenance.json",
                                                  "clients.json", "plan.json", "completeness.json")}}
    if mode == "clone":
        manifest = (source / "cloner.stdout").read_text(encoding="utf-8").splitlines()
        evidence["clone_manifest"] = json.loads(next(line for line in reversed(manifest) if line.startswith("{")))
        evidence["source_checksums"]["cloner.stdout"] = hashlib.sha256((source / "cloner.stdout").read_bytes()).hexdigest()
    else:
        evidence["pending_at_collection"] = int((source / "pending.stdout").read_text(encoding="utf-8"))
    for name, value in (("summary", evidence), ("clients", load(source / "clients.json")), ("telemetry", events)):
        (output / f"{name}.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("clone", "profile"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    export(args.source, args.output, args.mode)
