"""Measure fresh private 200 refreshes with stable bytes and advancing Date."""

import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import hashlib
import json
import statistics
import tempfile
import time
from types import SimpleNamespace

from aiohttp import ClientSession, DummyCookieJar, web
from aiohttp.test_utils import TestServer

from snare.profile import SnapshotProfile
from snare.refresh import OriginRefresh


class MeasuredRefresh(OriginRefresh):
    def __init__(self, config, profile):
        super().__init__(config, profile)
        self.preparations = self.writes = 0

    async def prepare(self, *args):
        self.preparations += 1
        return await super().prepare(*args)

    def persist(self, *args):
        self.writes += 1
        return super().persist(*args)


async def sample(transformed, polls):
    requests = 0
    body = b"<p>Private documentation with the same content.</p>\n" * 512
    if transformed:
        body += b'<a href="/origin/doc">Read this document</a>'

    async def origin(request):
        nonlocal requests
        requests += 1
        assert request.raw_path == "/origin/doc"
        assert "If-None-Match" not in request.headers and "If-Modified-Since" not in request.headers
        date = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=requests)
        return web.Response(body=body, content_type="text/html", headers={
            "Set-Cookie": "fixture=1", "ETag": '"unchanged"', "Date": format_datetime(date, usegmt=True),
            "X-Revision": "1",
        })

    app = web.Application()
    app.router.add_get("/origin/doc", origin)
    with tempfile.TemporaryDirectory() as root:
        async with TestServer(app) as server, ClientSession(cookie_jar=DummyCookieJar()) as client:
            profile = SimpleNamespace(asset_bytes=0, max_asset_bytes=1048576, public_path=SnapshotProfile.public_path,
                                      refresh_base=lambda _: ({}, {}))
            refresh = MeasuredRefresh({"origin": str(server.make_url("/").origin()), "version_header": "X-Revision",
                                       "resources": {"/doc": "/origin/doc"}}, profile)
            refresh.restore(root)
            await refresh.poll(client)
            initial = refresh.entries["/doc"].prepared
            assert (initial[0] != body) == transformed
            initial_generation = refresh.generation
            previous_ops = refresh.preparations, refresh.writes
            elapsed = []
            for _ in range(polls):
                start = time.perf_counter_ns()
                await refresh.poll(client)
                elapsed.append((time.perf_counter_ns() - start) / 1e6)
            assert refresh.generation == initial_generation and refresh.entries["/doc"].prepared == initial
            assert requests == polls + 1 and initial[1]["Cache-Control"] == "private, no-store"
            return {"polls": polls, "origin_200s": requests - 1, "origin_bytes_per_poll": len(body),
                    "preparations": refresh.preparations - previous_ops[0], "writes": refresh.writes - previous_ops[1],
                    "median_poll_ms": statistics.median(elapsed), "prepared_sha256": hashlib.sha256(initial[0]).hexdigest()}


async def main():
    results = {}
    for label, transformed in (("byte_preserving", False), ("localised", True)):
        results[label] = [await sample(transformed, 20) for _ in range(7)]
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
