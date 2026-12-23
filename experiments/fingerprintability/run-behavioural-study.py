"""Run behavioural observations on the isolated A/B or C deployment."""
import argparse
import concurrent.futures
import datetime
import json
import runpy
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COMMON = runpy.run_path(str(ROOT / "run-fingerprint-expansion.py"))
docker, archive = COMMON["docker"], COMMON["archive"]
SCRIPT = ROOT / "behavioural-client.py"


def managed(output, phase, *args):
    result = docker(*args, check=False)
    archive(output, phase, result)
    if result.returncode:
        raise RuntimeError(f"{phase} failed: {result.stderr[-3000:]}")
    return result.stdout


def record_images(output, compose):
    containers = managed(output, "container-list", *compose, "ps", "-q").split()
    images = {}
    for container in containers:
        item = json.loads(docker("inspect", container).stdout)[0]
        images[item["Config"]["Labels"]["com.docker.compose.service"]] = item["Image"]
    sources = {}
    lab = COMMON["LAB"]
    for path in (lab, *(lab.parent / name for name in
                       ("snare", "tanner", "snare-extended", "tanner-extended", "opencanary"))):
        sources[path.name] = {"revision": COMMON["git"](path, "rev-parse", "HEAD"),
                              "changes": COMMON["git"](path, "status", "--porcelain")}
    (output / "deployment.json").write_text(json.dumps(dict(images=images, sources=sources), indent=2))


def run_ab(output, volumes):
    compose = COMMON["COMPOSE"]
    try:
        COMMON["prepare_lab_images"]()
        managed(output, "start", *compose, "up", "-d", "--no-build", "--wait", *COMMON["SITES"])
        record_images(output, compose)
        managed(output, "runner", *compose, "run", "--rm", "--no-deps", "--entrypoint", "python",
                "-e", "PYTHONPATH=/app", *volumes, "study", "/behavioural-client.py")
    finally:
        managed(output, "teardown", *compose, "down")


def run_c(output, volumes):
    config = ROOT / "fingerprint-config-c"
    compose = ("compose", "-p", "fingerprint-eval-c", "-f", str(config / "compose.yaml"),
               "-f", str(config / "behaviour-compose.yaml"))
    controls = ("nginx-control", "apache-control")
    decoys = ("snare", "extended", "opencanary")
    try:
        managed(output, "controls", *compose, "up", "-d", "--wait", *controls)
        managed(output, "clone", *compose, "run", "--rm", "--no-deps", "fixture-clone")
        managed(output, "start", *compose, "up", "-d", "--wait", *controls, *decoys)
        record_images(output, compose)
        for phase in ("before", "restarted"):
            if phase == "restarted":
                managed(output, "restart-controls", *compose, "restart", *controls)
                for site in decoys:
                    managed(output, f"restart-{site}", *compose, "exec", "-T", site, "python", "-c",
                            "from urllib.request import urlopen; urlopen('http://localhost:9000/restart', b'', timeout=30)")
            managed(output, f"runner-{phase}", *compose, "run", "--rm", "--no-deps", *volumes,
                    "behaviour-client", phase)
    finally:
        managed(output, "teardown", *compose, "down")


def run_nuclei(output, _volumes):
    compose = COMMON["COMPOSE"]
    template = Path(shutil.copy2(ROOT / "behavioural-nuclei" / "lab-release-page-agreement.yaml", output))
    try:
        COMMON["prepare_lab_images"]()
        managed(output, "start", *compose, "up", "-d", "--no-build", "--wait", *COMMON["SITES"])
        record_images(output, compose)
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            jobs = [pool.submit(COMMON["nuclei"], output, template, "snapshot", site, route)
                    for route in ("nginx", "direct") for site in COMMON["SITES"]]
            rows = [job.result() for job in jobs]
        for row in rows:
            report = (output / row["log"]).with_suffix(".jsonl")
            row["matchers"] = [json.loads(line).get("matcher-name") for line in report.read_text().splitlines()]
            if len(row["http"].split(",")) < 2:
                row["status"] = "incomplete_pair"
        (output / "nuclei-summary.json").write_text(json.dumps(rows, indent=2))
    finally:
        managed(output, "teardown", *compose, "down")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("configuration", choices=("ab", "c", "nuclei"))
    choice = parser.parse_args().configuration
    output = COMMON["RUNS"] / f"behavioural-{choice}-{datetime.datetime.now():%Y%m%d-%H%M%S}"
    output.mkdir(parents=True)
    print(output, flush=True)
    volumes = ("-v", f"{SCRIPT}:/behavioural-client.py:ro", "-v", f"{output}:/observations")
    {"ab": run_ab, "c": run_c, "nuclei": run_nuclei}[choice](output, volumes)
