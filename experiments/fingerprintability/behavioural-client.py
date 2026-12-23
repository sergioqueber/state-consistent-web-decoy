"""Observe lab applications from the client side and score against a separate schedule."""
import hashlib
import json
import sys
import threading
from collections import defaultdict
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import uuid4

from flask import request
from werkzeug.serving import make_server

from lab.experiment import SESSIONS, fetch, wait_ready
from lab.site import create_app
from lab.study import CONTROLS, PATHS, TARGETS, Page

PHASES = ("before", "middle", "restarted")
CURRENT = PATHS[:2]


class Observation(Page):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag == "a":
            self.links.append(dict(attrs).get("href", ""))


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def browser():
    jar = CookieJar()
    return jar, build_opener(HTTPCookieProcessor(jar))


def read(client, origin, path):
    jar, opener = client
    outgoing = Request(origin + path)
    jar.add_cookie_header(outgoing)
    sent = outgoing.get_header("Cookie", "")
    row = dict(path=path, sent_cookie_names=[part.split("=")[0].strip()
                                           for part in sent.split(";") if "=" in part])
    try:
        try:
            response = opener.open(Request(origin + path), timeout=10)
        except HTTPError as exc:
            response = exc
        with response:
            body = response.read()
            page = Observation()
            page.feed(body.decode("utf-8", errors="replace"))
            row.update(status=response.status, edition=page.edition,
                       text=" ".join(" ".join(page.text).split()),
                       sha256=hashlib.sha256(body).hexdigest(),
                       final_path=urlsplit(response.url).path,
                       set_cookie_names=[value.split("=", 1)[0]
                                         for value in response.headers.get_all("Set-Cookie", [])],
                       links=page.links)
    except (OSError, URLError) as exc:
        row.update(error=str(exc), status=None, edition=None, text=None, links=[])
    row["jar"] = {cookie.name: fingerprint(cookie.value) for cookie in jar}
    return row


def collect(origin, site, phase, clients, bookmark, paths):
    result = []
    for i in range(SESSIONS):
        visitor = f"return-{i}" if i < SESSIONS // 2 else f"{phase}-fresh-{i}"
        client = clients.setdefault(visitor, browser())
        for path in paths:
            row = read(client, origin, path)
            result.append(dict(site=site, phase=phase, visitor=visitor, role="current", **row))
            if bookmark is None and path == "/release-notes":
                for href in row["links"]:
                    link = urlsplit(urljoin(origin + path, href))
                    if link.netloc == urlsplit(origin).netloc and link.path.startswith("/releases/"):
                        bookmark = link.path
                        break
        if bookmark is not None:
            result.append(dict(site=site, phase=phase, visitor=visitor, role="bookmark",
                               **read(client, origin, bookmark)))
    return result, bookmark


def legitimate_session_controls(output):
    """Genuine Flask positive and negative controls for anonymous cookie policies."""
    for policy in ("stable", "rotate"):
        state = output / f"control-state-{policy}"
        state.mkdir()
        app = create_app(state)

        @app.after_request
        def set_identifier(response):
            if policy == "rotate" or not request.cookies.get("visitor"):
                response.set_cookie("visitor", uuid4().hex, httponly=True, samesite="Lax")
            return response

        server = make_server("127.0.0.1", 0, app)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            clients = {}
            for phase in ("before", "middle"):
                rows, _ = collect(f"http://127.0.0.1:{server.server_port}", f"flask-{policy}",
                                  phase, clients, None, ("/",))
                yield from rows
        finally:
            server.shutdown()
            thread.join()
            server.server_close()


def paired(output):
    routes = {
        "A": {site: f"http://{site}" for site in TARGETS},
        "B": {site: f"http://{site}-app:8000" for site in TARGETS},
    }
    for scenario in ("steady", "publication", "staggered"):
        for site in TARGETS:
            endpoint = f"http://{site}-app:9000"
            wait_ready(endpoint + "/health")
            fetch(endpoint + "/reset", b"")
        for origins in routes.values():
            for origin in origins.values():
                wait_ready(origin + "/", expected=None)
        clients = defaultdict(dict)
        bookmarks = {}
        for phase in PHASES:
            if phase == "middle":
                for site in CONTROLS if scenario == "publication" else ("reference",) if scenario == "staggered" else ():
                    fetch(f"http://{site}-app:8000/_publish", b"")
            if phase == "restarted":
                if scenario == "staggered":
                    fetch("http://aiohttp-app:8000/_publish", b"")
                for site in TARGETS:
                    fetch(f"http://{site}-app:9000/restart", b"")
            for config, origins in routes.items():
                for site, origin in origins.items():
                    key = (config, site)
                    rows, bookmarks[key] = collect(origin, site, phase, clients[key],
                                                   bookmarks.get(key), CURRENT)
                    for row in rows:
                        yield dict(config=config, scenario=scenario, **row)
            print(f"{scenario} / {phase}", flush=True)
    for row in legitimate_session_controls(output):
        yield dict(config="S", scenario="legitimate-session", **row)


def static_phase(phase):
    ports = {"nginx-control": 80, "apache-control": 80, "snare": 8000, "extended": 8000,
             "opencanary": 8000}
    for site, port in ports.items():
        origin = f"http://{site}:{port}"
        wait_ready(origin + "/", expected=None)
        rows, _ = collect(origin, site, phase, {}, None, ("/",))
        for row in rows:
            yield dict(config="C", scenario="static", **row)


if __name__ == "__main__":
    output = Path("/observations")
    if len(sys.argv) > 1:
        phase = sys.argv[1]
        rows = static_phase(phase)
        filename = f"c-{phase}.jsonl"
    else:
        rows = paired(output)
        filename = "ab-requests.jsonl"
    with (output / filename).open("w") as stream:
        for row in rows:
            stream.write(json.dumps(row) + "\n")
