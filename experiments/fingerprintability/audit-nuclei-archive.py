"""Reinterpret archived A/B/C Nuclei output offline without editing the input runs."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from fingerprint_runner import parse_nuclei, write_observations


def audit(sources, output):
    rows = []
    transitions = Counter()
    archives = {}
    for source in sources:
        manifest = source / "observations.csv"
        checksums = {manifest.name: hashlib.sha256(manifest.read_bytes()).hexdigest()}
        with manifest.open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                if row["tool"] != "Nuclei":
                    continue
                site, configuration = row["site"], row["configuration"]
                if configuration == "A":
                    target = f"http://{site}"
                elif configuration == "B":
                    target = f"http://{site}-app:8000"
                elif configuration == "C":
                    port = 80 if site in ("nginx-control", "apache-control") else 8000
                    target = f"http://{site}:{port}"
                else:
                    raise ValueError(f"Unknown configuration {configuration}")
                log = Path(row["log"])
                if log.name != row["log"] or log.suffix != ".stderr":
                    raise ValueError(f"Unexpected Nuclei log reference {log}")
                logs = [log.with_suffix(".jsonl"), log]
                contents = []
                for file in logs:
                    data = (source / file).read_bytes()
                    checksums[file.name] = hashlib.sha256(data).hexdigest()
                    contents.append(data.decode("utf-8"))
                old = row["status"]
                status, replies, diagnostic = parse_nuclei(*contents, int(row["exit"]), row["rule"], target)
                transitions[configuration, row["rule"], old, status] += 1
                rows.append(dict(row, status=status, http=",".join(replies), reason=row["reason"] or diagnostic))
        archives[source.name] = checksums
    output.mkdir()
    write_observations(output, rows)
    (output / "source-checksums.json").write_text(json.dumps(archives, indent=2) + "\n", encoding="utf-8")
    summary = [{"configuration": config, "rule": rule, "previous": old, "reinterpreted": new, "count": count}
               for (config, rule, old, new), count in sorted(transitions.items())]
    (output / "transitions.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sources", type=Path, nargs="+")
    args = parser.parse_args()
    audit(args.sources, args.output)
