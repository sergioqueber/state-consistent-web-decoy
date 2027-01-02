"""Time isolated refresh metadata, persistence and restoration operations."""

import json
from contextlib import closing
from pathlib import Path
import sqlite3
import statistics
import tempfile
import timeit

from multidict import CIMultiDict

from snare.refresh_records import checked_representation, origin_record, prepare_effective
from snare.refresh_storage import load_snapshot, save_snapshot


def main():
    body = b"fixture" * 9362
    header = CIMultiDict({"Content-Type": "application/octet-stream", "ETag": '"upstream"', "Cache-Control": "public"})
    origin = origin_record(header)
    entry = prepare_effective(body, checked_representation(origin), origin)
    repeat = 7

    def measure(operation, count):
        samples = [elapsed * 1e6 / count for elapsed in timeit.repeat(operation, repeat=repeat, number=count)]
        return {"calls_per_sample": count, "samples_us": samples, "median_us": statistics.median(samples)}

    unchanged_fields = CIMultiDict({"ETag": '"upstream"', "Date": "Fri, 01 Jan 2021 00:00:00 GMT"})
    changed_fields = CIMultiDict({"Cache-Control": "private, no-store"})

    def update():
        changed = origin_record(changed_fields, previous=origin)
        candidate = prepare_effective(body, checked_representation(changed), changed, entry)
        if candidate.prepared[0] is not entry.prepared[0]:
            raise ValueError("Cache metadata update copied the prepared body")

    with tempfile.TemporaryDirectory() as directory:
        db = Path(directory) / "refresh.sqlite"
        entries = {f"/asset/{i}": entry for i in range(8)}

        def persist():
            save_snapshot(db, "benchmark", entries, 1, None, "revision")

        def restore():
            with closing(sqlite3.connect(db)) as reader, reader:
                load_snapshot(reader, "benchmark", entries, set(), len(body) * len(entries), False, True)

        persist()
        results = {
            "unchanged_304_fields": measure(lambda: origin_record(unchanged_fields, previous=origin), 2000),
            "metadata_only_update": measure(update, 1000),
            "new_effective_validator": measure(
                lambda: prepare_effective(body, checked_representation(origin), origin), 1000,
            ),
            "snapshot_persist": measure(persist, 20),
            "snapshot_restore": measure(restore, 20),
        }
        prepared_bytes = len(body) * len(entries)
        print(json.dumps({"repeat": repeat, "resources": len(entries), "prepared_bytes": prepared_bytes,
                          "sqlite_bytes": db.stat().st_size, "cases": results}))


if __name__ == "__main__":
    main()
