"""Combine the paired A/B archive and the separate C archive."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

from fingerprint_runner import parse_honeydet

PHASES = ("before", "middle", "restarted")
AB_SITES = ("reference", "aiohttp", "snare", "extended", "opencanary")
C_SITES = ("nginx-control", "apache-control", "snare", "extended", "opencanary")
TOKENS = {"matched": "M", "no_match": "–", "inconclusive": "I", "failed": "F"}


def load(archive, reinterpret=False):
    with (archive / "observations.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        if reinterpret and row["tool"] == "Honeydet":
            log = archive / Path(row["log"]).name
            stderr = log.with_suffix(".stderr")
            row["status"], _ = parse_honeydet(
                log.read_text(encoding="utf-8"), stderr.read_text(encoding="utf-8"), int(row["exit"]),
            )
    index = {(r["route"], r["tool"], r["rule"], r["site"], r["phase"]): r for r in rows}
    if len(index) != len(rows):
        raise ValueError(f"Duplicate observations in {archive}")
    return index


def verdict_counts(observations):
    counts = {status: sum(row["status"] == status for row in observations) for status in TOKENS}
    return dict(matches=counts["matched"], no_matches=counts["no_match"],
                completed=counts["matched"] + counts["no_match"],
                inconclusive=counts["inconclusive"], failed=counts["failed"])


def main(ab, c, output, reinterpret=False):
    paired, default = load(ab, reinterpret), load(c, reinterpret)
    if len(paired) != 360 or len(default) != 120:
        raise ValueError(f"Expected 360 paired and 120 default results, got {len(paired)} and {len(default)}")
    methods = sorted({(key[1], key[2]) for key in paired})
    table = ["# Fingerprintability across three configurations", "",
             "Cells show before publication / after publication / after restart. "
             "M = match, – = confirmed negative, I = inconclusive, F = failed, N/A = no publication phase.", ""]
    all_rows = []
    controls = []
    for label, route, index, sites in (("A — nginx proxy", "nginx", paired, AB_SITES),
                                       ("B — direct, same applications", "direct", paired, AB_SITES),
                                       ("C — direct, stock fixtures and default skin", "direct", default, C_SITES)):
        table.extend([f"## {label}", "", "| Tool and signature | " + " | ".join(sites) + " |",
                      "|---|---|---|---|---|---|"])
        for tool, rule in methods:
            origin = "published" if tool == "Honeydet" or rule == "snare-honeypot-detection" else "lab-derived"
            mechanism = "session-cookie" if (tool, rule) in {
                ("Honeydet", "430"), ("Nuclei", "snare-lab-session-cookie")} else rule
            for phase in PHASES:
                if sites == C_SITES and phase == "middle":
                    continue
                observations = [index[route, tool, rule, control, phase] for control in sites[:2]]
                controls.append(dict(configuration=label[0], tool=tool, rule=rule, origin=origin,
                                     mechanism=mechanism, phase=phase, controls=",".join(sites[:2]),
                                     **verdict_counts(observations)))
            cells = []
            for site in sites:
                statuses = []
                for phase in PHASES:
                    if sites == C_SITES and phase == "middle":
                        statuses.append("N/A")
                        continue
                    row = index[route, tool, rule, site, phase]
                    statuses.append(TOKENS[row["status"]])
                    all_rows.append({**row, "configuration": label[0], "origin": origin, "mechanism": mechanism})
                cells.append(" / ".join(statuses))
            table.append("| " + " | ".join([f"{tool} {rule}", *cells]) + " |")
        table.append("")
    output.mkdir(parents=True)
    provenance = {
        "interpretation": "honeydet-1.9.2-explicit-verdict-v1" if reinterpret else "recorded-status",
        "inputs": [{"observations": str(archive / "observations.csv"),
                    "sha256": hashlib.sha256((archive / "observations.csv").read_bytes()).hexdigest()}
                   for archive in (ab, c)],
    }
    (output / "interpretation.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    (output / "comparison-abc.md").write_text("\n".join(table), encoding="utf-8")
    with (output / "control-matches.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=controls[0].keys())
        writer.writeheader()
        writer.writerows(controls)
    with (output / "comparison-abc.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=all_rows[0].keys())
        writer.writeheader()
        writer.writerows(all_rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ab", type=Path)
    parser.add_argument("c", type=Path)
    parser.add_argument("--output", required=True, type=Path, help="new directory for the comparison")
    parser.add_argument("--reinterpret-honeydet", action="store_true", help="reparse archived Honeydet stdout and stderr")
    args = parser.parse_args()
    main(args.ab, args.c, args.output, args.reinterpret_honeydet)
