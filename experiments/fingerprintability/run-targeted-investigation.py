"""Run bounded clone-fidelity and visitor sequences in separate local Compose projects."""
import argparse
import json
import os
import tempfile
import time
from collections import Counter
from pathlib import Path
from uuid import uuid4

from fingerprint_runner import LAB, ROOT, RUNS, SOURCE_PROJECT, archive, docker, prepare_lab_images, save_provenance

FIXTURE = ROOT / "targeted"
BASE = "reference-fixture"
CLONE_PATHS = ("/", "/only-slash/", "/only-slash", "/directory/", "/directory", "/colors",
               "/colors?shade=red", "/colors?shade=blue", "/colors?shade=green", "/asset.txt",
               "/accepted", "/go", "/missing-item", "/form")
DIRECT = {BASE: BASE, "snare": "snare-app", "extended": "extended-app"}
CLIENTS = ("client-one", "client-two")
EVENT_SCRIPT = r"""
import json, sys
from pathlib import Path
ids = set(sys.argv[1:])
log = Path('/events/events.jsonl')
if log.exists():
    for line in log.open():
        if not line.endswith('\n'):
            break
        event = json.loads(line)
        headers = {k.lower(): v for k, v in event.get('headers', {}).items()}
        key = headers.get('x-lab-id')
        if key in ids:
            message = (event.get('response_msg') or {}).get('response', {}).get('message', {})
            decision = (message.get('detection') or {}) if isinstance(message, dict) else {}
            peer = event.get('peer') or {}
            print(json.dumps(dict(id=key, event_id=event.get('event_id'), method=event.get('method'),
                                  path=event.get('path'), detection=decision.get('name'),
                                  peer=peer.get('ip') if isinstance(peer, dict) else None,
                                  post_fields=sorted(event['post_data']) if isinstance(event.get('post_data'), dict) else [],
                                  observed_action=event.get('observed_action'))))
"""


def steps(mode):
    sites = (BASE, "snare", "extended")
    if mode == "clone":
        for site in sites:
            for path in CLONE_PATHS:
                yield (site, CLIENTS[0], "get-" + path, "GET", path, None)
            for form in ("urlencoded", "multipart-text"):
                yield (site, CLIENTS[0], form, "POST", "/form", form)
        yield (BASE, CLIENTS[0], "reference-file", "POST", "/form", "reference-file")
        return
    for site in sites:
        for client in CLIENTS:
            yield (site, client, "home", "GET", "/", None)
        yield (site, CLIENTS[0], "preview", "GET", "/release-notes/preview?text=field-guide", None)
        if site != "snare":
            yield (site, CLIENTS[0], "save", "POST", "/reading-list/current", None)
            yield (site, CLIENTS[1], "independent-selection", "GET", "/reading-list/current", None)
            yield (site, CLIENTS[0], "returning-selection", "GET", "/reading-list/current", None)
        yield (site, CLIENTS[0], "after-restart", "GET", "/" if site == "snare" else "/reading-list/current", None)
    for site in ("snare", "extended"):
        yield (site, CLIENTS[0], "backend-paused", "GET", "/", None)
        yield (site, CLIENTS[0], "backend-recovered", "GET", "/", None)


def checked_jsonl(text):
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def completeness(plan, rows):
    fields = ("site", "client", "step", "method", "path", "form")
    counts = Counter(tuple(row.get(k) for k in fields) for row in rows)
    expected = set(plan)
    missing = expected - counts.keys()
    extra = counts.keys() - expected
    duplicates = [slot for slot, n in counts.items() if n > 1]
    invalid = [row.get("id") for row in rows if row.get("execution") not in ("completed", "failed", "inconclusive")
               or (row["execution"] == "completed" and not (
                   type(row.get("status")) is int and 100 <= row["status"] <= 599
                   and isinstance(row.get("body_sha256"), str) and len(row["body_sha256"]) == 64))]
    return dict(complete=not (missing or extra or duplicates or invalid), planned=len(plan), observed=len(rows),
                missing=sorted(missing, key=repr), unexpected=sorted(extra, key=repr),
                duplicates=duplicates, invalid=invalid)


def run(mode, output):
    output.mkdir()
    os.environ["TARGETED_DIR"] = str(FIXTURE)
    source = os.environ.get("FINGERPRINT_SOURCE_PROJECT", SOURCE_PROJECT)
    project = f"fingerprint-targeted-{mode}-{output.name.rsplit('-', 1)[-1]}"
    stock = mode == "clone"
    base = ROOT / "fingerprint-config-c" / "compose.yaml" if stock else LAB / "compose.yaml"
    compose = ("compose", "-p", project, "-f", str(base), "-f", str(FIXTURE / "compose.yaml"))
    compose += ("-f", str(FIXTURE / "clone-compose.yaml")) if stock else ("--profile", "study")
    planned = list(steps(mode))
    (output / "plan.json").write_text(json.dumps(planned, indent=2), encoding="utf-8")
    rows = []
    completed = False
    pending_count = None
    telemetry_drained = None

    def command(stem, *args):
        result = docker(*compose, *args, check=False)
        archive(output, stem, result)
        result.check_returncode()
        return result.stdout

    def ready(services):
        for alias in services:
            command("ready-" + alias, "exec", "-T", CLIENTS[0], "python", "-c",
                    "import sys; from lab.experiment import wait_ready; wait_ready(sys.argv[1], expected=None)",
                    f"http://{alias}:8000/")

    def visit(step):
        site, client, label, method, path, form = step
        host = site if stock else DIRECT[site]
        request_id = uuid4().hex
        response = command(request_id, "exec", "-T", client, "python", "/targeted/probe.py",
                           json.dumps([f"http://{host}:8000", method, path, request_id, form]))
        row = dict(id=request_id, site=site, client=client, step=label, method=method, path=path, form=form,
                   **json.loads(response))
        rows.append(row)
        with (output / "requests.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row) + "\n")

    try:
        if not stock:
            prepare_lab_images(project, source)
        command("startup", "up", "-d", "--no-build", "--wait", BASE, *CLIENTS)
        for network in ("lab", "extended-backend"):
            result = docker("network", "inspect", "-f", "{{.Internal}}", f"{project}_{network}")
            if result.stdout.strip() != "true":
                raise RuntimeError("Targeted experiment requires internal networks")
        clients = {}
        for client in CLIENTS:
            container = command("container-" + client, "ps", "-q", client).strip()
            result = docker("inspect", "-f", "{{json .NetworkSettings.Networks}}", container)
            clients[client] = {network: data["IPAddress"] for network, data in json.loads(result.stdout).items()}
        for network in ("lab", "extended-backend"):
            addresses = {client.get(f"{project}_{network}") for client in clients.values()}
            if not all(addresses) or len(addresses) != len(CLIENTS):
                raise RuntimeError("Clients must have distinct origins on both internal networks")
        (output / "clients.json").write_text(json.dumps(clients, indent=2), encoding="utf-8")
        ready((BASE,))
        if stock:
            command("cloner", "run", "--rm", "--no-deps", "fixture-clone")
            command("clone-startup", "up", "-d", "--no-build", "--wait", "snare", "extended")
            ready(("snare", "extended"))
        else:
            command("profile-startup", "up", "-d", "--no-build", "--wait", "snare-app", "extended-app")
            ready(("snare-app", "extended-app"))
        save_provenance(output / "provenance.json", ("docker", *compose), stock=stock)
        restarted = set()
        for step in planned:
            site, _, label, *_ = step
            if not stock and label == "after-restart" and site != BASE and site not in restarted:
                command("restart-" + site, "exec", "-T", DIRECT[site], "python", "-c",
                        "from urllib.request import urlopen; urlopen('http://127.0.0.1:9000/restart', b'', timeout=25)")
                restarted.add(site)
            if label == "backend-paused":
                service = "tanner" if site == "snare" else "extended-tanner"
                command("pause-" + site, "pause", service)
                try:
                    visit(step)
                finally:
                    command("unpause-" + site, "unpause", service)
            else:
                visit(step)
        if not stock:
            deadline = time.monotonic() + 10
            while True:
                pending = command("pending", "exec", "-T", "extended-app", "python", "-c",
                                  "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:9000/telemetry/pending', timeout=3).read().decode())")
                pending_count = int(pending)
                if pending_count == 0 or time.monotonic() >= deadline:
                    break
                time.sleep(0.5)
            telemetry_drained = pending_count == 0
        events = []
        for site, service in (("snare", "tanner"), ("extended", "extended-tanner")):
            ids = [row["id"] for row in rows if row["site"] == site]
            events.extend(dict(site=site, **row) for row in checked_jsonl(
                command("events-" + site, "exec", "-T", service, "python", "-c", EVENT_SCRIPT, *ids)
            ))
        (output / "events.json").write_text(json.dumps(events, indent=2), encoding="utf-8")
        completed = True
    finally:
        coverage = completeness(planned, rows)
        coverage["telemetry_collected"] = completed
        coverage["telemetry_pending"] = pending_count
        coverage["telemetry_drained"] = telemetry_drained
        (output / "completeness.json").write_text(json.dumps(coverage, indent=2), encoding="utf-8")
        command("teardown", "down", "--volumes")
    return coverage["complete"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("clone", "profile"))
    args = parser.parse_args()
    RUNS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="fingerprint-targeted-") as unique:
        output = RUNS / f"targeted-{args.mode}-{Path(unique).name.rsplit('-', 1)[-1]}"
        print(output, flush=True)
        raise SystemExit(0 if run(args.mode, output) else 1)
