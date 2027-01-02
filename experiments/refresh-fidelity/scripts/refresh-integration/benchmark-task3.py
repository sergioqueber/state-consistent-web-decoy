"""Repeated isolated CPU and SQLite measurements for configured query groups."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import statistics
import tempfile
import timeit
import tracemalloc
from types import SimpleNamespace

from multidict import CIMultiDict

from snare.cache_policy import conditional_response
from snare.profile import SnapshotProfile
from snare.refresh import OriginRefresh
from snare.refresh_records import checked_representation, origin_record, prepare_effective
from snare.refresh_storage import load_snapshot, save_snapshot
from snare.resource_keys import QueryRoute


def measure(operation, count):
    samples = [elapsed * 1e6 / count for elapsed in timeit.repeat(operation, repeat=7, number=count)]
    return {"calls_per_sample": count, "samples_us": samples, "median_us": statistics.median(samples)}


def configuration(count):
    body = b"fixture" * 9362
    origin = origin_record(CIMultiDict({"Content-Type": "application/octet-stream", "ETag": '"upstream"'}))
    entry = prepare_effective(body, checked_representation(origin), origin)
    conditions = CIMultiDict({"If-None-Match": entry.prepared[1]["ETag"]})
    targets = {f"/doc?q={number}": f"/source?q={number}" for number in range(count)}
    entries = dict.fromkeys(targets, entry)
    prepared = dict.fromkeys(entries, entry.prepared)
    budget = len(body) * count
    profile = SimpleNamespace(asset_bytes=0, max_asset_bytes=budget, public_path=SnapshotProfile.public_path,
                              refresh_base=lambda _: ({"/doc": QueryRoute(entry.prepared, {})}, {}))
    refresh = OriginRefresh({"origin": "http://fixture.test", "resources": targets}, profile)
    refresh.activate(entries, 2, None, None)
    profile.refresh, profile.actions, profile.emulated = refresh, {}, {}
    chosen = next(reversed(targets))
    fields = CIMultiDict({"ETag": '"upstream"', "Cache-Control": "private, no-store"})

    def lookup():
        return SnapshotProfile.resolve_with_identity(profile, "/doc", "GET", refresh.view, chosen)[0]

    def metadata_only():
        updated = origin_record(fields, previous=origin)
        return prepare_effective(body, checked_representation(updated), updated, entry)

    with tempfile.TemporaryDirectory() as root:
        database = Path(root) / "refresh.sqlite"

        def persist():
            save_snapshot(database, refresh.identity, entries, 2, None, None)

        def restore():
            with closing(sqlite3.connect(database)) as conn, conn:
                return load_snapshot(conn, refresh.identity, targets, set(), budget, False, None)

        persist()
        measurements = {
            "exact_lookup": measure(lookup, 4000),
            "conditional_lookup": measure(lambda: conditional_response("GET", conditions, lookup()), 2000),
            "unchanged_origin_metadata": measure(lambda: origin_record(CIMultiDict({"ETag": '"upstream"'}),
                                                                         previous=origin), 2000),
            "changed_representation": measure(lambda: prepare_effective(body, checked_representation(origin), origin), 500),
            "metadata_only": measure(metadata_only, 1000),
            "route_construction": measure(lambda: refresh.routes_for(prepared), 1000),
            "persistence": measure(persist, 12),
            "restoration": measure(restore, 12),
        }
        tracemalloc.start()
        restored = restore()
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert restored is not None and len(restored[0]) == count
        return dict(variants=count, prepared_bytes=budget, sqlite_bytes=database.stat().st_size,
                    restoration_python_peak_bytes=peak, operations=measurements)


if __name__ == "__main__":
    print(json.dumps({"scope": "isolated processing and SQLite, no HTTP traffic", "samples": 7,
                      "configurations": [configuration(count) for count in (1, 8, 24)]}, indent=2))
