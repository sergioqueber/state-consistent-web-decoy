"""Compare transmitted headers using a genuine loopback origin and STANNER."""

import asyncio
from contextlib import asynccontextmanager
import gzip
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from aiohttp import ClientSession, web
from multidict import CIMultiDict

from snare.cloner import Cloner
from snare.server import HttpRequestHandler


FIXTURE_HEADERS = (
    ("Content-Type", "text/html; charset=windows-1252"),
    ("Content-Language", "es"), ("content-language", "en"),
    ("Server", "HeaderFixture/1"), ("Date", "Sat, 01 Jan 2000 00:00:00 GMT"),
    ("Content-Encoding", "gzip"), ("Cache-Control", "public, max-age=60"),
    ("ETag", '"fixture"'), ("Last-Modified", "Sat, 01 Jan 2000 00:00:00 GMT"),
    ("Expires", "Sat, 01 Jan 2050 00:00:00 GMT"), ("Vary", "Accept-Encoding"),
    ("Set-Cookie", "fixture-cookie=synthetic"), ("WWW-Authenticate", 'Basic realm="synthetic"'),
    ("X-Fixture-Internal", "synthetic"), ("Access-Control-Allow-Origin", "https://example.invalid"),
)
PLAN = [("GET", path) for path in ("/asset", "/gzip", "/nominated", "/error", "/empty", "/go")]
PLAN += [("HEAD", "/gzip"), ("HEAD", "/asset")]


@asynccontextmanager
async def origin():
    async def serve(request):
        if request.path == "/":
            links = "".join(f'<a href="{path}">link</a>' for _, path in PLAN)
            return web.Response(text=links, content_type="text/html")
        if request.path == "/gzip":
            prefix = f"http://{request.host}".encode()
            body = b"<P>caf\xe9</P>\r\n<a HREF='" + prefix + b"/asset'>asset</a><hr>\r\n"
            return web.Response(body=gzip.compress(body, mtime=0), headers=CIMultiDict(FIXTURE_HEADERS))
        if request.path == "/nominated":
            return web.Response(body=b"nomination", headers=CIMultiDict([
                ("Connection", "Content-Language, X-Fixture-Internal"), ("Content-Language", "fr"),
                ("X-Fixture-Internal", "synthetic"),
            ]))
        if request.path == "/asset":
            return web.Response(body=b"\x00\xffasset\r\n", headers={
                "Content-Type": "application/octet-stream", "Content-Disposition": 'attachment; filename="asset.bin"',
                "X-Content-Type-Options": "nosniff", "X-Frame-Options": "SAMEORIGIN",
            })
        if request.path == "/empty":
            return web.Response(status=204, headers={"Content-Language": "es"})
        if request.path == "/go":
            return web.Response(status=308, headers={"Location": "/asset"})
        return web.Response(status=404, body=b"<!DOCTYPE html>\r\n<hr>", content_type="text/html")

    app = web.Application()
    app.router.add_route("*", "/{target:.*}", serve)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        yield f"http://127.0.0.1:{runner.addresses[0][1]}"
    finally:
        await runner.cleanup()


async def observe(client, endpoint, method, path):
    async with client.request(method, endpoint + path, allow_redirects=False) as response:
        body = await response.read()
        headers = [(key.decode("ascii"), val.decode("latin-1")) for key, val in response.raw_headers]
        return {"method": method, "path": path, "status": response.status, "headers": headers,
                "body_length": len(body), "body_sha256": hashlib.sha256(body).hexdigest()}


async def measure():
    with TemporaryDirectory() as directory:
        async with origin() as source, ClientSession(auto_decompress=False) as client:
            genuine = [await observe(client, source, method, path) for method, path in PLAN]
            cloner = Cloner(source, 1, None, directory)
            await cloner.run()
            root = Path(cloner.target_path)
            manifest = (root / "meta.json").read_bytes()
            entries = json.loads(manifest)
            args = SimpleNamespace(full_page_path=root, path=directory, index_page="/index.html", host_ip="127.0.0.1",
                                   port=0, no_dorks=True, tanner="tanner", slurp_enabled=False, server_header=None)
            os.environ.pop("SNARE_PROFILE", None)
            server = HttpRequestHandler(entries, args, b"headers-test")

            async def submit(event):
                return {"response": {"message": {"detection": {"type": 1}, "sess_uuid": "fixture-local-session"}}}

            server.tanner_handler.submit_data = submit
            await server.start()
            try:
                replay = f"http://127.0.0.1:{server.runner.addresses[0][1]}"
                observed = [await observe(client, replay, method, path) for method, path in PLAN]
            finally:
                await server.stop()
            output = {"planned": PLAN, "observed": len(observed), "genuine": genuine, "replay": observed,
                      "manifest": entries, "manifest_bytes": len(manifest)}
    print(json.dumps(output))


if __name__ == "__main__":
    asyncio.run(measure())
