"""Write a real Task 2 snapshot and verify Task 3 reads it with no listener."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import sqlite3

from aiohttp import ClientConnectorError, ClientSession, web

from snare.profile import SnapshotProfile


PORT = 19849
BODY = b"path-only publication"
ORIGIN_TAG = '"origin-path-only"'


async def main(action, directory):
    file = directory / "profile.json"
    config = {"type": "snapshot-v1", "not_found": "missing", "routes": {"/page": "initial"},
              "refresh": {"origin": f"http://127.0.0.1:{PORT}", "version_header": "X-Revision",
                          "resources": {"/page": "/origin"}}}
    assets = {asset: {"hash": asset} for asset in ("initial", "missing")}
    if action == "write":
        directory.mkdir(parents=True, exist_ok=False)
        for asset in assets:
            (directory / asset).write_bytes(asset.encode())
        file.write_text(json.dumps(config))
    profile = SnapshotProfile(file, assets, directory)
    worker = profile.refresh
    async with ClientSession() as client:
        if action == "write":
            async def origin(request):
                assert request.raw_path == "/origin"
                return web.Response(body=BODY, headers={"Content-Type": "text/plain", "X-Revision": "2",
                                                        "Cache-Control": "public", "ETag": ORIGIN_TAG})

            app = web.Application()
            app.router.add_get("/origin", origin)
            runner = web.AppRunner(app)
            await runner.setup()
            try:
                await web.TCPSite(runner, "127.0.0.1", PORT).start()
                worker.restore(directory)
                await worker.poll(client)
            finally:
                await runner.cleanup()
        else:
            try:
                await client.get(config["refresh"]["origin"] + "/origin")
            except ClientConnectorError:
                pass
            else:
                raise RuntimeError("The origin should be entirely offline")
            worker.restore(directory)
    body, headers, status = profile.resolve("/page", "GET")
    assert worker.initialized and worker.entries["/page"].origin.etag == ORIGIN_TAG
    assert (body, status) == (BODY, 200) and worker.view[1] == {
        "publication_edition": 2, "snapshot_generation": 2, "origin_revision": "2",
    }
    with sqlite3.connect(worker.database_path) as db:
        version, persisted = db.execute("SELECT version, identity FROM refresh_snapshot_v2").fetchone()
    assert version == 2 and worker.identity == persisted
    print(json.dumps({"complete": True, "action": action, "offline": action == "restore", "schema": version,
                      "status": status, "digest": hashlib.sha256(body).hexdigest(), "etag": headers["ETag"],
                      "origin_etag": ORIGIN_TAG, "identity": hashlib.sha256(persisted.encode()).hexdigest(),
                      "context": worker.view[1]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("write", "restore"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    asyncio.run(main(args.action, args.directory))
