"""Shared detector setup, Docker execution, and result archiving for A/B and C."""
import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[1]
sys.path.insert(0, str(LAB))
from lab.provenance import save as save_provenance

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


def prepare_lab_images(project=PROJECT, source=SOURCE_PROJECT):
    for service in ("study", "reference-app", "aiohttp-app", "snare-app", "extended-app",
                    "tanner", "extended-tanner", "opencanary-app"):
        docker("image", "tag", f"{source}-{service}", f"{project}-{service}")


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


def parse_honeydet(stdout, stderr, returncode):
    """Classify one allowlisted HTTP signature using Honeydet 1.9.2 output."""
    log = re.sub(r"\x1b\[[0-9;]*m", "", stdout)
    replies = re.findall(r"^\[Debug\] Full Response received: HTTP/\d\.\d (\d+)", log, re.M)
    diagnostic = re.compile(
        r"^\[Debug\] (?:Error (?:reading response|sending request)|Unable to (?:connect|reconnect)"
        r"|Regex match error)|^\[Verbose\] [^\n]*\bunreachable=true\)",
        re.M,
    )
    if returncode or diagnostic.search(log) or diagnostic.search(stderr):
        return "failed", replies

    # A transport reply and a process exit of zero do not imply a detector verdict.
    # The pinned version may emit a fallback false object even on a failed probe.
    if not replies or not log.strip():
        return "inconclusive", replies
    try:
        report = json.loads(log.strip().splitlines()[-1])
    except json.JSONDecodeError:
        return "inconclusive", replies
    if not isinstance(report, list) or len(report) != 1 or not isinstance(report[0], dict):
        return "inconclusive", replies
    verdict = report[0].get("IsHoneypot")
    if verdict is True:
        return "matched", replies
    if verdict is False and re.search(
        r"^\[Debug\] (?:Regex match result: false|Comparing string: Response contains Output\? false)$",
        log, re.M,
    ):
        return "no_match", replies
    return "inconclusive", replies


def honey(output, rules, phase, site, route, signature, direct_ip, *, project=PROJECT, port=None):
    host = site if route == "nginx" else direct_ip
    network = "extended-backend" if route == "direct" and site == "extended" else "lab"
    stem = f"{phase}-{site}-{route}-honey-{signature}"
    try:
        result = docker("run", "--rm", "--network", f"{project}_{network}",
                        *mount(rules, "/rules"), HONEYDET, "honeydet",
                        "-s", f"/rules/honey-{signature}.yaml", "-host", host,
                        "-port", str(port or (80 if route == "nginx" else 8000)),
                        "-b", "-sig-workers", "1", "-silent-probes", "0",
                        "-timeout", "2", "-read-cap", "4", "-debug", "-r", "json", check=False)
    except subprocess.TimeoutExpired as exc:
        # TimeoutExpired carries bytes even in subprocess text mode.
        stdout = (exc.stdout or b"").decode("utf-8", errors="replace")
        stderr = (exc.stderr or b"").decode("utf-8", errors="replace")
        result = subprocess.CompletedProcess(exc.cmd, 124, stdout, stderr + "\nHoneydet process timed out\n")
    archive(output, stem, result)
    status, replies = parse_honeydet(result.stdout, result.stderr, result.returncode)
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
    required = 2 if rule in ("lab-session-cookie-replay", "lab-identical-missing-path-bodies") else 1
    if result.returncode or re.search(r"Could not execute request|\[ERR\]|\[FTL\]", log):
        status = "failed"
    elif len(replies) < required or "Templates loaded for current scan: 1" not in log:
        status = "inconclusive"
    elif result.stdout.strip():
        status = "matched"
    elif "No results found." in log:
        status = "no_match"
    else:
        status = "inconclusive"
    return dict(tool="Nuclei", rule=rule, phase=phase, site=site, route=route, status=status,
                http=",".join(replies), exit=result.returncode, log=stem + ".stderr")


def write_observations(output, rows, filename="observations.csv"):
    """Save rule-by-site results in the same schema as the archived evaluations."""
    with (output / filename).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
