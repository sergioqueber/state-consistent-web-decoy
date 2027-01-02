"""Compare archived Task 1 and Task 2 observations without changing either archive."""

import argparse
import json
from pathlib import Path
import runpy


helpers = runpy.run_path(str(Path(__file__).with_name("collect-task1.py")))
load = helpers["load"]


def main(args):
    task2 = helpers["main"](args)
    task1 = load(args.runs / "task1-baseline.json")
    if not task1["complete"] or task1["planned"] != task1["observed"]:
        raise ValueError("Incomplete Task 1 baseline")

    def refreshed(archive):
        return {row["target"]: {"status": row["status"], "body_sha256": row["sha256"],
                                "cache": {key.lower(): value for key, value in row["headers"] if key.lower() in (
                                    "cache-control", "etag", "last-modified", "expires",
                                )}} for row in archive["observations"] if row["step"] == "first-refresh"}

    before, after = refreshed(task1), refreshed(task2["targeted"])
    if not before or before.keys() - after.keys():
        raise ValueError("The matched Task 1 paths are incomplete")
    settings = task2["live_refresh"]["settings"]
    if (len(settings.get("conditional_visitor", [])) != 3 or len(settings.get("conditional_telemetry", [])) != 3
            or settings["state_after"].get("edition") != 2 or settings["state_after"]["pending"]):
        raise ValueError("Conditional telemetry or snapshot evidence is incomplete")
    task2["task1_baseline"] = task1
    task2["matched_refreshed"] = {path: {"task1": before[path], "task2": after[path]} for path in sorted(before)}
    return task2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runs", "historical_lab", "clone", "live", "http_baseline", "clone_baseline", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--http", required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(main(args), indent=2) + "\n", encoding="utf-8")
