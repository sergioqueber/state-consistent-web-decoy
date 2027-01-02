"""Generate the comparison table and archive for the lab's existing scorer."""
import argparse
import csv
import json
import shutil
from pathlib import Path

SITES = ("reference", "aiohttp", "snare", "extended", "opencanary")
PHASES = ("before", "middle", "restarted")
LABELS = ("snare-lab-session-cookie", "opencanary-lab-http-redirect")
TOKENS = {"matched": "M", "no_match": "–", "inconclusive": "I", "failed": "F", "prerequisite_absent": "P"}


def main(path, output):
    metadata = json.loads((path / "metadata.json").read_text(encoding="utf-8"))
    if metadata.get("status") == "incomplete":
        raise ValueError(f"Incomplete fingerprintability experiment in {path}; see metadata.json")
    with (path / "observations.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    index = {(r["tool"], r["rule"], r["phase"], r["site"], r["route"]): r for r in rows}
    if len(index) != len(rows):
        raise ValueError("Duplicate observations")
    methods = sorted({(r["tool"], r["rule"]) for r in rows})
    table = ["Phase order is before publication / after publication / after restart.",
             "M = match, – = confirmed negative, I = inconclusive, F = failed, P = replay prerequisite absent.",
             "", "| Tool and rule | Flask | aiohttp | Original SNARE | Extended SNARE | OpenCanary |",
             "|---|---|---|---|---|---|"]
    for tool, rule in methods:
        cells = [" / ".join(TOKENS[index[tool, rule, phase, site, "nginx"]["status"]]
                            for phase in PHASES) for site in SITES]
        table.append("| " + " | ".join([f"{tool} {rule}", *cells]) + " |")
    table.extend(["", "Direct backend diagnostic, before publication only.", "",
                  "| Honeydet | Flask | aiohttp | Original SNARE | Extended SNARE | OpenCanary |",
                  "|---|---|---|---|---|---|"])
    for tool, rule in methods:
        if tool == "Honeydet":
            cells = [TOKENS[index[tool, rule, "before", site, "direct"]["status"]] for site in SITES]
            table.append("| " + " | ".join([rule, *cells]) + " |")
    direct_nuclei = path / "direct-nuclei.csv"
    if direct_nuclei.is_file():
        with direct_nuclei.open(newline="", encoding="utf-8") as handle:
            direct = {(r["rule"], r["site"]): r["status"] for r in csv.DictReader(handle)}
        table.extend(["", "| Nuclei | Flask | aiohttp | Original SNARE | Extended SNARE | OpenCanary |",
                      "|---|---|---|---|---|---|"])
        for rule in sorted({rule for rule, site in direct}):
            cells = [TOKENS[direct[rule, site]] for site in SITES]
            table.append("| " + " | ".join([rule, *cells]) + " |")
    output.mkdir(parents=True)
    (output / "source.json").write_text(json.dumps({"archive": str(path)}, indent=2), encoding="utf-8")
    (output / "comparison.md").write_text("\n".join(table) + "\n", encoding="utf-8")

    hashes = metadata["rule_sha256"]
    revision = "+".join(hashes[label + ".yaml"] for label in LABELS)
    manifest = []
    for site in SITES:
        expected = LABELS if site in SITES[:2] else (LABELS[1] if site == "opencanary" else LABELS[0],)
        visits = []
        for phase in PHASES:
            results = [index["Nuclei", label, phase, site, "nginx"] for label in LABELS]
            failed = next((r for r in results if r["status"] == "failed"), None)
            if failed:
                log = Path(failed["log"]).name
                shutil.copyfile(path / log, output / log)
                visits.append(dict(status="failed", raw=log, labels=[]))
                continue
            if any(r["status"] not in ("matched", "no_match") for r in results):
                # The lab verdict schema uses "missing" for an unavailable verdict.
                visits.append(dict(status="missing", reason="inconclusive reference check", labels=[]))
                continue
            reports = [(path / r["log"]).with_suffix(".jsonl").read_text() for r in results]
            combined = f"{phase}-{site}-reference-detectors.jsonl"
            (output / combined).write_text("".join(reports), encoding="utf-8")
            visits.append(dict(status="completed", raw=combined))
        manifest.append(dict(tool="Nuclei", version="3.11.1", revision=revision,
                             settings="Two reference detectors, one fresh process per template and site per phase",
                             scenario=path.name, site=site, coverage="verified",
                             explicit_labels=expected, visits=visits))
    with (output / "reviewed.jsonl").open("w", encoding="utf-8") as handle:
        for record in manifest:
            print(json.dumps(record), file=handle)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", required=True, type=Path, help="new directory for the comparison")
    args = parser.parse_args()
    main(args.archive, args.output)
