"""Build pinned condition images and archive isolated Docker experiments."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import random
import subprocess
import tarfile
import threading
import time
from uuid import uuid4

from fixture import digest, write_fixture


ROOT = Path(__file__).resolve().parents[3]
TOOLS = Path(__file__).resolve().parent
REVISIONS = {
    "A": "92f73e302f0f5032796782504ffbf9ce5df1ec8f",
    "B": "6cdfdcdfd754ba85ec9306c9e685d201567cb721",
    "C": "2cb6c676bdc1535b5e0f4e8c5745eb0acb1b0d64",
    "D": "6878e83c20f52bba2dfce7983d7b3ef83b43a177",
}
BASE = "fidelity-final-performance-extended-app"
TANNER = "fidelity-integration3-extended-tanner"
STUDY = "fidelity-integration3-aiohttp-app"
REDIS = "redis:7-alpine"
TANNER_REVISION = "232a6fa1e8fd7ad35317337e15bcf119624db4d5"

SOURCE_AUDIT = """
import hashlib, json, pathlib, sys
repo = pathlib.Path('/app')
package = sys.argv[1]
files = {p.relative_to(repo).as_posix(): p for p in (repo / package).rglob('*.py')}
files['bin/' + package] = repo / ('start-' + package)
print(json.dumps({key: hashlib.sha256(path.read_bytes().replace(b'\\r\\n', b'\\n')).hexdigest()
                  for key, path in files.items()}, sort_keys=True))
"""

STORAGE = """
from pathlib import Path
import json, sqlite3
root = Path('/tmp/snare/profile-state')
pages = Path('/tmp/task4-pages')
files = {p.name: p.stat().st_size for p in root.iterdir() if p.is_file()}
inventory = {}
refresh = root / 'refresh.sqlite'
if refresh.exists():
    with sqlite3.connect(f'{refresh.as_uri()}?mode=ro', uri=True) as db:
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        table = 'refresh_resources_v2' if 'refresh_resources_v2' in names else 'resources'
        inventory = dict(db.execute(f'SELECT path,length(body) FROM {table}'))
print(json.dumps(dict(files=files, clone_bytes=sum(p.stat().st_size for p in pages.rglob('*') if p.is_file()),
                      prepared_inventory=inventory, prepared_bytes=sum(inventory.values()))))
"""


def command(*args, env=None, check=True, timeout=180, cwd=ROOT):
    return subprocess.run(args, cwd=cwd, env=env, encoding="utf-8", errors="replace", timeout=timeout,
                          capture_output=True, check=check)


def image_id(tag):
    return command("docker", "image", "inspect", tag, "--format", "{{.Id}}").stdout.strip()


def output(directory, name, result):
    (directory / (name + ".stdout")).write_text(result.stdout, encoding="utf-8")
    (directory / (name + ".stderr")).write_text(result.stderr, encoding="utf-8")
    return result


def save(path, result):
    pending = path.with_suffix(path.suffix + ".tmp")
    pending.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    pending.replace(path)


def archive(revision, repo, package, path):
    if not path.exists():
        command("git", "archive", "--format=tar", "--output", str(path), revision, package, f"bin/{package}", cwd=repo)
    with path.open("rb") as stream:
        identity = subprocess.check_output(["git", "get-tar-commit-id"], stdin=stream, cwd=repo).decode().strip()
    if identity != revision:
        raise RuntimeError(f"Existing build context {path} is from {identity}, expected {revision}")
    with tarfile.open(path) as tar:
        return {member.name: digest(tar.extractfile(member).read().replace(b"\r\n", b"\n"))
                for member in tar.getmembers() if member.isfile() and
                (member.name.endswith(".py") or member.name == f"bin/{package}")}


def prepare(root, provenance_file=None):
    build = root / "build"
    build.mkdir(parents=True, exist_ok=True)
    base = image_id(BASE)
    previous = json.loads(provenance_file.read_text()) if provenance_file is not None else None
    if base != "sha256:20831536bd292ec5d109acfeb25689360f11aebaed98e457887321998da635d7" and previous is None:
        raise RuntimeError(f"Unexpected Task 3 base image {base}")
    expected = {}
    images = {}
    for cell, revision in REVISIONS.items():
        context = build / cell
        context.mkdir(exist_ok=True)
        expected[cell] = archive(revision, ROOT, "snare", context / "source.tar")
        image = f"fidelity-final-performance-{cell.lower()}"
        if cell == "D":
            image = BASE
        else:
            (context / "Dockerfile").write_text(f"""FROM {BASE}
USER root
RUN rm -r /app/snare
ADD source.tar /source
RUN mv /source/snare /app/snare && mv /source/bin/snare /app/start-snare
USER nobody
""", encoding="utf-8")
            output(context, "build", command("docker", "build", "--network", "none", "-t", image, str(context),
                                              check=False)).check_returncode()
        images[cell] = {"tag": image, "id": image_id(image), "revision": revision, "object_format": "sha1"}

    expected["tanner"] = archive(TANNER_REVISION, ROOT.parent / "tanner-extended",
                                 "tanner", build / "tanner-source.tar")
    checks = {cell: (entry["tag"], "snare") for cell, entry in images.items()} | {"tanner": (TANNER, "tanner")}
    dependency_sets = {}
    for cell, (tag, package) in checks.items():
        actual = json.loads(command("docker", "run", "--rm", "--network", "none", "--entrypoint", "python",
                                    tag, "-c", SOURCE_AUDIT, package).stdout)
        if actual != expected[cell]:
            raise RuntimeError(f"Incorrect image source for {cell}: " +
                               repr(sorted(key for key in actual.keys() | expected[cell].keys()
                                           if actual.get(key) != expected[cell].get(key))))
        dependencies = command("docker", "run", "--rm", "--network", "none", "--entrypoint", "python", tag, "-c",
                               "import sys,subprocess; print(sys.version); subprocess.run([sys.executable,'-m','pip',"
                               "'freeze','--all'], check=True)").stdout
        dependency_sets[cell] = dependencies
    if len({dependency_sets[cell] for cell in REVISIONS}) != 1:
        raise RuntimeError("The four sensor runtime dependencies differ")
    if previous is not None and dependency_sets != previous["dependencies"]:
        raise RuntimeError("Rebuilt images differ from the recorded Python environment")
    siblings = {}
    for name in ("snare", "tanner", "tanner-extended", "opencanary", "historical-fidelity-lab", "state-consistent-web-decoy"):
        repo = ROOT.parent / name
        identifiers = command("git", "rev-parse", "--show-object-format", "HEAD", cwd=repo).stdout.splitlines()
        siblings[name] = dict(object_format=identifiers[0], revision=identifiers[1],
                              status=command("git", "status", "--porcelain", cwd=repo).stdout.splitlines())
    fingerprint_pin = command("git", "rev-parse", "refs/pins/fingerprintability-pr7",
                              cwd=ROOT.parent / "state-consistent-web-decoy").stdout.strip()
    save(root / "conditions.json", dict(conditions=images, base_image=base, expected_source=expected,
         siblings=siblings, fingerprintability_pin=fingerprint_pin,
         docker=dict(engine=command("docker", "version", "--format", "{{.Server.Version}}").stdout.strip(),
                     vm=command("docker", "info", "--format", "{{.NCPU}} {{.MemTotal}} {{.OperatingSystem}}").stdout.strip()),
         images={tag: image_id(tag) for tag in (STUDY, TANNER, REDIS)},
         dependencies=dependency_sets, rebuilt_base=base != "sha256:20831536bd292ec5d109acfeb25689360f11aebaed98e457887321998da635d7",
         initial_git_status=command("git", "status", "--porcelain").stdout.splitlines()))


@contextmanager
def stats(run, containers):
    stopped = threading.Event()

    def monitor():
        with (run / "stats.jsonl").open("a", encoding="utf-8") as file:
            while not stopped.is_set():
                start = time.time_ns()
                try:
                    result = command("docker", "stats", "--no-stream", "--format", "{{json .}}", *containers.values(),
                                     timeout=12)
                    rows = [json.loads(row) for row in result.stdout.splitlines()]
                    record = dict(start_ns=start, end_ns=time.time_ns(), samples=rows)
                except (subprocess.SubprocessError, ValueError) as error:
                    record = dict(start_ns=start, end_ns=time.time_ns(), failure=type(error).__name__)
                file.write(json.dumps(record) + "\n")
                file.flush()
                stopped.wait(.25)

    thread = threading.Thread(target=monitor)
    thread.start()
    try:
        yield
    finally:
        stopped.set()
        thread.join()


def experiment(root, plan, project):
    conditions = json.loads((root / "conditions.json").read_text())
    cell, mode, scenario, repeat, scale = (plan[key] for key in ("cell", "mode", "scenario", "repeat", "scale"))
    run = root / project
    run.mkdir()
    print(f"{project} {cell} {mode} {scenario} repetition {repeat}", flush=True)
    write_fixture(run / "fixture", mode, size=plan["size"], scale=scale)
    vars = dict(TASK4_SENSOR=conditions["conditions"][cell]["tag"], TASK4_STUDY=STUDY, TASK4_TANNER=TANNER,
                TASK4_REDIS=REDIS, TASK4_TOOLS=TOOLS.as_posix(), TASK4_RUN=run.as_posix(),
                TASK4_TRACE=str(int(mode != "static")))
    env = dict(os.environ, **vars)
    compose = ("docker", "compose", "-p", project, "-f", str(TOOLS / "compose.yaml"))
    config = dict(plan, phase="prepared", project=project, cell=cell, args=vars,
                  config_sha256=digest((TOOLS / "compose.yaml").read_bytes()),
                  tools={path.name: digest(path.read_bytes()) for path in TOOLS.glob("*.py")},
                  fixture={p.relative_to(run).as_posix(): digest(p.read_bytes()) for p in (run / "fixture").rglob("*")
                           if p.is_file()}, status="incomplete", started_ns=time.time_ns())

    def checkpoint(phase):
        config["phase"] = phase
        save(run / "settings.json", config)

    def local(label, *cmd, timeout=180):
        return output(run, label, command(*compose, *cmd, env=env, check=False, timeout=timeout))

    checkpoint("prepared")
    try:
        local("compose", "config", "--format", "json").check_returncode()
        local("startup", "up", "-d", "--no-build", "--wait", "sensor").check_returncode()
        info = {}
        for component in ("sensor", "tanner", "tanner-redis", "origin"):
            container = command(*compose, "ps", "-q", component, env=env).stdout.strip()
            detail = json.loads(command("docker", "inspect", container).stdout)[0]
            info[component] = dict(id=detail["Id"], image=detail["Image"], name=detail["Name"].lstrip("/"),
                                   cpu=detail["HostConfig"]["NanoCpus"], memory=detail["HostConfig"]["Memory"])
            expected_image = conditions["conditions"][cell]["id"] if component == "sensor" else conditions["images"][
                {"tanner": TANNER, "tanner-redis": REDIS, "origin": STUDY}[component]]
            if detail["Image"] != expected_image:
                raise RuntimeError(f"Incorrect running image for {component}")
        config["containers"] = info
        host_start = time.time_ns()
        clock = local("clock", "exec", "-T", "origin", "python", "-c", "import time; print(time.time_ns())")
        host_end = time.time_ns()
        clock.check_returncode()
        vm_ns = int(clock.stdout.strip())
        config["clock"] = dict(vm_minus_host_ns=vm_ns - (host_start + host_end) // 2,
                               offset_uncertainty_ns=(host_end - host_start) // 2)
        for component, package, key in (("sensor", "snare", cell), ("tanner", "tanner", "tanner")):
            actual = local("source-" + component, "exec", "-T", component, "python", "-c", SOURCE_AUDIT, package)
            actual.check_returncode()
            if json.loads(actual.stdout) != conditions["expected_source"][key]:
                raise RuntimeError(f"Running source differs for {component}")
            profile = local("profile-" + component, "exec", "-T", component, "python", "-c",
                            "import pathlib,hashlib; print(hashlib.sha256(pathlib.Path('/fixture/profile.json')"
                            ".read_bytes()).hexdigest())")
            profile.check_returncode()
            if profile.stdout.strip() != config["fixture"]["fixture/profile.json"]:
                raise RuntimeError(f"Mounted profile differs for {component}")
        local("storage-before", "exec", "-T", "sensor", "python", "-c", STORAGE).check_returncode()
        checkpoint("collecting")
        with stats(run, {component: record["id"] for component, record in info.items()}):
            rates = plan["rates"]
            options = ["--rates", *map(str, rates), "--idle", str(plan["idle"]), "--seconds", str(plan["seconds"]),
                       "--concurrency", str(plan["concurrency"])]
            if scenario in ("background", "conditional"):
                client = ["--entrypoint", "python", "client", "/tools/capabilities.py"]
            else:
                client = ["client"]
            try:
                result = local("client", "run", "--rm", "-T", "--no-deps", *client, scenario, *options, timeout=160)
            except subprocess.TimeoutExpired as error:
                for stream in ("stdout", "stderr"):
                    raw = getattr(error, stream) or b""
                    (run / ("client-timeout." + stream)).write_bytes(raw)
                raise
        config["client_exit"] = result.returncode
        local("tanner-events", "exec", "-T", "tanner", "cat", "/events/events.jsonl").check_returncode()
        local("storage-after", "exec", "-T", "sensor", "python", "-c", STORAGE).check_returncode()
        result.check_returncode()
        if json.loads((run / "client-end.json").read_text())["pending"]:
            raise RuntimeError("The outbox did not drain before archival")
        checkpoint("archived")
    finally:
        try:
            if "containers" in config and not (run / "tanner-events.stdout").exists():
                local("tanner-events", "exec", "-T", "tanner", "cat", "/events/events.jsonl")
            local("deployment", "logs", "--no-color")
        finally:
            cleanup = local("teardown", "down", "-v", "--remove-orphans")
            config["cleanup_exit"] = cleanup.returncode
            config["ended_ns"] = time.time_ns()
            save(run / "settings.json", config)
            cleanup.check_returncode()
    config["status"] = "collected"
    checkpoint("complete")
    return project


def plan_for(cell, mode, scenario, repeat, rates, seconds, *, scale=0, size=16384):
    return dict(cell=cell, mode=mode, scenario=scenario, repeat=repeat, rates=rates, seconds=seconds,
                idle=4, concurrency=8, scale=scale, size=size)


def main(args):
    root = args.output.resolve()
    root.mkdir(exist_ok=True, parents=True)
    if args.command == "prepare":
        prepare(root, args.baseline_provenance)
        return
    if args.command == "lifecycle":
        plans = [plan_for("D", "queries", "lifecycle", 1, [12, 36], 5)]
    elif args.command == "sessions":
        plans = [plan_for("D", "paths", "sessions", 1, [12], 5)]
    elif args.command == "pilot":
        plans = [plan_for(cell, "static", "workload", 0, args.rates, args.seconds) for cell in ("A", "D")]
    elif args.command == "performance":
        order = ["A", "B", "C", "D"]
        random.Random(3024).shuffle(order)
        plans = []
        for repeat in range(1, args.repeats + 1):
            block = order[repeat % 4:] + order[:repeat % 4]
            rates = args.rates if repeat % 2 else args.rates[::-1]
            plans.extend(plan_for(cell, "static", "workload", repeat, rates, args.seconds) for cell in block)
    elif args.command == "capabilities":
        plans = [plan_for(cell, "paths", "background", 1, [args.rates[0]], args.seconds) for cell in ("C", "D")]
        plans.append(plan_for("D", "queries", "conditional", 1, args.rates, args.seconds))
    else:
        plans = [plan_for(cell, "paths", "workload", index, [args.rates[0]], args.seconds, scale=scale, size=size)
                 for index in range(1, args.repeats + 1) for cell, scale, size in
                 (("C", 0, 16384), ("D", 0, 16384), ("D", 8, 16384), ("D", 8, 65536))]
        plans.extend(plan_for("D", "queries", "workload", index, [args.rates[0]], args.seconds)
                     for index in range(1, args.repeats + 1))
    series = root / (args.command + "-series-" + uuid4().hex[:8])
    series.mkdir()
    save(series / "plan.json", plans)
    results = []
    for plan in plans:
        started = time.time_ns()
        project = "task4-" + uuid4().hex[:12]
        results.append(dict(plan=plan, project=project, collected=False, started_ns=started))
        save(series / "progress.json", results)
        try:
            experiment(root, plan, project)
            results[-1]["collected"] = True
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
            results[-1]["error"] = str(error)
            print(f"FAILED {plan}: {error}", flush=True)
        save(series / "progress.json", results)
    if any(not result["collected"] for result in results):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "lifecycle", "sessions", "pilot", "performance",
                                            "scaling", "capabilities"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--seconds", type=int, default=5)
    parser.add_argument("--rates", nargs="+", type=int, default=[12, 36])
    parser.add_argument("--baseline-provenance", type=Path, help="verify rebuilt image dependencies")
    main(parser.parse_args())

