"""Clone the genuine nginx control and evaluate the isolated default deployment."""
import concurrent.futures
import datetime
import hashlib
import json

from fingerprint_runner import (
    HONEYDET, HONEY_REV, IDS, NUCLEI, PUBLIC_REV, ROOT, RUNS,
    archive, docker, honey, nuclei, prepare, save_provenance, write_observations,
)

PROJECT = "fingerprint-eval-c"
CONFIG = ROOT / "fingerprint-config-c"
COMPOSE = ("compose", "-p", PROJECT, "-f", str(CONFIG / "compose.yaml"))
PORTS = {"nginx-control": 80, "apache-control": 80, "snare": 8000, "extended": 8000,
         "opencanary": 8000}


def main():
    output = RUNS / ("fingerprint-config-c-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    rules, templates = prepare(output)
    meta = dict(publication="unsupported: static site and default skin",
                honeydet_revision=HONEY_REV, public_revision=PUBLIC_REV,
                images={}, hashes={})
    for path in sorted((*CONFIG.iterdir(), *rules.iterdir())):
        if path.is_file():
            meta["hashes"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    for image in (HONEYDET, NUCLEI):
        meta["images"][image] = docker("image", "inspect", "-f", "{{.Id}}", image).stdout.strip()
    try:
        start = docker(*COMPOSE, "up", "-d", "--wait", "nginx-control", "apache-control", check=False)
        archive(output, "controls-start", start)
        start.check_returncode()
        clone = docker(*COMPOSE, "run", "--rm", "--no-deps", "fixture-clone", check=False)
        archive(output, "clone", clone)
        clone.check_returncode()
        start = docker(*COMPOSE, "up", "-d", "--wait", "--wait-timeout", "60", *PORTS, check=False)
        archive(output, "deployment-start", start)
        start.check_returncode()
        save_provenance(output / "provenance.json", ("docker", *COMPOSE), stock=True)
        ips = {}
        for site in (*PORTS, "tanner", "extended-tanner"):
            container = docker(*COMPOSE, "ps", "-q", site).stdout.strip()
            meta["images"][site] = docker("inspect", "-f", "{{.Image}}", container).stdout.strip()
            networks = json.loads(docker("inspect", "-f", "{{json .NetworkSettings.Networks}}",
                                         container).stdout)
            network = "extended-backend" if site in ("extended", "extended-tanner") else "lab"
            ips[site] = networks[f"{PROJECT}_{network}"]["IPAddress"]
        (output / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        rows = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            for phase in ("before", "restarted"):
                if phase == "restarted":
                    docker(*COMPOSE, "restart", "nginx-control", "apache-control")
                    for site in ("snare", "extended", "opencanary"):
                        docker(*COMPOSE, "exec", "-T", site, "python", "-c",
                               "from urllib.request import urlopen; urlopen('http://localhost:9000/restart', b'', timeout=30)")
                for site, port in PORTS.items():
                    network = f"{PROJECT}_" + ("extended-backend" if site == "extended" else "lab")
                    ready = docker("run", "--rm", "--network", network, "--entrypoint", "sh",
                                   NUCLEI, "-ec",
                                   'for i in $(seq 1 25); do wget -q -T 2 -O /dev/null "$1" && exit 0; sleep 1; done; exit 1',
                                   "ready", f"http://{site}:{port}/", check=False)
                    archive(output, f"ready-{phase}-{site}", ready)
                    ready.check_returncode()
                jobs = [pool.submit(honey, output, rules, phase, site, "direct", sig, ips[site],
                                    project=PROJECT, port=port) for site, port in PORTS.items()
                        for sig in IDS]
                jobs += [pool.submit(nuclei, output, rule, phase, site, "direct", project=PROJECT,
                                     url=f"http://{site}:{port}") for site, port in PORTS.items()
                         for rule in templates]
                rows.extend(job.result() for job in jobs)
                write_observations(output, rows)
                print(f"C {phase}: {len(jobs)} observations archived", flush=True)
    finally:
        teardown = docker(*COMPOSE, "down", check=False)
        archive(output, "teardown", teardown)
        teardown.check_returncode()
    print(output, flush=True)


if __name__ == "__main__":
    main()
