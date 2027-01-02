"""Run PR #6's automatic publication client with a prebuilt integration image."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
from uuid import uuid4


OVERRIDE = """
services:
  extended-app:
    image: ${INTEGRATION_SNARE_IMAGE}
  extended-tanner:
    image: ${INTEGRATION_TANNER_IMAGE}
  refresh-origin:
    image: ${INTEGRATION_STUDY_IMAGE}
    volumes:
      - ./lab:/app/lab:ro
  study:
    image: ${INTEGRATION_STUDY_IMAGE}
    volumes:
      - ./lab:/app/lab:ro
      - ${INTEGRATION_OUTPUT}:/integration-output
"""

QUERY_OVERRIDE = """
  extended-app:
    volumes:
      - ${INTEGRATION_OUTPUT}/query-profile.json:/app/publication-profile.json:ro
  extended-tanner:
    volumes:
      - ${INTEGRATION_OUTPUT}/query-profile.json:/app/publication-profile.json:ro
  refresh-origin:
    entrypoint: [python, /app/task3-query-origin.py]
    volumes:
      - ${INTEGRATION_OUTPUT}/task3-query-origin.py:/app/task3-query-origin.py:ro
"""

QUERY_SOURCES = {"/?edition=%31&lang=en": "/releases/1?edition=%31&lang=en",
                 "/?lang=en&edition=%31": "/release-notes?lang=en&edition=%31"}

STATE = """
import json
import sqlite3
with sqlite3.connect('file:/tmp/snare/profile-state/events.sqlite?mode=ro', uri=True) as db:
    pending = db.execute('SELECT COUNT(*) FROM pending').fetchone()[0]
with sqlite3.connect('file:/tmp/snare/profile-state/refresh.sqlite?mode=ro', uri=True) as db:
    generation, = db.execute('SELECT generation FROM snapshot').fetchone()
print(json.dumps({'pending': pending, 'generation': generation}))
"""
STATE_V2 = STATE.replace(
    "generation, = db.execute('SELECT generation FROM snapshot').fetchone()",
    "generation, edition, revision = db.execute('SELECT generation, edition, origin_revision "
    "FROM refresh_snapshot_v2').fetchone()",
).replace("'generation': generation", "'generation': generation, 'edition': edition, 'origin_revision': revision")
VISITOR_PROBE = """
from contextlib import closing
import http.client
import json
import sys

def visit(method, suffix, tag=None):
    headers = {'User-Agent': 'refresh-validator-fixture', 'X-Lab-Id': sys.argv[1] + suffix}
    if tag is not None:
        headers['If-None-Match'] = tag
    with closing(http.client.HTTPConnection('127.0.0.1', 8000, timeout=5)) as client:
        client.request(method, '/', headers=headers)
        reply = client.getresponse()
        return dict(id=headers['X-Lab-Id'], status=reply.status, method=method, etag=reply.getheader('ETag'),
                    length=reply.getheader('Content-Length'), body_bytes=len(reply.read()),
                    cookie=reply.getheader('Set-Cookie') is not None)

initial = visit('GET', '-get')
if initial['status'] != 200 or not initial['etag']:
    raise SystemExit('Missing public visitor validator')
rows = [initial, visit('GET', '-conditional', initial['etag']), visit('HEAD', '-head', initial['etag'])]
for row in rows[1:]:
    if row['status'] != 304 or row['length'] is not None or row['body_bytes'] or row['cookie']:
        raise SystemExit('Unexpected conditional response')
print(json.dumps(rows))
"""
BACKEND_EVENTS = r"""
import json
import sys
import time
from pathlib import Path

keys = set(sys.argv[1:])
source = Path('/events/events.jsonl')
deadline = time.monotonic() + 10
while time.monotonic() < deadline:
    rows = []
    if source.exists():
        for line in source.read_text().splitlines(keepends=True):
            if not line.endswith('\n'):
                break
            event = json.loads(line)
            headers = {k.lower(): v for k, v in event.get('headers', {}).items()}
            key = headers.get('x-lab-id')
            if key in keys:
                rows.append(dict(id=key, **{name: event.get(name) for name in
                    ('status', 'snapshot_generation', 'publication_edition', 'origin_revision',
                     'anonymous', 'refresh_resource', 'event_id', 'path')}))
    if {row['id'] for row in rows} == keys:
        print(json.dumps(rows))
        break
    time.sleep(.1)
else:
    raise SystemExit('Conditional visitor events did not arrive')
"""


def code_digest(package, entrypoint):
    """Use the same relative path representation on Windows and in Docker."""
    import hashlib
    from pathlib import Path

    package = Path(package)
    files = sorted(package.rglob("*.py"), key=lambda path: path.relative_to(package).as_posix())
    if not files:
        raise ValueError(f"No Python modules found in {package}")
    digest = hashlib.sha256()
    inputs = [("entrypoint", Path(entrypoint))]
    inputs.extend((path.relative_to(package).as_posix(), path) for path in files)
    for name, path in inputs:
        digest.update(name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def main(args):
    lab = args.lab.resolve()
    output_parent = args.output.resolve()
    output = output_parent / ("refresh-task1-" + uuid4().hex[:12])
    output.mkdir(parents=True)
    print(output, flush=True)
    variables = dict(INTEGRATION_OUTPUT=output.as_posix(), INTEGRATION_SNARE_IMAGE=args.snare,
                     INTEGRATION_TANNER_IMAGE=args.tanner, INTEGRATION_STUDY_IMAGE=args.study)
    env_file = output / "images.env"
    env_file.write_text("".join(f"{key}={json.dumps(value)}\n" for key, value in variables.items()),
                        encoding="utf-8")
    overlay = output / "images.compose.yaml"
    manifest = lab / "experiments/refresh/profile.json"
    overlay.write_text(OVERRIDE, encoding="utf-8")
    compose = ["docker", "compose", "--env-file", str(env_file), "-p", output.name, "-f", "compose.yaml",
               "-f", "experiments/refresh/compose.yaml", "-f", str(overlay), "--profile", "study"]
    if args.queries:
        profile = json.loads(manifest.read_text(encoding="utf-8"))
        profile["refresh"]["resources"].update(QUERY_SOURCES)
        manifest = output / "query-profile.json"
        manifest.write_text(json.dumps(profile, indent=2), encoding="utf-8")
        fixture = Path(__file__).with_name("task3-query-origin.py")
        shutil.copyfile(fixture, output / fixture.name)
        query_overlay = output / "queries.compose.yaml"
        query_overlay.write_text("services:\n" + QUERY_OVERRIDE, encoding="utf-8")
        compose[compose.index("--profile"):compose.index("--profile")] = ["-f", str(query_overlay)]

    def run(*command, check=True):
        return subprocess.run(command, cwd=lab, encoding="utf-8", capture_output=True, check=check)

    def archive(name, result):
        (output / (name + ".stdout")).write_text(result.stdout, encoding="utf-8")
        (output / (name + ".stderr")).write_text(result.stderr, encoding="utf-8")
        return result

    settings = {
        "state": "incomplete", "project": output.name,
        "queries": QUERY_SOURCES if args.queries else None,
        "sources": {name: run("git", "-C", str(path), "rev-parse", "HEAD").stdout.strip()
                    for name, path in (("lab", lab), ("snare-extended", lab.parent / "snare-extended"),
                                       ("tanner-extended", lab.parent / "tanner-extended"))},
        "images": {name: run("docker", "image", "inspect", tag, "--format", "{{.Id}}").stdout.strip()
                   for name, tag in (("snare-extended", args.snare), ("tanner-extended", args.tanner),
                                     ("study", args.study))},
    }

    def save():
        (output / "settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")

    save()
    try:
        archive("startup", run(*compose, "up", "-d", "--no-build", "--pull", "never", "--wait", "extended",
                               check=False)).check_returncode()
        from runpy import run_path
        provenance = run_path(str(lab / "lab/provenance.py"))["save"]
        provenance.__globals__["code_digest"] = code_digest
        provenance(output / "provenance.json", compose, sensor="extended", manifest=manifest)
        record = json.loads((output / "provenance.json").read_text(encoding="utf-8"))
        if record["warnings"]:
            raise RuntimeError(f"Image/profile provenance warnings: {record['warnings']}")
        archive("client", run(*compose, "run", "--rm", "-T", "--no-deps", "--pull", "never", "study",
                              "python", "-m", "lab.refresh_study", "--client", "automatic", "publication",
                              "/integration-output", check=False)).check_returncode()
        observed = json.loads((output / "client.json").read_text(encoding="utf-8"))
        if (observed["first_complete_s"] is None or observed["interrupted_origin_503s"] <= 0
                or observed["interrupted_rounds_with_content_change"]
                or not all(observed["session_continuity"].values()) or not observed["distinct_visitor_sessions"]):
            raise RuntimeError("Publication, outage retention or visitor-state evidence is incomplete")
        if args.schema == 2:
            probe = archive("visitor-probe", run(*compose, "exec", "-T", "extended-app", "python", "-c",
                                                 VISITOR_PROBE, uuid4().hex, check=False))
            probe.check_returncode()
            rows = json.loads(probe.stdout)
            events = archive("conditional-events", run(*compose, "exec", "-T", "extended-tanner", "python", "-c",
                                                       BACKEND_EVENTS, *(row["id"] for row in rows), check=False))
            events.check_returncode()
            delivered = json.loads(events.stdout)
            if (len(rows) != len(delivered) or {row["id"]: row["status"] for row in rows}
                    != {event["id"]: event["status"] for event in delivered}
                    or any(event["publication_edition"] != 2 or not event["snapshot_generation"]
                           or event["refresh_resource"] != "/" or not event["anonymous"]
                           or not event["event_id"] for event in delivered)):
                raise RuntimeError("Conditional status or generation telemetry did not match the visitor response")
            settings["conditional_visitor"] = rows
            settings["conditional_telemetry"] = delivered
        if args.queries:
            script = Path(__file__).with_name("task3-query-visitor.py").read_text(encoding="utf-8")
            rows = []
            for phase in ("published", "restarted"):
                if phase == "restarted":
                    archive("restart", run(*compose, "restart", "extended-app", check=False)).check_returncode()
                probe = archive("query-" + phase, run(*compose, "exec", "-T", "extended-app", "python", "-c",
                                                       script, phase, uuid4().hex, *QUERY_SOURCES, check=False))
                probe.check_returncode()
                rows.extend(json.loads(probe.stdout))
            delivered = archive("query-events", run(*compose, "exec", "-T", "extended-tanner", "python", "-c",
                                                    BACKEND_EVENTS, *(row["id"] for row in rows), check=False))
            delivered.check_returncode()
            events = json.loads(delivered.stdout)
            expected = {row["id"]: (row["status"], row["target"]) for row in rows}
            if (len(rows) != len(events) or expected != {row["id"]: (row["status"], row["path"]) for row in events}
                    or any(row["publication_edition"] != 2 or not row["snapshot_generation"]
                           or not row["origin_revision"] or not row["event_id"]
                           or (row["path"] in QUERY_SOURCES and
                               (row["path"] != row["refresh_resource"] or not row["anonymous"])) for row in events)):
                raise RuntimeError("Live query HTTP and TANNER observations differ")
            settings.update(query_visitor=rows, query_telemetry=events)
        state = json.loads(run(*compose, "exec", "-T", "extended-app", "python", "-c",
                               STATE_V2 if args.schema == 2 else STATE).stdout)
        settings["state_after"] = state
        if state["pending"] or state.get("edition", state["generation"]) != 2:
            raise RuntimeError(f"Unexpected persisted state: {state}")
    finally:
        deployment = archive("deployment", run(*compose, "logs", "--no-color", check=False))
        cleanup = archive("teardown", run(*compose, "down", "-v", check=False))
        save()
        cleanup.check_returncode()
    if args.queries:
        settings["query_origin"] = [json.loads(line.split("TASK3_ORIGIN ", 1)[1])
                                    for line in deployment.stdout.splitlines() if "TASK3_ORIGIN " in line]
        if set(QUERY_SOURCES.values()) != {row["raw_target"] for row in settings["query_origin"]}:
            save()
            raise RuntimeError("Configured raw origin request targets were not all observed")
    settings["state"] = "complete"
    save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--snare", default="fidelity-integration1-extended-app")
    parser.add_argument("--tanner", default="fidelity-task6-extended-tanner")
    parser.add_argument("--study", default="fidelity-task6-study")
    parser.add_argument("--schema", type=int, choices=(1, 2), default=1)
    parser.add_argument("--queries", action="store_true", help="run the Task 3 query fixture on schema 2")
    args = parser.parse_args()
    if args.queries and args.schema != 2:
        parser.error("--queries requires --schema 2")
    main(args)
