"""Isolate cache preparation and conditional decisions from disk and HTTP."""

import json
import timeit
import tracemalloc

from multidict import CIMultiDict

from snare.cache_policy import capture_cache, conditional_response, effective_cache


def main():
    source = CIMultiDict({"Cache-Control": "public, max-age=60", "ETag": '"source-tag"'})
    headers = CIMultiDict({"Content-Type": "application/octet-stream", "Content-Language": "en"})
    requests = {"ordinary": CIMultiDict(), "conditional": CIMultiDict({"If-None-Match": '"source-tag"'})}
    repeat, number = 7, 2000
    records = {}
    for size in (1024, 65536, 1048576):
        body = b"x" * size
        record = capture_cache(source, None, body, headers, transformed=False)
        effective = headers.copy()
        effective.update(effective_cache(record, body, headers))
        prepared = body, effective, 200
        operations = {
            "capture": lambda: capture_cache(source, None, body, headers, transformed=False),
            "prepare": lambda: effective_cache(record, body, headers),
            "ordinary": lambda: conditional_response("GET", requests["ordinary"], prepared),
            "conditional": lambda: conditional_response("GET", requests["conditional"], prepared),
        }
        cases = {}
        for key, operation in operations.items():
            samples = timeit.repeat(operation, repeat=repeat, number=number)
            tracemalloc.start()
            operation()
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            cases[key] = {"microseconds_per_call": [time * 1e6 / number for time in samples],
                          "peak_traced_allocation_bytes": peak}
        records[size] = cases
    print(json.dumps({"repeats": repeat, "operations_per_sample": number, "cases": records}))


if __name__ == "__main__":
    main()
