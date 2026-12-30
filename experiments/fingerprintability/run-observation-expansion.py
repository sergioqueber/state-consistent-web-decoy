"""Run technology identification or bounded HTTP observations in isolated lab projects."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import os
import tempfile
from pathlib import Path

from fingerprint_runner import (LAB, ROOT, RUNS, SOURCE_PROJECT, archive, docker,
                                mount, prepare_lab_images, save_provenance)
from observation_report import FIELDS, PHASES, SITES, TECHNOLOGY, compare_http, plan, validate
from stock_deployment import PORTS, restart_stock, start_stock
from technology_observer import observe as identify, tool_metadata


def target(project, config, site):
    direct = config != "A"
    backend_network = direct and site == "extended"
    network = project + ("_extended-backend" if backend_network else "_lab")
    host = site + "-app" if config == "B" else site
    port = PORTS[site] if config == "C" else 8000 if direct else 80
    return network, host, port


def collect_http(output, stem, image, config, network, host, port):
    result = docker(
        "run", "--rm", "--network", network, "--cap-drop", "ALL",
        *mount(ROOT / "http_observer.py", "/probes/http_observer.py"),
        *mount(ROOT / "observation_report.py", "/probes/observation_report.py"),
        "-e", "PYTHONPATH=/app", "--entrypoint", "python", image,
        "/probes/http_observer.py", config, f"http://{host}:{port}", check=False,
    )
    archive(output, stem, result)
    if result.returncode:
        print(f"{stem}: HTTP collector exited {result.returncode}; see stderr", flush=True)
    return [dict(json.loads(line), exit=result.returncode, raw=stem + ".stdout", stderr=stem + ".stderr")
            for line in result.stdout.splitlines() if line.strip()]


def apply_lifecycle(output, compose, phase):
    result = docker(*compose, "run", "--rm", "--no-deps", "--entrypoint", "python",
                    "-v", f"{ROOT / 'fingerprint-lifecycle.py'}:/lifecycle.py:ro",
                    "-e", "PYTHONPATH=/app", "study", "/lifecycle.py", phase, check=False)
    archive(output, f"lifecycle-{phase}", result)
    result.check_returncode()


def exercise(output, mode, configurations, before_only, rows):
    stock = configurations == ("C",)
    project = f"fingerprint-observe-{mode}-{'c' if stock else 'ab'}-{output.name.rsplit('-', 1)[-1]}"
    source = os.environ.get("FINGERPRINT_SOURCE_PROJECT", SOURCE_PROJECT)
    compose = ("compose", "-p", project)
    if stock:
        compose += ("-f", str(ROOT / "fingerprint-config-c" / "compose.yaml"))
    else:
        compose += ("--project-directory", str(LAB), "--profile", "study")
    if docker(*compose, "ps", "-aq").stdout.strip():
        raise RuntimeError(f"Compose project {project} already contains containers")
    group = output / ("c" if stock else "ab")
    group.mkdir()
    try:
        if stock:
            start_stock(group, compose)
        else:
            prepare_lab_images(project, source)
            docker(*compose, "up", "-d", "--no-build", "--wait", *SITES["A"])
        for suffix in ("lab", "extended-backend"):
            result = docker("network", "inspect", "-f", "{{.Internal}}", f"{project}_{suffix}")
            if result.stdout.strip() != "true":
                raise RuntimeError("Observation networks must be internal")
        save_provenance(group / "provenance.json", ("docker", *compose), stock=stock)
        image = f"{source}-study"
        def visit(config, phase, site):
            network, host, port = target(project, config, site)
            stem = f"{config}-{phase}-{site}"
            if stock:
                ready = docker("run", "--rm", "--network", network, "--entrypoint", "python", image,
                               "-c", "import sys; from lab.experiment import wait_ready; "
                               "wait_ready(sys.argv[1], expected=None)",
                               f"http://{host}:{port}/", check=False)
                archive(group, stem + "-ready", ready)
            if mode == "technology":
                observations = [identify(group, stem + "-" + tool.lower(), tool, network, host, port)
                                for tool in TECHNOLOGY]
            else:
                observations = collect_http(group, stem, image, config, network, host, port)
            return [dict(configuration=config, phase=phase, site=site, archive=group.name, **row)
                    for row in observations]

        for phase in PHASES[configurations[0]][:1] if before_only else PHASES[configurations[0]]:
            if stock:
                if phase == "restarted":
                    restart_stock(compose)
            else:
                apply_lifecycle(group, compose, phase)
            for config in configurations:
                with ThreadPoolExecutor(max_workers=4) as executor:
                    jobs = [executor.submit(visit, config, phase, site) for site in SITES[config]]
                    for job in jobs:
                        batch = job.result()
                        rows.extend(batch)
                        with (output / "observations.jsonl").open("a", encoding="utf-8") as handle:
                            handle.writelines(json.dumps(row) + "\n" for row in batch)
            print(f"{mode}: {','.join(configurations)} / {phase}", flush=True)
    finally:
        result = docker(*compose, "down", check=False)
        archive(group, "teardown", result)
        result.check_returncode()


def write_report(output, mode, expected, rows):
    summary = validate(expected, rows)
    summary["groups"] = []
    for config, phase, site in sorted({slot[:3] for slot in expected}):
        subset = [row for row in rows if (row["configuration"], row["phase"], row["site"]) == (config, phase, site)]
        counts = validate([slot for slot in expected if slot[:3] == (config, phase, site)], subset)
        summary["groups"].append(dict(configuration=config, phase=phase, site=site, **counts))
    lines = [f"# {mode.capitalize()} observations", "",
             f"Coverage: {'complete' if summary['complete'] else 'incomplete'}, "
             f"{summary['observed']}/{summary['planned']} planned slots recorded.",
             f"Execution outcomes: {summary['execution_counts']}.",
             "See completeness.json for missing, duplicate and unexpected slots.",
             "Configuration C has no publication phase. Before is the initial phase; middle and restarted are follow-ups.", ""]
    if summary["complete"]:
        groups = {}
        for row in rows:
            key = (row["configuration"], row["phase"], row["site"])
            groups.setdefault(key, []).append(row)
        if mode == "http":
            measurements = [dict(configuration=c, phase=p, site=s, **check)
                            for (c, p, s), group in groups.items()
                            for check in compare_http(group, c, s, p)]
            summary["comparison_counts"] = dict(Counter(r["outcome"] for r in measurements))
            (output / "comparisons.json").write_text(json.dumps(measurements, indent=2), encoding="utf-8")
            lines.extend(["HTTP consistency is descriptive and supplies no detector verdicts.",
                          f"Comparison outcomes: {summary['comparison_counts']}.", "",
                          "| Config | Phase | Site | Check | Outcome | Expected | Observed |",
                          "|---|---|---|---|---|---|---|"])
            lines.extend(f"| {r['configuration']} | {r['phase']} | {r['site']} | {r['check']} | "
                         f"{r['outcome']} | {r['expected']} | {json.dumps(r['observed']).replace('|', '/')} |"
                         for r in measurements)
        else:
            lines.extend(["Technology identification supplies no honeypot verdicts.", "",
                          "| Config | Phase | Site | Tool | Status | Labels |", "|---|---|---|---|---|---|"])
            lines.extend(f"| {r['configuration']} | {r['phase']} | {r['site']} | {r['observation']} | "
                         f"{r['status']} | {'; '.join(r['labels']).replace('|', '/')} |" for r in rows)
    (output / "completeness.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary["complete"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("technology", "http"))
    parser.add_argument("--configuration", choices=("A", "B", "C", "all"), default="all")
    parser.add_argument("--before-only", action="store_true", help="bounded smoke run")
    args = parser.parse_args()
    configs = tuple(SITES) if args.configuration == "all" else (args.configuration,)
    expected = list(plan(args.mode, configs, args.before_only))
    RUNS.mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix=f"observation-{args.mode}-", dir=RUNS))
    print(output, flush=True)
    settings = dict(mode=args.mode, configurations=configs, before_only=args.before_only,
                    source_project=os.environ.get("FINGERPRINT_SOURCE_PROJECT", SOURCE_PROJECT),
                    source_sha256={name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in
                                   ("run-observation-expansion.py", "http_observer.py",
                                    "observation_report.py", "technology_observer.py")})
    (output / "settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")
    with (output / "plan.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(FIELDS)
        writer.writerows(expected)
    rows = []
    try:
        if args.mode == "technology":
            (output / "tool-versions.json").write_text(json.dumps(tool_metadata(), indent=2), encoding="utf-8")
        paired = tuple(c for c in configs if c != "C")
        if paired:
            exercise(output, args.mode, paired, args.before_only, rows)
        if "C" in configs:
            exercise(output, args.mode, ("C",), args.before_only, rows)
    finally:
        complete = write_report(output, args.mode, expected, rows)
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
