"""Combine the paired A/B archive and the separate C archive."""
import csv
import sys
from pathlib import Path

PHASES = ("before", "middle", "restarted")
AB_SITES = ("reference", "aiohttp", "snare", "extended", "opencanary")
C_SITES = ("nginx-control", "apache-control", "snare", "extended", "opencanary")
TOKENS = {"matched": "M", "no_match": "–", "failed": "F"}


def load(archive):
    with (archive / "observations.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    return {(r["route"], r["tool"], r["rule"], r["site"], r["phase"]): r for r in rows}


def main(ab, c):
    paired, default = load(ab), load(c)
    if len(paired) != 360 or len(default) != 120:
        raise ValueError(f"Expected 360 paired and 120 default results, got {len(paired)} and {len(default)}")
    methods = sorted({(key[1], key[2]) for key in paired})
    table = ["# Fingerprintability across three configurations", "",
             "Cells show before publication / after publication / after restart. "
             "M = match, – = completed without a match, F = failed, N/A = no publication phase.", ""]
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
                                     matches=sum(r["status"] == "matched" for r in observations),
                                     completed=sum(r["status"] in ("matched", "no_match") for r in observations),
                                     failed=sum(r["status"] == "failed" for r in observations)))
            cells = []
            for site in sites:
                statuses = []
                for phase in PHASES:
                    if sites == C_SITES and phase == "middle":
                        statuses.append("N/A")
                        continue
                    row = index[route, tool, rule, site, phase]
                    statuses.append(TOKENS[row["status"]])
                    all_rows.append(dict(configuration=label[0], origin=origin, mechanism=mechanism, **row))
                cells.append(" / ".join(statuses))
            table.append("| " + " | ".join([f"{tool} {rule}", *cells]) + " |")
        table.append("")
    (c / "comparison-abc.md").write_text("\n".join(table), encoding="utf-8")
    with (c / "control-matches.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=controls[0].keys())
        writer.writeheader()
        writer.writerows(controls)
    with (c / "comparison-abc.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=all_rows[0].keys())
        writer.writeheader()
        writer.writerows(all_rows)


if __name__ == "__main__":
    main(*(Path(value) for value in sys.argv[1:]))
