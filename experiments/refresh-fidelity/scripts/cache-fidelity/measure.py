"""Matched genuine and replayed multi-request cache observations on loopback."""

import asyncio
from contextlib import asynccontextmanager
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from aiohttp import ClientSession, web

from snare.cloner import Cloner
from snare.server import HttpRequestHandler


FIELDS = ("ETag", "Cache-Control", "Last-Modified", "Expires", "Vary", "Content-Length", "Content-Type")
PLAN = ("public-initial", "public-repeat", "public-conditional-get", "public-conditional-head",
        "public-date", "transformed-initial", "transformed-conditional", "private-initial",
        "restart-conditional", "changed-old-validator", "changed-current-validator")


@asynccontextmanager
async def replay(root, metadata):
    args = SimpleNamespace(full_page_path=root, path=str(root), index_page="/index.html", host_ip="127.0.0.1",
                           port=0, no_dorks=True, tanner="tanner", slurp_enabled=False, server_header=None)
    server = HttpRequestHandler(metadata, args, b"cache-test")

    async def submit(event):
        return {"response": {"message": {"detection": {"type": 1}, "sess_uuid": "fixture-visitor"}}}

    server.tanner_handler.submit_data = submit
    await server.start()
    try:
        yield f"http://127.0.0.1:{server.runner.addresses[0][1]}"
    finally:
        await server.stop()


async def observe(client, endpoint, label, path, method="GET", headers=None):
    async with client.request(method, endpoint + path, headers=headers, allow_redirects=False) as response:
        body = await response.read()
        return {"step": label, "path": path, "method": method, "request_headers": headers or {},
                "status": response.status, "body_bytes": len(body), "body_sha256": hashlib.sha256(body).hexdigest(),
                "headers": {field: response.headers.get(field) for field in FIELDS}}


async def initial(client, endpoint):
    async def visit(label, path="/asset", method="GET", headers=None):
        return await observe(client, endpoint, label, path, method, headers)

    rows = [await visit("public-initial"), await visit("public-repeat")]
    etag = rows[0]["headers"]["ETag"] or '"source-1"'
    conditional = {"If-None-Match": etag}
    rows += [await visit("public-conditional-get", headers=conditional),
             await visit("public-conditional-head", method="HEAD", headers=conditional),
             await visit("public-date", headers={"If-Modified-Since": "Fri, 01 Jan 2021 00:00:00 GMT"})]
    transformed = await visit("transformed-initial", "/transformed")
    rows += [transformed, await visit("transformed-conditional", "/transformed",
                                    headers={"If-None-Match": transformed["headers"]["ETag"] or '"html-1"'}),
             await visit("private-initial", "/private")]
    return rows, etag


async def main():
    edition = 1

    async def serve(request):
        if request.path == "/":
            return web.Response(text='<a href="/asset">a</a><a href="/transformed">t</a><a href="/private">p</a>',
                                content_type="text/html")
        if request.path == "/private":
            return web.Response(text="private fixture", headers={"Cache-Control": "private, no-store"})
        if request.path not in ("/asset", "/transformed"):
            return web.Response(status=404, text="missing")
        tag = f'"{"html" if request.path == "/transformed" else "source"}-{edition}"'
        date = f'{"Fri, 01" if edition == 1 else "Sat, 02"} Jan 2021 00:00:00 GMT'
        headers = {"ETag": tag, "Cache-Control": "public, max-age=60", "Last-Modified": date}
        if request.headers.get("If-None-Match") == tag or (
            "If-None-Match" not in request.headers and request.headers.get("If-Modified-Since") == date
        ):
            return web.Response(status=304, headers=headers)
        if request.path == "/transformed":
            return web.Response(text=f'<P><a HREF="http://{request.host}/asset">a</a><hr></P>',
                                content_type="text/html", headers=headers)
        return web.Response(body=f"edition {edition}\n".encode(), headers=headers)

    async def capture(source, directory):
        cloner = Cloner(source, 1, None, directory)
        await cloner.run()
        root = Path(cloner.target_path)
        manifest = (root / "meta.json").read_bytes()
        return root, json.loads(manifest), len(manifest)

    app = web.Application()
    app.router.add_get("/{target:.*}", serve)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        source = f"http://127.0.0.1:{runner.addresses[0][1]}"
        os.environ.pop("SNARE_PROFILE", None)
        with TemporaryDirectory() as first_dir, TemporaryDirectory() as second_dir:
            async with ClientSession() as client:
                root, manifest, size = await capture(source, first_dir)
                genuine, genuine_tag = await initial(client, source)
                async with replay(root, manifest) as endpoint:
                    observed, replay_tag = await initial(client, endpoint)
                for rows, base, tag in ((genuine, source, genuine_tag),):
                    rows.append(await observe(client, base, "restart-conditional", "/asset",
                                              headers={"If-None-Match": tag}))
                async with replay(root, manifest) as endpoint:
                    observed.append(await observe(client, endpoint, "restart-conditional", "/asset",
                                                  headers={"If-None-Match": replay_tag}))
                edition = 2
                updated_root, updated, updated_size = await capture(source, second_dir)

                async def changed(rows, endpoint, old):
                    response = await observe(client, endpoint, "changed-old-validator", "/asset",
                                             headers={"If-None-Match": old})
                    rows.append(response)
                    rows.append(await observe(client, endpoint, "changed-current-validator", "/asset",
                                              headers={"If-None-Match": response["headers"]["ETag"] or '"source-2"'}))

                await changed(genuine, source, genuine_tag)
                async with replay(updated_root, updated) as endpoint:
                    await changed(observed, endpoint, replay_tag)
                assert [row["step"] for row in genuine] == [row["step"] for row in observed] == list(PLAN)
                result = {"plan": PLAN, "observed": len(observed), "genuine": genuine, "replay": observed,
                          "manifests": [manifest, updated], "manifest_bytes": [size, updated_size]}
    finally:
        await runner.cleanup()
    print(json.dumps(result))


if __name__ == "__main__":
    asyncio.run(main())
