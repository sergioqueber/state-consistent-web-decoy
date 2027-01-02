"""Timestamp refresh boundaries without changing the saved production source."""

import functools
import json
import runpy
import sys
import time

from snare.refresh import OriginRefresh


def emit(operation, phase, **fields):
    print("TASK4_TRACE " + json.dumps(dict(operation=operation, phase=phase, utc_ns=time.time_ns(), **fields)),
          flush=True)


def measure(operation):
    original = getattr(OriginRefresh, operation)

    @functools.wraps(original)
    def run(self, *args, **kwargs):
        emit(operation, "start", generation=self.generation)
        try:
            result = original(self, *args, **kwargs)
        except Exception as error:
            emit(operation, "failed", error=type(error).__name__)
            raise
        emit(operation, "finish", generation=self.generation)
        return result

    @functools.wraps(original)
    async def poll(self, *args, **kwargs):
        emit(operation, "start", generation=self.generation)
        try:
            await original(self, *args, **kwargs)
        except Exception as error:
            emit(operation, "failed", generation=self.generation, error=type(error).__name__)
            raise
        emit(operation, "finish", generation=self.generation)

    setattr(OriginRefresh, operation, poll if operation == "poll" else run)


for name in ("persist", "activate", "poll", "restore"):
    measure(name)
sys.argv[0] = "/app/start-snare"
runpy.run_path(sys.argv[0], run_name="__main__")
