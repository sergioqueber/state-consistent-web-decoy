"""Reproduce the five-site evaluation using Linux containers."""
import concurrent.futures
import csv
import datetime
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[1]
RUNS = ROOT / "runs"
TOOLS = ROOT / ".tools"
PROJECT = "fingerprint-eval-ab"
SOURCE_PROJECT = "state-consistent-web-decoy"
NUCLEI = "projectdiscovery/nuclei@sha256:582d5546902e67052097cb2d07296c642d50a1afc5e44623cb038845df9a32eb"
HONEYDET = "honeydet-lab:30f6936"
HONEY_REV = "30f6936650ffd3fdfe499520dac94d3a8adaf046"
PUBLIC_REV = "b2a194f8fccd849733938f0ccc32990d3d93ca2a"
SITES = ("reference", "aiohttp", "snare", "extended", "opencanary")
PHASES = ("before", "middle", "restarted")
IDS = (15, 60, 430, 431, 437, 438)
COMPOSE = ("compose", "--project-directory", str(LAB), "-p", PROJECT, "--profile", "study")


def docker(*args, check=True):
    return subprocess.run(("docker", *args), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=600, check=check)


def prepare_lab_images():
    for service in ("study", "reference-app", "aiohttp-app", "snare-app", "extended-app",
                    "tanner", "extended-tanner", "opencanary-app"):
        docker("image", "tag", f"{SOURCE_PROJECT}-{service}", f"{PROJECT}-{service}")


def git(path, *args):
    return subprocess.check_output(("git", "-C", str(path), *args), text=True).strip()


def mount(path, dest):
    return ("--mount", f"type=bind,source={path},target={dest},readonly")


def prepare(output):
    honey_source = TOOLS / "honeydet"
    published_source = TOOLS / "honeypots-detection"
    for path, revision in ((honey_source, HONEY_REV), (published_source, PUBLIC_REV)):
        if git(path, "rev-parse", "HEAD") != revision or git(path, "status", "--porcelain"):
            raise RuntimeError(f"Expected clean checkout of {revision} in {path}")
    rules = output / "rules"
    rules.mkdir(parents=True)
    text = (honey_source / "signatures.yaml").read_text(encoding="utf-8")
    for block in re.split(r"(?m)(?=^  - name: )", text):
        found = re.search(r"(?m)^    id: (\d+)$", block)
        if found and int(found[1]) in IDS:
            (rules / f"honey-{found[1]}.yaml").write_text("signatures:\n" + block, encoding="utf-8")
    sources = [ROOT / "snare-lab-session-cookie.yaml", ROOT / "opencanary-lab-http-redirect.yaml",
               published_source / "templates/snare-honeypot-detection.yaml",
               *sorted((ROOT / "fingerprint-candidates").glob("*.yml"))]
    for source in sources:
        shutil.copyfile(source, rules / source.name)
    if not all((rules / f"honey-{sig}.yaml").is_file() for sig in IDS):
        raise RuntimeError("An allowlisted signature is missing")
    return rules, [rules / source.name for source in sources]


def archive(output, stem, result):
    (output / f"{stem}.stdout").write_text(result.stdout, encoding="utf-8")
    (output / f"{stem}.stderr").write_text(result.stderr, encoding="utf-8")


def honey(output, rules, phase, site, route, signature, direct_ip, *, project=PROJECT, port=None):
    host = site if route == "nginx" else direct_ip
    network = "extended-backend" if route == "direct" and site == "extended" else "lab"
    stem = f"{phase}-{site}-{route}-honey-{signature}"
    result = docker("run", "--rm", "--network", f"{project}_{network}",
                    *mount(rules, "/rules"), HONEYDET, "honeydet",
                    "-s", f"/rules/honey-{signature}.yaml", "-host", host,
                    "-port", str(port or (80 if route == "nginx" else 8000)),
                    "-b", "-sig-workers", "1", "-silent-probes", "0",
                    "-timeout", "2", "-read-cap", "4", "-debug", "-r", "json", check=False)
    archive(output, stem, result)
    report = None
    for line in reversed(result.stdout.splitlines()):
        if line.startswith("[{") or line in ("null", "[]"):
            report = json.loads(line)
            break
    replies = re.findall(r"Full Response received: HTTP/\d\.\d (\d+)", result.stdout)
    matched = any(item.get("IsHoneypot") for item in (report or []))
    error = re.search(r"Error (?:reading response|sending request)|Regex match error", result.stdout)
    status = ("failed" if result.returncode or report is None or not replies or error
              else "matched" if matched else "no_match")
    return dict(tool="Honeydet", rule=str(signature), phase=phase, site=site, route=route,
                status=status, http=",".join(replies), exit=result.returncode, log=stem + ".stdout")


def nuclei(output, template, phase, site, route="nginx", *, project=PROJECT, url=None):
    rule = re.search(r"(?m)^id: (\S+)", template.read_text()).group(1)
    stem = f"{phase}-{site}-{route}-{rule}"
    network = "extended-backend" if route == "direct" and site == "extended" else "lab"
    url = url or (f"http://{site}" if route == "nginx" else f"http://{site}-app:8000")
    result = docker("run", "--rm", "--network", f"{project}_{network}", *mount(template, "/rule.yaml"),
                    "--entrypoint", "sh", NUCLEI, "-c",
                    'mkdir -p /root/.config/nuclei && echo {} > /root/.config/nuclei/.nuclei-ignore && exec nuclei "$@"',
                    "nuclei", "-duc", "-ni", "-no-color", "-t", "/rule.yaml", "-u", url,
                    "-jsonl", "-omit-raw", "-debug", check=False)
    archive(output, stem, result)
    (output / f"{stem}.jsonl").write_text(result.stdout, encoding="utf-8")
    log = result.stderr
    replies = re.findall(r"(?m)^HTTP/\d\.\d (\d+)", log)
    valid = (result.returncode == 0 and replies and
             "Templates loaded for current scan: 1" in log and
             not re.search(r"Could not execute request|\[ERR\]|\[FTL\]", log))
    if rule in ("lab-session-cookie-replay", "lab-identical-missing-path-bodies") and len(replies) < 2:
        status = "failed"
    else:
        status = ("failed" if not valid else "matched" if result.stdout.strip() else "no_match")
    return dict(tool="Nuclei", rule=rule, phase=phase, site=site, route=route, status=status,
                http=",".join(replies), exit=result.returncode, log=stem + ".stderr")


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
                                 for path in sorted(rules.iterdir())}, editions={})
    for image in (HONEYDET, NUCLEI, "state-consistent-web-decoy-study"):
        metadata.setdefault("images", {})[image] = docker("image", "inspect", "-f", "{{.Id}}", image).stdout.strip()
    rows = []
    try:
        prepare_lab_images()
        docker(*COMPOSE, "up", "-d", "--no-build", "--wait", "--wait-timeout", "60", *SITES)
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
                honey_routes = ("nginx", "direct") if paired_routes or phase == "before" else ("nginx",)
                nuclei_routes = ("nginx", "direct") if paired_routes else ("nginx",)
                jobs = [pool.submit(honey, output, rules, phase, site, route, signature, direct_ips[site])
                        for site in SITES for route in honey_routes
                        for signature in IDS]
                jobs += [pool.submit(nuclei, output, rule, phase, site, route)
                         for site in SITES for rule in templates for route in nuclei_routes]
                rows.extend(job.result() for job in jobs)
                with (output / "observations.csv").open("w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
                    writer.writeheader()
                    writer.writerows(rows)
                (output / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
                print(f"{phase}: {len(jobs)} observations archived", flush=True)
    finally:
        teardown = docker(*COMPOSE, "down", check=False)
        archive(output, "teardown", teardown)
        teardown.check_returncode()
    print(output, flush=True)


def direct_nuclei(output):
    rules = output / "rules"
    templates = sorted(path for path in rules.iterdir() if not path.name.startswith("honey-"))
    try:
        prepare_lab_images()
        docker(*COMPOSE, "up", "-d", "--no-build", "--wait", "--wait-timeout", "60", *SITES)
        lifecycle = docker(*COMPOSE, "run", "--rm", "--no-deps", "--entrypoint", "python",
                           "-v", f"{ROOT / 'fingerprint-lifecycle.py'}:/lifecycle.py:ro",
                           "-e", "PYTHONPATH=/app", "study", "/lifecycle.py", "before")
        archive(output, "direct-nuclei-lifecycle", lifecycle)
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            jobs = [pool.submit(nuclei, output, rule, "before", site, "direct")
                    for site in SITES for rule in templates]
            rows = [job.result() for job in jobs]
        with (output / "direct-nuclei.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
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
