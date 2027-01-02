"""Generate identical starting representations and explicit refresh profiles."""

import hashlib
import json


ROOT = "/"
HTML = "/html"
BINARY = "/binary"
REDIRECT = "/redirect"
MISSING = "/missing"
SAVED = "/reading-list/current"
LEFT = "/doc?q=%61&x=1"
RIGHT = "/doc?x=1&q=%61"
OPTIONAL = "/doc?q=optional"
CAPTURED = "/doc?q=retained"
PRIVATE = "/doc?q=private"
UNKNOWN = "/doc?q=unknown"


def digest(body):
    return hashlib.sha256(body).hexdigest()


def representation(target, version=1, language="en", size=16384):
    prefix = f"{target} edition {version}".encode()
    if target == BINARY or target.startswith("/bulk/"):
        body = (prefix + bytes(range(256)) * (size // 256 + 1))[:size]
        media = "application/octet-stream"
    elif target in (HTML, ROOT):
        body = b"<html><body>" + prefix + b'<a href="/html">link</a></body></html>'
        media = "text/html; charset=utf-8"
    else:
        body = prefix
        media = "text/plain"
    fields = {"Content-Type": media, "Content-Language": language}
    if media == "application/octet-stream":
        fields["Content-Disposition"] = 'attachment; filename="fixture.bin"'
    if target == PRIVATE:
        fields["Set-Cookie"] = "origin-only=fixture"
    return body, fields


def write_fixture(directory, mode, size=16384, scale=0):
    pages = directory / "pages"
    pages.mkdir(parents=True)
    routes = {route: route for route in (ROOT, HTML, BINARY, "/doc")}
    resources = {}
    if mode in ("paths", "queries"):
        resources.update({route: route for route in (ROOT, HTML, BINARY)})
        resources.update({f"/bulk/{index}": f"/bulk/{index}" for index in range(scale)})
    if mode == "queries":
        resources.update({target: target for target in (LEFT, RIGHT, OPTIONAL, PRIVATE)})
    entries = {}
    targets = routes.keys() | resources.keys() | {CAPTURED, REDIRECT, "/status_404"}
    for target in sorted(targets):
        body, fields = representation(target, size=size)
        if target == REDIRECT:
            fields["Location"] = CAPTURED
        fields.pop("Set-Cookie", None)
        filename = "index.html" if target == ROOT else digest(target.encode())
        (pages / filename).write_bytes(body)
        entries[target] = {"hash": filename, "headers": [{key: value} for key, value in fields.items()]}
        if target == REDIRECT:
            entries[target]["status"] = 302
    entries["/index.html"] = entries[ROOT]
    (pages / "meta.json").write_text(json.dumps(entries, indent=2), encoding="utf-8")
    if mode == "queries":
        # Exercise the clone-backed query group, including an unmanaged capture.
        routes.pop("/doc")
    profile = {"type": "snapshot-v1", "application": "publication", "fallback": "clone",
               "session_start": "session-route", "routes": routes,
               "not_found": "/status_404", "session_routes": {
                   SAVED: {"handler": "saved-edition", "methods": ["GET", "POST"]},
               }}
    if resources:
        profile["refresh"] = {"origin": "http://origin:8000", "version_header": "X-Revision",
                              "interval_seconds": 1.5, "resources": resources,
                              "optional_routes": [OPTIONAL] if mode == "queries" else []}
    (directory / "profile.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
    (directory / "workload.json").write_text(json.dumps({"mode": mode, "size": size, "scale": scale,
        "resources": list(resources), "initial_bytes": sum(file.stat().st_size for file in pages.iterdir())}),
        encoding="utf-8")
