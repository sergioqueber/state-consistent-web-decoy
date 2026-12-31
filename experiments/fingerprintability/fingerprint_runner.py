"""Shared detector setup, Docker execution, and result archiving for A/B and C."""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import as_completed
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[1]
sys.path.insert(0, str(LAB))
from lab.provenance import save as save_provenance

RUNS = ROOT / "runs"
TOOLS = ROOT / ".tools"
PROJECT = "fingerprint-eval-ab"
SOURCE_PROJECT = os.environ.get("FINGERPRINT_SOURCE_PROJECT", "state-consistent-web-decoy")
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


def run_detector(tool, *args):
    name = f"fingerprint-{tool.lower()}-{uuid4().hex}"
    try:
        return docker("run", "--rm", "--name", name, *args, check=False), ""
    except subprocess.TimeoutExpired as exc:
        def partial(value):
            return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value or ""

        reason = f"{tool} process timed out after {exc.timeout:g} seconds"
        # A timed-out Docker client may have left its container running.
        try:
            docker("rm", "-f", name, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
        result = subprocess.CompletedProcess(exc.cmd, 124, partial(exc.stdout), partial(exc.stderr) + "\n" + reason + "\n")
        return result, reason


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


def honey(output, rules, phase, site, route, signature, direct_ip, *, project=PROJECT, port=None, configuration=None):
    host = site if route == "nginx" else direct_ip
    network = "extended-backend" if route == "direct" and site == "extended" else "lab"
    stem = f"{phase}-{site}-{route}-honey-{signature}"
    result, reason = run_detector("Honeydet", "--network", f"{project}_{network}",
                        *mount(rules, "/rules"), HONEYDET, "honeydet",
                        "-s", f"/rules/honey-{signature}.yaml", "-host", host,
                        "-port", str(port or (80 if route == "nginx" else 8000)),
                        "-b", "-sig-workers", "1", "-silent-probes", "0",
                        "-timeout", "2", "-read-cap", "4", "-debug", "-r", "json")
    archive(output, stem, result)
    status, replies = parse_honeydet(result.stdout, result.stderr, result.returncode)
    return dict(tool="Honeydet", rule=str(signature), phase=phase, site=site, route=route,
                status=status, http=",".join(replies), exit=result.returncode, log=stem + ".stdout",
                configuration=configuration or ("A" if route == "nginx" else "B"), reason=reason)


def http_origin(value):
    if not isinstance(value, str) or any(c.isspace() for c in value):
        return None
    try:
        url = urlsplit(value)
        default = {"http": 80, "https": 443}.get(url.scheme)
        if default is not None and url.hostname and url.username is None and url.password is None:
            return url.scheme, url.hostname, url.port if url.port is not None else default
    except ValueError:
        pass
    return None


def parse_nuclei(stdout, stderr, returncode, rule, target):
    replies = re.findall(r"(?m)^HTTP/\d\.\d (\d+)", stderr)
    if returncode or re.search(r"Could not execute request|\[ERR\]|\[FTL\]", stderr):
        return "failed", replies, "Detector execution failed; see archived output"
    required = 2 if rule in ("lab-session-cookie-replay", "lab-identical-missing-path-bodies") else 1
    if len(replies) < required or "Templates loaded for current scan: 1" not in stderr:
        return "inconclusive", replies, "Insufficient HTTP or template-load evidence"
    if rule == "snare-honeypot-detection" and not re.search(r"(?m)^GET / HTTP/1337\r?$", stderr):
        return "inconclusive", replies, "The published template's intended request was not observed in the request log"

    expected = http_origin(target)
    findings = [line for line in stdout.splitlines() if line.strip()]
    for line in findings:
        try:
            finding = json.loads(line)
        except json.JSONDecodeError:
            return "inconclusive", replies, "Malformed or partial Nuclei JSONL"
        if not isinstance(finding, dict) or finding.get("template-id") != rule:
            return "inconclusive", replies, "Unexpected Nuclei finding or template"
        urls = [finding[key] for key in ("url", "matched-at") if key in finding]
        # Nuclei 3.11.1 prefixes the input URL with one slash for some raw HTTP findings.
        origins = [http_origin(url[1:] if isinstance(url, str) and url.startswith(("/http://", "/https://"))
                               else url) for url in urls]
        if not expected or not origins or any(origin != expected for origin in origins):
            return "inconclusive", replies, "Nuclei finding target does not match the requested origin"
        # Nuclei's host field may omit the port even for a non-default HTTP endpoint.
        if "host" in finding:
            host = finding["host"]
            if not isinstance(host, str) or host.lower() not in (expected[1], f"{expected[1]}:{expected[2]}"):
                return "inconclusive", replies, "Nuclei finding host does not match the requested host"
    if findings:
        return "matched", replies, ""
    if re.search(r"(?m)^\[INF\] Scan completed[^\n]*No results found\.", stderr):
        return "no_match", replies, ""
    return "inconclusive", replies, "No explicit completed negative verdict"


def nuclei(output, template, phase, site, route="nginx", *, project=PROJECT, url=None, configuration=None):
    rule = re.search(r"(?m)^id: (\S+)", template.read_text()).group(1)
    stem = f"{phase}-{site}-{route}-{rule}"
    network = "extended-backend" if route == "direct" and site == "extended" else "lab"
    url = url or (f"http://{site}" if route == "nginx" else f"http://{site}-app:8000")
    result, reason = run_detector("Nuclei", "--network", f"{project}_{network}", *mount(template, "/rule.yaml"),
                    "--entrypoint", "sh", NUCLEI, "-c",
                    'mkdir -p /root/.config/nuclei && echo {} > /root/.config/nuclei/.nuclei-ignore && exec nuclei "$@"',
                    "nuclei", "-duc", "-ni", "-no-color", "-t", "/rule.yaml", "-u", url,
                    "-jsonl", "-omit-raw", "-debug")
    archive(output, stem, result)
    (output / f"{stem}.jsonl").write_text(result.stdout, encoding="utf-8")
    status, replies, diagnostic = parse_nuclei(result.stdout, result.stderr, result.returncode, rule, url)
    return dict(tool="Nuclei", rule=rule, phase=phase, site=site, route=route, status=status,
                http=",".join(replies), exit=result.returncode, log=stem + ".stderr",
                configuration=configuration or ("A" if route == "nginx" else "B"), reason=reason or diagnostic)


def write_observations(output, rows, filename="observations.csv"):
    """Save rule-by-site results in the same schema as the archived evaluations."""
    temporary = output / (filename + ".tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(output / filename)


def collect_checks(output, jobs, rows, filename="observations.csv"):
    """Checkpoint completed checks and drain independent futures before raising errors."""
    errors = []
    for job in as_completed(jobs):
        try:
            row = job.result()
        except Exception as exc:
            errors.append(exc)
            with (output / "collector-errors.jsonl").open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({"check": jobs[job], "error": repr(exc)}) + "\n")
            continue
        rows.append(row)
        write_observations(output, rows, filename)
    if errors:
        raise RuntimeError(f"{len(errors)} detector collector error(s); see collector-errors.jsonl") from errors[0]
