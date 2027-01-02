"""Use the pinned lab runner with separate original and STANNER captures."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4


CLONER_SERVICE = """
  extended-fixture-clone:
    image: ${FINGERPRINT_SOURCE_PROJECT}-extended-app
    entrypoint: ["python", "/targeted/extended-clone.py"]
    environment: {PYTHONPATH: /app}
    user: root
    volumes:
      - fixture:/fixture
      - "${TARGETED_DIR}/extended-clone.py:/targeted/extended-clone.py:ro"
    networks: [lab]
"""

CAPTURE_METRICS = """
    print(json.dumps({"capture_entries": len(metadata),
                      "body_bytes": sum((folder / entry["hash"]).stat().st_size
                                        for entry in metadata.values()),
                      "metadata_bytes": (folder / "meta.json").stat().st_size}))
"""


def replace(path, old, new):
    content = path.read_text(encoding="utf-8")
    if content.count(old) != 1:
        raise ValueError(f"Unexpected pinned fixture or runner content: {path}")
    path.write_text(content.replace(old, new), encoding="utf-8")


def main(lab, output_parent):
    root = lab / "experiments" / "fingerprintability"
    sys.path.insert(0, str(root))
    run = runpy.run_path(str(root / "run-targeted-investigation.py"))["run"]
    bindings = run.__globals__
    docker = bindings["docker"]
    archive = bindings["archive"]
    output_parent.mkdir(parents=True, exist_ok=True)
    output = output_parent / f"response-clone-{uuid4().hex[:12]}"
    print(output, flush=True)

    def run_both(*args, **kwargs):
        result = docker(*args, **kwargs)
        if args[-4:] == ("run", "--rm", "--no-deps", "fixture-clone") and not result.returncode:
            start = perf_counter()
            candidate = docker(*args[:-1], "extended-fixture-clone", check=False)
            archive(output, "extended-cloner", candidate)
            (output / "extended-cloner-elapsed.json").write_text(
                json.dumps({"wall_seconds_including_container_startup": perf_counter() - start}), encoding="utf-8"
            )
            candidate.check_returncode()
        return result

    with TemporaryDirectory(prefix="stanner-response-") as work:
        work = Path(work)
        fixture = work / "targeted"
        shutil.copytree(root / "targeted", fixture)
        for name in ("observation_report.py", "http_observer.py"):
            shutil.copyfile(root / name, work / name)
        replace(fixture / "reference.py", 'links = ("/only-slash/", "/directory",',
                'links = ("/only-slash/", "/only-slash", "/directory/", "/directory", "/missing-item",')
        compose = fixture / "clone-compose.yaml"
        replace(compose, "  extended:\n    <<: *cloned",
                '  extended:\n    command: ["python", "start-snare", "--path", "/tmp", '
                '"--page-dir", "/fixture/extended/pages/reference-fixture", "--tanner", "tanner", '
                '"--port", "8000", "--host-ip", "0.0.0.0", "--no-dorks", "true", '
                '"--auto-update", "false"]' + "\n" + CLONER_SERVICE)
        clone = fixture / "extended-clone.py"
        shutil.copyfile(fixture / "clone.py", clone)
        replace(clone, '"/fixture/snare"', '"/fixture/extended"')
        replace(clone, "\n\nasyncio.run(clone())", CAPTURE_METRICS + "\n\nasyncio.run(clone())")
        bindings["EVENT_SCRIPT"] = bindings["EVENT_SCRIPT"].replace(
            "method=event.get('method'),",
            "method=event.get('method'), status=event.get('status'), status_basis=event.get('status_basis'),",
        )
        bindings.update(FIXTURE=fixture, docker=run_both)
        try:
            return run("clone", output)
        finally:
            if output.exists():
                settings = {
                    "image_prefix": os.environ["FINGERPRINT_SOURCE_PROJECT"],
                    "fixture_sha256": {file.name: hashlib.sha256(file.read_bytes()).hexdigest()
                                       for file in sorted(fixture.glob("*")) if file.is_file()},
                    "comparison_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                }
                (output / "response-settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("output_parent", type=Path)
    args = parser.parse_args()
    if not os.environ.get("FINGERPRINT_SOURCE_PROJECT"):
        parser.error("set FINGERPRINT_SOURCE_PROJECT to the pinned image prefix")
    raise SystemExit(0 if main(args.lab.resolve(), args.output_parent.resolve()) else 1)
