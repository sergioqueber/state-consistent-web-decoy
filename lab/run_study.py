"""Host entry point for behavioural studies with deployment provenance."""
import argparse
import subprocess
import tempfile
from pathlib import Path

from .provenance import ROOT, save

COMPOSE = ("docker", "compose", "--profile", "study")


def compose(*args):
    subprocess.run((*COMPOSE, *args), cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=("steady", "publication", "session-outage"))
    args = parser.parse_args()
    output = ROOT / "results"
    output.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix=f"study-{args.scenario}-", dir=output))
    # Compose's study service mounts this directory tree at /results.
    compose("up", "-d", "--wait", "reference", "aiohttp", "snare", "extended", "opencanary")
    save(directory / "provenance.json", COMPOSE)
    if args.scenario == "session-outage":
        from .session_outage import run
        run(directory, COMPOSE)
    else:
        compose("run", "--rm", "--no-deps", "-e", "SCENARIO=" + args.scenario,
                "-e", "STUDY_DIRECTORY=" + directory.name, "study")
    if not (directory / "summary.json").is_file():
        raise RuntimeError(f"No summary in {directory}; verify the study image was rebuilt")
    print(directory)


if __name__ == "__main__":
    main()
