"""Extended-only reading-list experiment. The host owns the temporary backend pause."""
import fcntl
import hashlib
import inspect
import json
import subprocess
import time
from uuid import uuid4

from .provenance import ROOT
from .study import duplicate_counts, events_by_request


def request(path, method, cookie, request_id):
    import json
    from http.cookies import SimpleCookie
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    headers = {"X-Lab-Id": request_id}
    if cookie:
        headers["Cookie"] = "sess_uuid=" + cookie
    req = Request("http://extended" + path, method=method, headers=headers)
    try:
        response = urlopen(req, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        cookies = SimpleCookie()
        cookies.load(response.headers.get("Set-Cookie", ""))
        body = response.read()
        result = {"status": response.status}
        if response.headers.get_content_type() == "application/json":
            result["body"] = json.loads(body)
        token = cookies.get("sess_uuid")
        return result, token.value if token else None


def run(directory, compose):
    rows = []
    start = time.monotonic()
    listing = "/reading-list/current"

    def docker(*args):
        return subprocess.check_output((*compose, *args), cwd=ROOT, text=True, timeout=90).strip()

    def visit(step, path, method, cookie=None):
        key = uuid4().hex
        script = inspect.getsource(request) + "\nimport sys,json\nprint(json.dumps(request(*json.load(sys.stdin))))"
        raw = subprocess.check_output((*compose, "exec", "-T", "extended-app", "python", "-c", script),
                                      cwd=ROOT, text=True, input=json.dumps([path, method, cookie, key]), timeout=15)
        result, token = json.loads(raw)
        row = dict(step=step, elapsed_seconds=time.monotonic()-start, id=key, path=path, method=method,
                   session_sha256=hashlib.sha256(token.encode()).hexdigest() if token else None, **result)
        rows.append(row)
        with (directory / "requests.jsonl").open("a") as out:
            out.write(json.dumps(row) + "\n")
        return token, result

    def pending():
        return int(docker("exec", "-T", "extended-app", "python", "-c",
                          "from urllib.request import urlopen; print(urlopen('http://localhost:9000/telemetry/pending', timeout=3).read().decode())"))

    lock = directory.parent / ".experiment.lock"
    with lock.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        active, first = visit("seed-active", listing, "POST")
        idle, second = visit("seed-idle", listing, "POST")
        saved = first.get("body", {}).get("saved_edition")
        if (not active or not idle or active == idle or type(saved) is not int or first["status"] != 200
                or second["status"] != 200 or second.get("body", {}).get("saved_edition") != saved):
            raise RuntimeError("Could not establish two independent saved selections; see requests.jsonl")
        docker("pause", "extended-tanner")
        try:
            paused_at = time.monotonic()
            time.sleep(40)
            renewed, page = visit("active-page", "/", "GET", active)
            time.sleep(max(0, paused_at + 80 - time.monotonic()))
            current, selection = visit("active-selection", listing, "GET", renewed or active)
            replacement, expired = visit("replay-idle-cookie", listing, "GET", idle)
            backlog = pending()
        finally:
            docker("unpause", "extended-tanner")
        recovered, after = visit("after-recovery", listing, "GET", current or active)
        deadline = time.monotonic() + 45
        remaining = pending()
        while remaining and time.monotonic() < deadline:
            time.sleep(0.5)
            remaining = pending()
        ids = [row["id"] for row in rows]
        script = ("import json,sys; from lab.study import read_events; "
                  "print(json.dumps(list(read_events('extended', set(sys.argv[1:])))))")
        events = json.loads(docker("run", "--rm", "--no-deps", "study", "python", "-c", script, *ids))
        (directory / "extended-events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        by_id = events_by_request(events)
        summary = dict(scenario="session-outage", scope="extended only", idle_timeout_seconds=75,
                       active_continuity=(active == renewed == current and page["status"] == 200 and
                                          selection["status"] == 200 and selection.get("body") == {"saved_edition": saved}),
                       idle_expiry=(bool(replacement) and replacement not in (idle, active) and
                                    expired["status"] == 200 and expired.get("body") == {"saved_edition": None}),
                       recovery=(recovered == active and after["status"] == 200 and after.get("body") == {"saved_edition": saved}),
                       pending_during_pause=backlog, pending_at_collection=remaining, requests=len(ids),
                       matched=len(by_id), missing=sorted(set(ids)-by_id.keys()), **duplicate_counts(by_id))
        (directory / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
