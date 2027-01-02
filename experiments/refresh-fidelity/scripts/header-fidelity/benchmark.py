"""Repeat local header filtering and response preparation without networking."""

import gc
import json
from statistics import median
from time import perf_counter_ns, process_time_ns
import tracemalloc
from types import SimpleNamespace

from multidict import CIMultiDict

from measure import FIXTURE_HEADERS
from snare.captured_response import replay_response
from snare.cloner import Cloner


def samples(function):
    wall = []
    cpu = []
    for _ in range(7):
        gc.collect()
        start = perf_counter_ns()
        process = process_time_ns()
        for _ in range(2000):
            function()
        cpu.append((process_time_ns() - process) / 2000)
        wall.append((perf_counter_ns() - start) / 2000)
    gc.collect()
    tracemalloc.start()
    try:
        function()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {"wall_ns_samples": wall, "wall_ns_median": median(wall), "cpu_ns_median": median(cpu),
            "python_peak_allocated_bytes": peak}


def main():
    response = SimpleNamespace(status=200, headers=CIMultiDict(FIXTURE_HEADERS))

    def capture():
        headers = Cloner.get_headers(response)
        return headers if isinstance(headers, list) else [{key: value} for key, value in headers.items()]

    entry = {"status": 200, "headers": capture()}
    body = b"<P>sample</P>\r\n"
    print(json.dumps({"capture": samples(capture), "replay": samples(lambda: replay_response(entry, body)),
                      "stored_fields": len(entry["headers"])}, indent=2))


if __name__ == "__main__":
    main()
