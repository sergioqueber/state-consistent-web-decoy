"""Measure lookup costs and unchanged index size for novel visitor requests."""

import json
import timeit
import tracemalloc

from snare.resource_keys import capture_url, resource_keys


def main():
    repeat, number = 7, 10000
    results = {}
    for size in (32, 1024, 4096):
        stored = {f"/asset?a={value}&b=%61": value for value in range(size)}
        stored["/asset"] = -1
        initial = len(stored)

        def find(target):
            return next((stored[key] for key in resource_keys(target) if key in stored), None)

        cases = {
            "capture_reference": lambda: capture_url("http://fixture.test/asset?a=1&b=%61"),
            "exact": lambda: find("/asset?a=1&b=%61"),
            "uncaptured": lambda: find("/asset?a=unknown&b=%61"),
        }
        results[size] = {case: [elapsed * 1e6 / number for elapsed in timeit.repeat(
            operation, repeat=repeat, number=number
        )] for case, operation in cases.items()}
        tracemalloc.start()
        for value in range(50000):
            if find(f"/asset?a=novel-{value}&b=%61") != -1:
                raise ValueError("Unexpected fallback")
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        results[size].update(initial_entries=initial, final_entries=len(stored), novel_queries=50000,
                             peak_probe_allocation_bytes=peak)
    print(json.dumps({"repeat": repeat, "operations_per_sample": number, "cases": results}))


if __name__ == "__main__":
    main()
