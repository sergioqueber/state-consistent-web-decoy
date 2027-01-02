"""Reproduce the unchanged historical lab and frozen-source SNARE tests."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys

from run import BASE, ROOT, save


GROUPS = (
    "test_resource_lookup.py", "test_query_fidelity.py", "test_refresh*.py", "test_refresh_storage.py",
    "test_cache_policy.py", "test_response_headers.py", "test_captured_response.py", "test_html_fidelity.py",
    "test_cloner*.py", "test_profile*.py", "test_server*.py", "test_tanner_handler_parse_tanner_response.py",
    "test_middleware.py",
)


def historical_runner(module, arguments):
    # PowerShell and Docker Compose on Windows need lowercase project names.
    code = ("import runpy,string,sys,tempfile; tempfile._RandomNameSequence.characters=string.ascii_lowercase"
            "+string.digits; sys.path.insert(0,'experiments/fingerprintability'); "
            f"sys.argv={[module, *arguments]!r}; "
            f"runpy.run_path('experiments/fingerprintability/{module}',run_name='__main__')")
    return [sys.executable, "-c", code]


def run(output):
    output = output.resolve()
    logs = output / "regressions"
    logs.mkdir(parents=True, exist_ok=False)
    historical = ROOT.parent / "historical-fidelity-lab"
    lab = ROOT.parent / "state-consistent-web-decoy"
    env = dict(os.environ, FINGERPRINT_SOURCE_PROJECT="fidelity-integration3")
    docker = ["docker", "run", "--rm", "--network", "none", "--user", "root"]
    snare = docker + ["--entrypoint", "python", BASE, "-m", "unittest", "discover", "-s", "snare/tests"]
    focused = [(f"snare-{pattern.replace('*', '-all').removesuffix('.py')}", ROOT, snare + ["-p", pattern])
               for pattern in GROUPS]
    audit = ROOT / "docs" / "refresh-integration" / "verify-offline-task2.py"
    recovery = docker + ["--mount", f"type=bind,source={audit},target=/audit.py,readonly",
                         "--env", "PYTHONPATH=/app", "--entrypoint", "python", BASE, "/audit.py"]
    tasks = [
        ("abc", historical, historical_runner("run-observation-expansion.py", ["http", "--configuration", "all"])),
        ("profile", historical, historical_runner("run-targeted-investigation.py", ["profile"])),
        ("clone", ROOT, [sys.executable, "docs/response-fidelity/run-comparison.py", str(historical), str(output)]),
        ("snare-full", ROOT, snare), ("offline-supplement", ROOT, recovery), *focused,
    ]
    for label, checkout, discovery, import_root in (
        ("lab-historical-fingerprintability", historical, "experiments/fingerprintability/tests",
         "/lab-repo/experiments/fingerprintability"),
        ("lab-historical", historical, "tests", "/lab-repo"), ("lab-refresh", lab, "tests", "/lab-repo"),
    ):
        args = docker + ["--mount", f"type=bind,source={checkout},target=/lab-repo,readonly", "--workdir", "/lab-repo",
                         "--env", f"PYTHONPATH=/lab-repo:{import_root}", "--entrypoint", "python",
                         "fidelity-integration3-study", "-m", "unittest", "discover", "-s", discovery]
        tasks.append((label, checkout, args))
    save(logs / "plan.json", [{"name": label, "cwd": str(cwd), "command": args} for label, cwd, args in tasks])

    def execute(task):
        label, cwd, args = task
        out_path, err_path = logs / f"{label}.stdout", logs / f"{label}.stderr"
        with out_path.open("w", encoding="utf-8") as out, err_path.open("w", encoding="utf-8") as err:
            result = subprocess.run(args, cwd=cwd, env=env, stdout=out, stderr=err, encoding="utf-8", check=False)
        first = out_path.read_text(encoding="utf-8", errors="replace").splitlines()
        return dict(name=label, exit=result.returncode, archive=first[0] if first and label in (
                        "abc", "profile", "clone") else None)

    results = []
    with ThreadPoolExecutor(max_workers=2) as executor:
        for result in executor.map(execute, tasks):
            results.append(result)
            print(result, flush=True)
            save(logs / "progress.json", results)
    if any(result["exit"] for result in results):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
