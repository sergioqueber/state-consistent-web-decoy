"""Measure isolated preparation costs without HTTP, files or background work."""

import asyncio
import json
import statistics
import time
from types import SimpleNamespace

from multidict import CIMultiDict
from yarl import URL

from snare.captured_response import capture_headers
from snare.profile import SnapshotProfile
from snare.refresh import OriginRefresh, RefreshEntry


async def main():
    asset = (b"base", CIMultiDict({"Content-Type": "text/html"}), 200)
    profile = SimpleNamespace(asset_bytes=4, max_asset_bytes=1048576,
                              public_path=SnapshotProfile.public_path, refresh_base=lambda _: ({"/": asset}, {}))
    origin = "http://fixture.test"
    worker = OriginRefresh({"origin": origin, "resources": {"/": "/"}}, profile)
    source = URL(origin + "/")
    fields = CIMultiDict({"Content-Type": "text/html; charset=utf-8", "Content-Language": "en",
                          "Content-Encoding": "gzip", "Set-Cookie": "synthetic=1"})
    sample_count, calls = 7, 2000
    results = {}
    for label, body in (("html-unchanged", b'<p><a href="/page">page</a></p>'),
                        ("html-localized", b'<p><a href="http://fixture.test/page">page</a></p>'),
                        ("binary", b"\x00\xff" * 50)):
        if label == "binary":
            fields["Content-Type"] = "application/octet-stream"
        samples = []
        for _ in range(sample_count):
            start = time.perf_counter()
            for _ in range(calls):
                prepared = capture_headers(200, fields.items())
                await worker.prepare("/", source, body, prepared)
            samples.append((time.perf_counter() - start) * 1e6 / calls)
        results[label] = {"microseconds": samples, "median_microseconds": statistics.median(samples)}
    prepared = RefreshEntry(asset, None, None)
    samples = []
    for _ in range(sample_count):
        start = time.perf_counter()
        for _ in range(calls):
            worker.activate({"/": prepared}, 1)
        samples.append((time.perf_counter() - start) * 1e6 / calls)
    results["one-route-activation"] = {"microseconds": samples, "median_microseconds": statistics.median(samples)}
    print(json.dumps({"samples": sample_count, "calls_per_sample": calls, "cases": results}))


if __name__ == "__main__":
    asyncio.run(main())
