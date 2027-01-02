"""Reproduce the query wire comparison inside a network-isolated container."""

import asyncio
import hashlib
import http.client
import json
import os
from contextlib import asynccontextmanager
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from aiohttp import web

from snare.cloner import Cloner
from snare.server import HttpRequestHandler


VARIANTS = (
    "/find", "/find?", "/find?q", "/find?q=", "/find?=x", "/find?q=red", "/find?q=blue",
    "/find?a=1&b=2", "/find?b=2&a=1", "/find?a=1&a=2", "/find?a=2&a=1",
    "/find?q=hello+world", "/find?q=hello%20world", "/find?q=%2B", "/find?q=+",
    "/find?q=%61", "/find?q=a", "/find?q=%2f", "/find?q=/", "/find?q=%252f",
    "/find?q=%C3%A9", "/find?q=%3F%26", "/find?q=%", "/find?q=x&&b=",
    "/find?status=404", "/find?status=202", "/find?redirect", "/find?empty-redirect",
)


def validator(target):
    return '"' + hashlib.sha256(target.encode()).hexdigest()[:16] + '"'


def request(port, target, method, fields):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request(method, target, headers=fields)
        response = connection.getresponse()
        body = response.read()
        return {"status": response.status, "body_bytes": len(body), "body_sha256": hashlib.sha256(body).hexdigest(),
                "headers": {name: response.getheader(name) for name in
                            ("ETag", "Cache-Control", "Content-Type", "Content-Length", "Location")}}
    finally:
        connection.close()


async def start(handler):
    app = web.Application()
    app.router.add_route("*", "/{target:.*}", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    return runner


@asynccontextmanager
async def sensor(root, entries, profile=None):
    args = SimpleNamespace(full_page_path=root, path=str(root), index_page="/index.html", host_ip="127.0.0.1",
                           port=0, no_dorks=True, tanner="tanner", slurp_enabled=False, server_header=None)
    if profile:
        os.environ["SNARE_PROFILE"] = str(profile)
    try:
        server = HttpRequestHandler(entries, args, b"query-test")
    finally:
        os.environ.pop("SNARE_PROFILE", None)

    async def submit(event, strict=False):
        message = {"detection": {"type": 1, "name": "snapshot"}, "sess_uuid": "fixture"}
        if strict:
            message["event_id"] = event["event_id"]
        return {"response": {"message": message}}

    server.tanner_handler.submit_data = submit
    await server.start()
    try:
        yield server.runner.addresses[0][1]
    finally:
        await server.stop()


async def main():
    observed_origin = []
    phase = "capture"

    async def origin(request):
        target = request.raw_path
        observed_origin.append({"phase": phase, "target": target, "method": request.method,
                                "url_target": request.rel_url.raw_path_qs})
        if target == "/":
            links = (*VARIANTS, f"http://{request.host}/find?q=%62#fragment", "/discover",
                     "/theme/site.css?mode=%61")
            return web.Response(text="".join(f'<a href="{escape(link)}">link</a>' for link in links),
                                content_type="text/html")
        if target == "/discover":
            return web.Response(text='<a href="?q=%63#fragment">query-only</a>', content_type="text/html")
        if target == "/find?redirect":
            return web.Response(status=302, headers={"Location": "?q=%2f"})
        if target == "/find?empty-redirect":
            return web.Response(status=302, headers={"Location": "?#section"})
        if target == "/theme/site.css?mode=%61":
            return web.Response(text='p { background: url("?x=%61"); }', content_type="text/css")
        if request.path not in ("/find", "/discover", "/theme/site.css"):
            return web.Response(text="missing", status=404)
        status = {"/find?status=404": 404, "/find?status=202": 202}.get(target, 200)
        tag = validator(target)
        fields = {"ETag": tag, "Cache-Control": "public"}
        if status == 200 and request.headers.get("If-None-Match") == tag:
            return web.Response(status=304, headers=fields)
        return web.Response(text=target, status=status, headers=fields)

    runner = await start(origin)
    try:
        port = runner.addresses[0][1]
        with TemporaryDirectory() as directory:
            cloner = Cloner(f"http://127.0.0.1:{port}/", 2, None, directory)
            await cloner.run()
            root = Path(cloner.target_path)
            manifest = (root / "meta.json").read_bytes()
            captured = json.loads(manifest)
            profile = root / "profile.json"
            profile.write_text(json.dumps({"type": "snapshot-v1", "application": "static", "fallback": "clone",
                                           "session_start": "session-route", "routes": {},
                                           "not_found": "/status_404"}))
            phase = "comparison"
            plan = [(target, "GET", {}) for target in (*VARIANTS, "/find?q=%62", "/discover?q=%63",
                                                      "/theme/site.css?x=%61", "/find?q=green")]
            plan += [("/find?q=red", "GET", {"If-None-Match": validator("/find?q=red")}),
                     ("/find?q=blue", "GET", {"If-None-Match": validator("/find?q=red")}),
                     ("/find?q=blue", "HEAD", {"If-None-Match": validator("/find?q=blue")}),
                     ("/find?q=green", "GET", {"If-None-Match": validator("/find")})]
            async with sensor(root, captured) as legacy, sensor(root, captured, profile) as profiled:
                responses = {}
                for label, endpoint in (("genuine", port), ("legacy", legacy), ("profile-clone", profiled)):
                    responses[label] = [await asyncio.to_thread(request, endpoint, *slot) for slot in plan]
            print(json.dumps({"plan": plan, "responses": responses, "origin_requests": observed_origin,
                              "manifest": captured, "manifest_bytes": len(manifest)}))
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
