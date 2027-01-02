"""Verify persisted visitor validators when the entire origin is offline."""

import asyncio
from contextlib import asynccontextmanager
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import ClientConnectorError, ClientSession, CookieJar, web

from snare.server import HttpRequestHandler


PLAN = ("cold-public", "save", "offline-public", "offline-head", "offline-session", "expired-passive", "recovered-head")


async def main():
    origin_requests = []
    events = []
    rows = []

    async def origin(request):
        validator = '"origin-revision-two"'
        condition = request.headers.get("If-None-Match")
        status = 304 if condition == validator else 200
        origin_requests.append({"target": request.path, "validator": condition, "status": status})
        return web.Response(status=status, headers={"ETag": validator, "X-Revision": "2",
                                                     "Cache-Control": "public", "Content-Type": "text/plain"},
                            body=b"" if status == 304 else b"published")

    @asynccontextmanager
    async def listening(port):
        app = web.Application()
        app.router.add_get("/asset", origin)
        runner = web.AppRunner(app)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", port).start()
            yield runner.addresses[0][1]
        finally:
            await runner.cleanup()

    async def until(predicate):
        async def wait():
            while not predicate():
                await asyncio.sleep(.01)
        await asyncio.wait_for(wait(), 3)

    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "home").write_bytes(b"initial")
        (root / "missing").write_bytes(b"missing")
        entries = {"asset": {"hash": "home", "headers": [{"Content-Type": "text/plain"}]},
                   "missing": {"hash": "missing"}}
        profile = root / "profile.json"
        args = SimpleNamespace(full_page_path=root, path=directory, index_page="/index.html",
                               host_ip="127.0.0.1", port=0, no_dorks=True, tanner="tanner",
                               slurp_enabled=False, server_header=None)

        @asynccontextmanager
        async def sensor():
            with patch.dict(os.environ, {"SNARE_PROFILE": str(profile)}):
                server = HttpRequestHandler(entries, args, b"task2-offline")

            async def submit(event, strict=False):
                events.append({key: event.get(key) for key in ("path", "status", "anonymous",
                                                             "snapshot_generation", "publication_edition",
                                                             "origin_revision", "refresh_resource")})
                return {"response": {"message": {"event_id": event["event_id"], "detection": {"name": "snapshot"}}}}

            server.tanner_handler.submit_data = submit
            await server.start()
            try:
                yield server, f"http://127.0.0.1:{server.runner.addresses[0][1]}"
            finally:
                await server.stop()

        async with ClientSession(cookie_jar=CookieJar(unsafe=True)) as client:
            async def probe(label, endpoint, path="/asset", method="GET", tag=None):
                headers = {"If-None-Match": tag} if tag else {}
                async with client.request(method, endpoint + path, headers=headers) as response:
                    body = await response.read()
                    row = {"step": label, "status": response.status, "body_bytes": len(body),
                           "sha256": hashlib.sha256(body).hexdigest(), "etag": response.headers.get("ETag"),
                           "cache_control": response.headers.get("Cache-Control"),
                           "content_length": response.headers.get("Content-Length"),
                           "cookie": bool(response.cookies)}
                    rows.append(row)
                    return row, body

            async with listening(0) as port:
                url = f"http://127.0.0.1:{port}"
                config = {
                    "type": "snapshot-v1", "session_start": "session-route", "routes": {"/asset": "asset"},
                    "not_found": "missing",
                    "session_routes": {"/saved": {"handler": "saved-edition", "methods": ["GET", "POST"]}},
                    "refresh": {"origin": url, "resources": {"/asset": "/asset"},
                                "version_header": "X-Revision", "interval_seconds": 3600},
                }
                profile.write_text(json.dumps(config), encoding="utf-8")
                async with sensor() as (server, endpoint):
                    await until(lambda: server.profile.refresh.initialized)
                    initial, body = await probe("cold-public", endpoint)
                    assert initial["status"] == 200 and body == b"published"
                    tag = initial["etag"]
                    assert tag and tag.startswith('"stanner-') and tag != '"origin-revision-two"'
                    remember, body = await probe("save", endpoint, "/saved", "POST")
                    assert remember["cookie"] and json.loads(body) == {"saved_edition": 2}
                    await until(lambda: not server.events.db.execute("SELECT COUNT(*) FROM pending").fetchone()[0])

            try:
                async with client.get(url + "/asset", timeout=1):
                    raise AssertionError("The origin listener was still reachable")
            except ClientConnectorError:
                pass

            async with sensor() as (server, endpoint):
                worker = server.profile.refresh
                assert worker.initialized and worker.origin_revision == "2" and worker.edition == 2
                restored, body = await probe("offline-public", endpoint)
                assert restored["status"] == 200 and restored["etag"] == tag and body == b"published"
                head, body = await probe("offline-head", endpoint, method="HEAD", tag=tag)
                assert head["status"] == 304 and head["content_length"] is None and not body and not head["cookie"]
                _, body = await probe("offline-session", endpoint, "/saved")
                assert json.loads(body) == {"saved_edition": 2}
                await until(lambda: not server.events.db.execute("SELECT COUNT(*) FROM pending").fetchone()[0])

                with server.events.db:
                    server.events.db.execute("UPDATE visitors SET expires=0")
                expired, body = await probe("expired-passive", endpoint, method="HEAD", tag=tag)
                assert expired["status"] == 304 and not expired["cookie"] and not body
                await until(lambda: len(events) == len(rows))
                assert events[-1]["anonymous"] is True

                async with listening(port):
                    async with ClientSession() as poller:
                        await worker.poll(poller)
                    assert origin_requests[-1]["validator"] == '"origin-revision-two"'
                    assert origin_requests[-1]["status"] == 304
                    recovered, body = await probe("recovered-head", endpoint, method="HEAD", tag=tag)
                    assert recovered["status"] == 304 and recovered["etag"] == tag and not body
                    await until(lambda: not server.events.db.execute("SELECT COUNT(*) FROM pending").fetchone()[0])

    assert tuple(row["step"] for row in rows) == PLAN
    assert [event["status"] for event in events] == [row["status"] for row in rows]
    print(json.dumps({"complete": True, "plan": PLAN, "observed": len(rows), "origin_unreachable": True,
                      "response_rows": rows, "origin_requests": origin_requests, "events": events}))


if __name__ == "__main__":
    asyncio.run(main())
