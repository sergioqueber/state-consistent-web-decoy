"""Wire-observed genuine aiohttp fixture with separate lifecycle control."""

import asyncio
import json
from pathlib import Path
import time

from aiohttp import web

from fixture import digest, representation, ROOT


async def main():
    config = json.loads(Path("/fixture/workload.json").read_text())
    state = {"revision": 1, "versions": {}, "languages": {}, "absent": [], "failure": None,
             "fail_target": None, "hold_ms": 0}
    log = Path("/evidence/origin.jsonl")
    delayed_revisions = set()

    def append(row):
        with log.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")

    async def resource(request):
        target = request.raw_path
        condition = request.headers.get("If-None-Match")
        arriving = time.time_ns()
        current = dict(state)
        body, headers = representation(target, current["versions"].get(target, 1),
                                       current["languages"].get(target, "en"), config["size"])
        etag = '"' + digest(body) + '"'
        revision = current["revision"]
        headers.update({"ETag": etag, "Cache-Control": "public, max-age=60", "X-Revision": str(revision)})
        status = 304 if condition == etag else 200
        failure = current["failure"] if target == current["fail_target"] else None
        if failure == "timeout":
            # Delay one response beyond aiohttp's rounded deadline. Any later
            # attempts in this phase get 503 so they cannot mask the next phase.
            if revision in delayed_revisions:
                failure = "503"
            else:
                delayed_revisions.add(revision)
        if target in current["absent"]:
            status = 404
        if failure == "503":
            status = 503
        elif failure == "mixed":
            headers["X-Revision"] = str(revision + 1)
        elif failure == "incomplete":
            status = 200
        append(dict(kind="request", target=target, method=request.method, received_ns=arriving,
                    status=None if failure == "timeout" else status,
                    response_bytes=len(body) if status == 200 and failure not in ("incomplete", "timeout") else
                    (1 if failure == "incomplete" else 0), condition=condition,
                    etag=etag, revision=headers["X-Revision"], failure=failure))
        if failure == "timeout":
            await asyncio.sleep(13)
            request.transport.close()
            return web.Response(status=503)
        elif target == ROOT and current["hold_ms"]:
            await asyncio.sleep(current["hold_ms"] / 1000)
        if failure == "incomplete":
            response = web.StreamResponse(status=200, headers=dict(headers, **{"Content-Length": "50"}))
            await response.prepare(request)
            await response.write(b"x")
            request.transport.close()
            return response
        return web.Response(status=status, headers=headers, body=body if status == 200 else b"")

    app = web.Application()
    app.router.add_route("*", "/{target:.*}", resource)
    runner = web.AppRunner(app)
    await runner.setup()
    listener = web.TCPSite(runner, "0.0.0.0", 8000)
    await listener.start()

    async def control(request):
        nonlocal listener
        if request.method == "POST":
            change = await request.json()
            listening = change.pop("listening", None)
            state.update(change)
            if listening is False and listener is not None:
                await listener.stop()
                listener = None
            elif listening is True and listener is None:
                listener = web.TCPSite(runner, "0.0.0.0", 8000)
                await listener.start()
            append(dict(kind="control", time_ns=time.time_ns(), listening=listener is not None, **state))
        return web.json_response(dict(listening=listener is not None, **state))

    admin = web.Application()
    admin.router.add_route("*", "/control", control)
    manager = web.AppRunner(admin)
    await manager.setup()
    await web.TCPSite(manager, "0.0.0.0", 8001).start()
    try:
        await asyncio.Event().wait()
    finally:
        await manager.cleanup()
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
