"""Verify the archive and replay its collectors against a pinned SNARE checkout."""

import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import statistics
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import zipfile


ROOT = Path(__file__).resolve().parent


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def unpack(manifest, scratch):
    for record in [*manifest["processed"], *manifest["bundles"], manifest["raw_manifest"]]:
        check(digest(ROOT / record["path"]) == record["sha256"], record["path"])
    records = [json.loads(row) for row in (ROOT / manifest["raw_manifest"]["path"]).read_text(
        encoding="utf-8").splitlines()]
    check(len(records) == manifest["raw_manifest"]["files"], "Raw manifest count")
    for bundle in manifest["bundles"]:
        path = ROOT / bundle["path"]
        expected = {row["path"]: row for row in records if row["bundle"] == path.name}
        with tarfile.open(path, "r:gz") as archive:
            for member in archive:
                posix = PurePosixPath(member.name)
                check(member.isfile() and not posix.is_absolute() and ".." not in posix.parts
                      and ":" not in member.name and "\\" not in member.name, member.name)
                row = expected.pop(member.name)
                destination = scratch.joinpath(*posix.parts)
                check(destination.is_relative_to(scratch), member.name)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as stream, destination.open("xb") as target:
                    data = stream.read()
                    check(len(data) == row["bytes"] and hashlib.sha256(data).hexdigest() == row["sha256"], member.name)
                    target.write(data)
        check(not expected, f"Missing members in {path.name}")
    print(f"Verified {len(records)} raw files and {len(manifest['processed'])} processed files")


def reproduce(snare, scratch):
    # Export canonical Git bytes so collector source checksums are independent of autocrlf.
    exported = subprocess.check_output(["git", "-c", "core.autocrlf=false", "archive",
                                        "--format=zip", "HEAD", "docs"], cwd=snare)
    with zipfile.ZipFile(io.BytesIO(exported)) as archive:
        archive.extractall(scratch / "source")
    docs = scratch / "source/docs"
    saved = ROOT / "processed/docs"
    directory = scratch / "regenerated"
    directory.mkdir()

    def run(script, *args):
        subprocess.run([sys.executable, str(docs / script), *map(str, args)], cwd=snare, check=True)

    def compare(result, relative):
        reference = saved / relative
        if reference.suffix == ".json":
            actual, expected = load(result), load(reference)
            differing = sorted(key for key in actual.keys() | expected.keys()
                               if actual.get(key) != expected.get(key))
            check(not differing, f"Report differs: {relative} in {differing}")
        else:
            check(result.read_text(encoding="utf-8") == reference.read_text(encoding="utf-8"), relative)
        print(f"Reproduced {relative}")

    iroot = scratch / "refresh-integration-work"
    froot = scratch / "url-fidelity-work"
    historical = iroot / "historical-fidelity-lab"
    hruns = historical / "experiments/fingerprintability/runs"
    fruns = froot / "state-consistent-web-decoy/experiments/fingerprintability/runs"

    d1, d2, d3, d4 = (iroot / f"task{i}-runs" for i in range(1, 5))
    f2, f3, f4, f5, f6 = (froot / f"task{i}-runs" for i in range(2, 7))
    c1, c2, c3, c4 = [base / name for base, name in (
        (d1, "response-clone-ead3e9d13983"), (d2, "response-clone-1a20409f70d4"),
        (d3, "response-clone-20b1e8e934d7"), (d4, "response-clone-0ed8159c2f0b"),
    )]
    h1, h2, h3, h4 = ("observation-http-8sh9pzp3", "observation-http-qapzin7g",
                      "observation-http-z7m6mdky", "observation-http-b9h8l1jz")
    p1, p2, p3, p4 = ("targeted-profile-0r1v395j", "targeted-profile-hf32d7p8",
                      "targeted-profile-svihan91", "targeted-profile-xu08bdei")

    task4 = "refresh-integration/task4"
    comparison = directory / "historical-comparison.json"
    run(task4 + "/historical.py", c3, c4, hruns / h3, hruns / h4, hruns / p3, hruns / p4, comparison)
    check(load(comparison) == load(d4 / comparison.name), "Task 4 historical comparison")
    result = directory / "results.json"
    run(task4 + "/summarize.py", d4, result, "--with-regressions")
    compare(result, task4 + "/results.json")
    run(task4 + "/plot.py", result, directory)
    for name in ("latency.svg", "throughput.svg", "scaling.svg"):
        compare(directory / name, task4 + "/" + name)

    for task, base, clone, live, hb, cb, http, profile in (
        (1, d1, c1, "refresh-task1-ce1cd533db1c", fruns / "observation-http-7veclrn6",
         f6 / "response-clone-e4332eb55c32", h1, p1),
        (2, d2, c2, "refresh-task1-e3ade1b23ec5", hruns / h1, c1, h2, p2),
    ):
        output = directory / f"task{task}.json"
        run(f"refresh-integration/collect-task{task}.py", base, historical, clone, base / live, hb, cb, output,
            "--http", http, "--profile", profile)
        compare(output, f"refresh-integration/task{task}-evidence.json")

    output = directory / "task3.json"
    run("refresh-integration/collect-task3.py", d3, historical, hruns / h2, c2, output, "--http", h3,
        "--profile", p3, "--clone", c3.name, "--live", "refresh-task1-29fa9169f17d")
    compare(output, "refresh-integration/task3-evidence.json")

    offline_reference = load(saved / "refresh-integration/task2-offline-evidence.json")
    offline_raw = load(d2 / "offline-resume.json")
    check(all(offline_reference[key] == value for key, value in offline_raw.items())
          and offline_raw["complete"] and offline_raw["observed"] == 7, "Task 2 offline observations")
    print("Verified the seven Task 2 offline observations")

    # The original URL collector writes to a fixed relative location inside the scratch tree.
    url_output = froot / "snare-extended/docs/url-resolution-evidence.json"
    url_output.parent.mkdir(parents=True)
    subprocess.run([sys.executable, str(froot / "collect-url-evidence.py"), "targeted-clone-y2atint8",
                    "targeted-clone-lmjuh5j6", "targeted-profile-4lbyq9aq", "observation-http-szuk9ibp"],
                   check=True)
    candidate = load(url_output)
    expected = load(saved / "url-resolution-evidence.json")
    baseline = expected["publication_candidate"].pop("baseline_outcome_comparison")
    check(candidate == expected, "URL-resolution observations")
    older = scratch / "fingerprint-expansion-validation/state-consistent-web-decoy/experiments/fingerprintability/runs"
    baseline_file = older / baseline["archive"] / "comparisons.json"
    candidate_file = fruns / "observation-http-szuk9ibp/comparisons.json"
    check(digest(baseline_file) == baseline["baseline_sha256"]
          and digest(candidate_file) == baseline["candidate_sha256"], "URL-resolution comparison checksums")
    def outcomes(path):
        return {tuple(row[k] for k in ("configuration", "phase", "site", "check")): row["outcome"]
                for row in load(path)}
    before_outcomes = outcomes(baseline_file)
    check(before_outcomes == outcomes(candidate_file)
          and len(before_outcomes) == baseline["identical_outcomes"], "URL-resolution comparison outcomes")
    print("Reproduced URL-resolution evidence and 280 baseline outcome comparisons")

    output = directory / "response.json"
    run("response-fidelity/summarize-comparison.py", f2 / "response-clone-428b7ce6a162",
        f2 / "response-clone-ed006a5ef4d6", f2 / "response-clone-1e7c46e2f1f6",
        fruns / "targeted-profile-8i67adfn", fruns / "observation-http-5c2dimnc",
        fruns / "observation-http-szuk9ibp", output)
    compare(output, "response-fidelity/evidence.json")

    output = directory / "html.json"
    run("html-fidelity/summarize.py", f3 / "response-clone-ae60fa7ea97c", f3 / "response-clone-e88c84569034",
        fruns / "targeted-profile-yqa6zqzo", fruns / "observation-http-lgodr44f",
        fruns / "observation-http-5c2dimnc", f3 / "task2-benchmark.json", f3 / "task3-benchmark.json", output)
    compare(output, "html-fidelity/evidence.json")

    output = directory / "headers.json"
    run("header-fidelity/summarize.py", f4 / "task3-wire.json", f4 / "task4-wire-final.json",
        f3 / "response-clone-e88c84569034", f4 / "response-clone-345f1cbca9c4",
        fruns / "targeted-profile-ez6cdcos", fruns / "observation-http-7dek0vx3",
        fruns / "observation-http-lgodr44f", f4 / "task3-benchmark-final.json",
        f4 / "task4-benchmark-final.json", output)
    compare(output, "header-fidelity/evidence.json")

    for module, base, before, after, hb, ha, profile in (
        ("cache", f5, f4 / "response-clone-345f1cbca9c4", f5 / "response-clone-6070fee1f6b9",
         "observation-http-7dek0vx3", "observation-http-2hg20vup", "targeted-profile-lf9jxbqa"),
        ("query", f6, f5 / "response-clone-6070fee1f6b9", f6 / "response-clone-e4332eb55c32",
         "observation-http-2hg20vup", "observation-http-7veclrn6", "targeted-profile-sg8oxs9l"),
    ):
        output = directory / f"{module}.json"
        run(f"{module}-fidelity/collect-evidence.py", base, before, after, fruns / hb, fruns / ha,
            fruns / profile, output)
        compare(output, f"{module}-fidelity/evidence.json")

    raw = iroot / "private-date-runs"
    before, after = load(raw / "before.json"), load(raw / "after.json")
    for mode, counts, medians in (("byte_preserving", (140, 0), (5.371, 0.324)),
                                  ("localised", (140, 140), (10.206, 5.120))):
        for rows, preps, writes, median in zip((before[mode], after[mode]), counts, (140, 0), medians):
            check(sum(r["preparations"] for r in rows) == preps and sum(r["writes"] for r in rows) == writes
                  and sum(r["origin_200s"] for r in rows) == 140
                  and round(statistics.median(r["median_poll_ms"] for r in rows), 3) == median, mode)
    print("Reproduced the private Date benchmark table")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snare", type=Path, help="Checkout at the SNARE commit from manifest.json")
    args = parser.parse_args()
    manifest = load(ROOT / "manifest.json")
    if args.snare:
        args.snare = args.snare.resolve()
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=args.snare, text=True).strip()
        check(head == manifest["snare_commit"], "Wrong SNARE evidence revision")
    workspace = ROOT.parents[2]
    with TemporaryDirectory(prefix="verify-refresh-evidence-", dir=workspace) as work:
        scratch = Path(work).resolve()
        check(scratch.parent == workspace, "Unexpected verification directory")
        unpack(manifest, scratch)
        if args.snare:
            reproduce(args.snare, scratch)


if __name__ == "__main__":
    main()
