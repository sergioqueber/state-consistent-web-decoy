"""Run technology identification or bounded HTTP observations in isolated lab projects."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import hashlib
import json
import os
import tempfile
from pathlib import Path

from fingerprint_runner import (LAB, ROOT, RUNS, SOURCE_PROJECT, archive, docker,
                                mount, prepare_lab_images, run_detector, save_provenance)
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
    result, reason = run_detector(
        "HTTP", "--network", network, "--cap-drop", "ALL",
        *mount(ROOT / "http_observer.py", "/probes/http_observer.py"),
        *mount(ROOT / "observation_report.py", "/probes/observation_report.py"),
        "-e", "PYTHONPATH=/app", "--entrypoint", "python", image,
        "/probes/http_observer.py", config, f"http://{host}:{port}",
    )
    archive(output, stem, result)
    if result.returncode:
        print(f"{stem}: HTTP collector exited {result.returncode}; see stderr", flush=True)
    rows = []
    for number, line in enumerate(result.stdout.splitlines(), 1):
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("Expected an object")
        except ValueError:
            row = {"collector_line": number}
        row.update(exit=result.returncode, raw=stem + ".stdout", stderr=stem + ".stderr")
        if result.returncode:
            row.update(status="failed", error=reason or f"HTTP collector exited {result.returncode}")
        rows.append(row)
    if result.returncode:
        rows.append(dict(exit=result.returncode, raw=stem + ".stdout", stderr=stem + ".stderr",
                         collector_error=reason or "HTTP sequence did not complete successfully"))
    return rows


def apply_lifecycle(output, compose, phase):
    result = docker(*compose, "run", "--rm", "--no-deps", "--entrypoint", "python",
                    "-v", f"{ROOT / 'fingerprint-lifecycle.py'}:/lifecycle.py:ro",
                    "-e", "PYTHONPATH=/app", "study", "/lifecycle.py", phase, check=False)
    archive(output, f"lifecycle-{phase}", result)
    result.check_returncode()


def exercise(output, mode, configurations, before_only, rows, host_timeout=20):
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
                observations = []
                for tool in TECHNOLOGY:
                    try:
                        observations.append(identify(group, stem + "-" + tool.lower(), tool, network, host, port,
                                                     host_timeout))
                    except Exception as exc:
                        observations.append(dict(collector_error=f"{tool}: {exc}"))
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
                    jobs = {executor.submit(visit, config, phase, site): site for site in SITES[config]}
                    for job in as_completed(jobs):
                        try:
                            batch = job.result()
                        except Exception as exc:
                            batch = [dict(configuration=config, phase=phase, site=jobs[job], collector_error=str(exc))]
                        rows.extend(batch)
                        with (output / "observations.jsonl").open("a", encoding="utf-8") as handle:
                            handle.writelines(json.dumps(row) + "\n" for row in batch)
            print(f"{mode}: {','.join(configurations)} / {phase}", flush=True)
    finally:
        result = docker(*compose, "down", "--volumes", check=False)
        archive(group, "teardown", result)
        result.check_returncode()


def write_report(output, mode, expected, rows):
    summary = validate(expected, rows)
    summary["groups"] = []
    for config, phase, site in sorted({slot[:3] for slot in expected}):
        subset = [row for row in rows if tuple(row.get(field) for field in FIELDS[:3]) == (config, phase, site)]
        counts = validate([slot for slot in expected if slot[:3] == (config, phase, site)], subset)
        summary["groups"].append(dict(configuration=config, phase=phase, site=site, **counts))
    lines = [f"# {mode.capitalize()} observations", "",
             f"Coverage: {'complete' if summary['complete'] else 'incomplete'}, "
             f"{summary['observed']}/{summary['planned']} planned slots received; "
             f"{summary['valid_observations']} valid unique observations.",
             f"Execution outcomes: {summary['execution_counts']}.",
             "See completeness.json for missing, duplicate, unexpected and malformed rows.",
             "Configuration C has no publication phase. Before is the initial phase; middle and restarted are follow-ups.", ""]
    if summary["complete"]:
        groups = {}
        for row in rows:
            key = (row["configuration"], row["phase"], row["site"])
            groups.setdefault(key, []).append(row)
        if mode == "http":
            measurements = [dict(configuration=c, phase=p, site=s, **check)
                            for (c, p, s), group in groups.items()
                            for check in compare_http(group, c, s, p, groups.get((c, p, "reference"), []))]
            summary["comparison_counts"] = dict(Counter(r["outcome"] for r in measurements))
            (output / "comparisons.json").write_text(json.dumps(measurements, indent=2), encoding="utf-8")
            lines.extend(["HTTP consistency is descriptive and supplies no detector verdicts.",
                          f"Comparison outcomes: {summary['comparison_counts']}.", "",
                          "| Config | Phase | Site | Check | Outcome | Expected | Observed |",
                          "|---|---|---|---|---|---|---|"])
            lines.extend(f"| {r['configuration']} | {r['phase']} | {r['site']} | {r['check']} | "
                         f"{r['outcome']} | {r['expected']} | {json.dumps(r['observed']).replace('|', '/')} |"
                         for r in measurements)
            lines.extend(["", "## Selected response evidence", "",
                          "The preview and reading-list results are descriptive. Cookie values are omitted here;",
                          "only hashes are retained in the observation archive.", "",
                          "| Config | Phase | Site | Request | Evidence |", "|---|---|---|---|---|"])
            selected = ("home-initial", "home-head", "home-returning", "home-fresh", "missing-one",
                        "missing-two", "preview", "reading-list")
            for r in rows:
                if r["observation"] not in selected and not r.get("set_cookies"):
                    continue
                fields = ("http_status", "server", "header_order", "location", "error_hr",
                          "content_type", "content_length", "preview_contains_input", "saved_edition", "error")
                evidence = {key: r[key] for key in fields if key in r and r[key] not in (None, [])}
                if r["observation"] == "reading-list":
                    evidence["saved_edition"] = r.get("saved_edition")
                if r.get("set_cookies"):
                    evidence["set_cookies"] = [{k: v for k, v in item.items() if k != "value_sha256" and v is not None}
                                               for item in r["set_cookies"]]
                if r.get("cookie_changes"):
                    evidence["jar_changes"] = [{k: item[k] for k in ("name", "path", "domain", "action")}
                                               for item in r["cookie_changes"]]
                lines.append(f"| {r['configuration']} | {r['phase']} | {r['site']} | {r['observation']} | "
                             f"{json.dumps(evidence).replace('|', '/')} |")
        else:
            initial = [r for r in rows if r["observation"] == "WhatWeb" and r["phase"] == "before"
                       and r["configuration"] in ("A", "B") and r["site"] in ("snare", "extended")]
            lines.extend(["Technology identification supplies no honeypot verdicts.",
                          "WhatWeb homepage cookies describe the same cookie mechanism as signature checks.", ""])
            for r in initial:
                names = r["evidence"].get("cookie_names", []) if r["status"] == "completed" else None
                lines.append(f"- {r['configuration']} {r['site']} initial homepage cookie names: "
                             f"{', '.join(names) or 'none reported' if names is not None else r['status']}")
            lines.extend(["", "| Config | Phase | Site | Tool | Status | Labels | Failure reason |",
                          "|---|---|---|---|---|---|---|"])
            lines.extend(f"| {r['configuration']} | {r['phase']} | {r['site']} | {r['observation']} | "
                         f"{r['status']} | {'; '.join(r['labels']).replace('|', '/')} | {r.get('reason', '')} |"
                         for r in rows)
    (output / "completeness.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary["complete"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("technology", "http"))
    parser.add_argument("--configuration", choices=("A", "B", "C", "all"), default="all")
    parser.add_argument("--before-only", action="store_true", help="bounded smoke run")
    parser.add_argument("--nmap-host-timeout", type=int, choices=(20, 45), default=20,
                        help="uniform Nmap host budget (45 seconds for the diagnostic comparison)")
    args = parser.parse_args()
    configs = tuple(SITES) if args.configuration == "all" else (args.configuration,)
    expected = list(plan(args.mode, configs, args.before_only))
    RUNS.mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix=f"observation-{args.mode}-", dir=RUNS))
    print(output, flush=True)
    settings = dict(mode=args.mode, configurations=configs, before_only=args.before_only,
                    nmap_host_timeout_seconds=args.nmap_host_timeout if args.mode == "technology" else None,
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
            exercise(output, args.mode, paired, args.before_only, rows, args.nmap_host_timeout)
        if "C" in configs:
            exercise(output, args.mode, ("C",), args.before_only, rows, args.nmap_host_timeout)
    finally:
        complete = write_report(output, args.mode, expected, rows)
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
