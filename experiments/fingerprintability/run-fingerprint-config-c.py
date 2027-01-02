"""Clone the genuine nginx control and evaluate the isolated default deployment."""
import concurrent.futures
import datetime
import hashlib
import json

from fingerprint_runner import (
    HONEYDET, HONEY_REV, IDS, NUCLEI, PUBLIC_REV, ROOT, RUNS,
    archive, collect_checks, docker, honey, nuclei, prepare, save_provenance,
)
from stock_deployment import PORTS, restart_stock, start_stock

PROJECT = "fingerprint-eval-c"
CONFIG = ROOT / "fingerprint-config-c"
COMPOSE = ("compose", "-p", PROJECT, "-f", str(CONFIG / "compose.yaml"))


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
        start_stock(output, COMPOSE)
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
                    restart_stock(COMPOSE)
                for site, port in PORTS.items():
                    network = f"{PROJECT}_" + ("extended-backend" if site == "extended" else "lab")
                    ready = docker("run", "--rm", "--network", network, "--entrypoint", "sh",
                                   NUCLEI, "-ec",
                                   'for i in $(seq 1 25); do wget -q -T 2 -O /dev/null "$1" && exit 0; sleep 1; done; exit 1',
                                   "ready", f"http://{site}:{port}/", check=False)
                    archive(output, f"ready-{phase}-{site}", ready)
                    ready.check_returncode()
                jobs = {pool.submit(honey, output, rules, phase, site, "direct", sig, ips[site],
                                    project=PROJECT, port=port, configuration="C"):
                        (phase, site, "direct", "Honeydet", sig)
                        for site, port in PORTS.items() for sig in IDS}
                jobs.update({pool.submit(nuclei, output, rule, phase, site, "direct", project=PROJECT,
                                         url=f"http://{site}:{port}", configuration="C"):
                             (phase, site, "direct", "Nuclei", rule.name)
                             for site, port in PORTS.items() for rule in templates})
                collect_checks(output, jobs, rows)
                print(f"C {phase}: {len(jobs)} observations archived", flush=True)
    finally:
        teardown = docker(*COMPOSE, "down", check=False)
        archive(output, "teardown", teardown)
        teardown.check_returncode()
    print(output, flush=True)


if __name__ == "__main__":
    main()
