"""Reproduce the five-site evaluation using Linux containers."""
import concurrent.futures
import datetime
import hashlib
import json
from pathlib import Path

from fingerprint_runner import (
    COMPOSE, HONEYDET, HONEY_REV, IDS, LAB, NUCLEI, PHASES, PROJECT,
    PUBLIC_REV, ROOT, RUNS, SITES, SOURCE_PROJECT, archive, collect_checks, docker, git, honey, nuclei,
    prepare, prepare_lab_images, save_provenance,
)


def main(paired_routes=False):
    prefix = "fingerprint-config-ab-" if paired_routes else "fingerprint-expansion-"
    output = RUNS / (prefix + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    rules, templates = prepare(output)
    metadata = dict(honeydet=HONEY_REV, published_templates=PUBLIC_REV,
                    sources={path.name: dict(commit=git(path, "rev-parse", "HEAD"),
                                            local_changes=git(path, "status", "--porcelain"))
                             for path in (LAB, *(LAB.parent / name for name in
                                                ("snare", "tanner", "snare-extended", "tanner-extended",
                                                 "opencanary")))},
                    rule_sha256={path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                                 for path in sorted(rules.iterdir())}, editions={},
                    expected_phases=PHASES, completed_phases=[], status="incomplete")
    for image in (HONEYDET, NUCLEI, f"{SOURCE_PROJECT}-study"):
        metadata.setdefault("images", {})[image] = docker("image", "inspect", "-f", "{{.Id}}", image).stdout.strip()
    def checkpoint():
        temporary = output / "metadata.json.tmp"
        temporary.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        temporary.replace(output / "metadata.json")

    checkpoint()
    rows = []
    try:
        prepare_lab_images()
        docker(*COMPOSE, "up", "-d", "--no-build", "--wait", "--wait-timeout", "60", *SITES)
        save_provenance(output / "provenance.json", ("docker", *COMPOSE))
        direct_ips = {}
        for service in ("reference-app", "aiohttp-app", "snare-app", "extended-app",
                        "tanner", "extended-tanner", "opencanary-app",
                        "reference", "aiohttp", "snare", "extended", "opencanary"):
            container = docker(*COMPOSE, "ps", "-q", service).stdout.strip()
            metadata["images"][service] = docker("inspect", "-f", "{{.Image}}", container).stdout.strip()
            if service.endswith("-app"):
                networks = json.loads(docker("inspect", "-f", "{{json .NetworkSettings.Networks}}",
                                             container).stdout)
                network = "extended-backend" if service == "extended-app" else "lab"
                direct_ips[service.removesuffix("-app")] = networks[f"{PROJECT}_{network}"]["IPAddress"]
        metadata["direct_ips"] = direct_ips
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            for phase in PHASES:
                lifecycle = docker(*COMPOSE, "run", "--rm", "--no-deps", "--entrypoint", "python",
                                   "-v", f"{ROOT / 'fingerprint-lifecycle.py'}:/lifecycle.py:ro",
                                   "-e", "PYTHONPATH=/app", "study", "/lifecycle.py", phase)
                archive(output, f"lifecycle-{phase}", lifecycle)
                metadata["editions"][phase] = json.loads(lifecycle.stdout)
                checkpoint()
                honey_routes = ("nginx", "direct") if paired_routes or phase == "before" else ("nginx",)
                nuclei_routes = ("nginx", "direct") if paired_routes else ("nginx",)
                jobs = {pool.submit(honey, output, rules, phase, site, route, signature, direct_ips[site]):
                        (phase, site, route, "Honeydet", signature)
                        for site in SITES for route in honey_routes
                        for signature in IDS}
                jobs.update({pool.submit(nuclei, output, rule, phase, site, route):
                             (phase, site, route, "Nuclei", rule.name)
                             for site in SITES for rule in templates for route in nuclei_routes})
                collect_checks(output, jobs, rows)
                metadata["completed_phases"].append(phase)
                checkpoint()
                print(f"{phase}: {len(jobs)} observations archived", flush=True)
    finally:
        teardown = docker(*COMPOSE, "down", check=False)
        archive(output, "teardown", teardown)
        teardown.check_returncode()
    metadata["status"] = "complete"
    checkpoint()
    print(output, flush=True)


def direct_nuclei(output):
    rules = output / "rules"
    templates = sorted(path for path in rules.iterdir() if not path.name.startswith("honey-"))
    try:
        prepare_lab_images()
        docker(*COMPOSE, "up", "-d", "--no-build", "--wait", "--wait-timeout", "60", *SITES)
        save_provenance(output / "direct-provenance.json", ("docker", *COMPOSE))
        lifecycle = docker(*COMPOSE, "run", "--rm", "--no-deps", "--entrypoint", "python",
                           "-v", f"{ROOT / 'fingerprint-lifecycle.py'}:/lifecycle.py:ro",
                           "-e", "PYTHONPATH=/app", "study", "/lifecycle.py", "before")
        archive(output, "direct-nuclei-lifecycle", lifecycle)
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            jobs = {pool.submit(nuclei, output, rule, "before", site, "direct"):
                    ("before", site, "direct", "Nuclei", rule.name)
                    for site in SITES for rule in templates}
            collect_checks(output, jobs, [], "direct-nuclei.csv")
    finally:
        teardown = docker(*COMPOSE, "down", check=False)
        archive(output, "direct-nuclei-teardown", teardown)
        teardown.check_returncode()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paired-routes", action="store_true")
    parser.add_argument("--direct-nuclei", type=Path, metavar="ARCHIVE",
                        help="add a fresh before-publication direct-backend diagnostic")
    args = parser.parse_args()
    if args.direct_nuclei:
        direct_nuclei(args.direct_nuclei.resolve())
    else:
        main(args.paired_routes)
