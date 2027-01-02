"""Measure local HTML processing without network, server or Docker startup time."""

import asyncio
import gc
import json
import statistics
import tempfile
import time
import tracemalloc

from snare.cloner import Cloner
from snare.html_handler import HtmlHandler


async def measure(operation, repetitions):
    for _ in range(2):
        await operation()
    wall = []
    cpu = []
    for _ in range(7):
        gc.collect()
        start = time.perf_counter_ns()
        process = time.process_time_ns()
        for _ in range(repetitions):
            output = await operation()
        cpu.append((time.process_time_ns() - process) / repetitions)
        wall.append((time.perf_counter_ns() - start) / repetitions)
    gc.collect()
    tracemalloc.start()
    try:
        await operation()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {"wall_ns_median": round(statistics.median(wall)), "cpu_ns_median": round(statistics.median(cpu)),
            "wall_ns_samples": [round(value) for value in wall],
            "python_peak_allocated_bytes": peak, "output_bytes": len(output),
            "repetitions_per_sample": repetitions}


async def run():
    result = []
    with tempfile.TemporaryDirectory() as directory:
        cloner = Cloner("http://reference.test", 1, None, directory)
        handler = HtmlHandler(True, "unused")
        for repeat, repetitions in ((25, 30), (400, 8), (6400, 2)):
            body = b"<!DOCTYPE html>\r\n" + b"<p data-b='b' ID=a> field-guide </p><hr>\r\n" * repeat

            async def capture():
                prepared = await cloner.replace_links(body, 0)
                return prepared if isinstance(prepared, bytes) else str(prepared).encode()

            async def replay():
                return await handler.handle_content(body)

            result.append({"input_bytes": len(body), "capture": await measure(capture, repetitions),
                           "replay_dorks_disabled": await measure(replay, repetitions)})
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(run())
