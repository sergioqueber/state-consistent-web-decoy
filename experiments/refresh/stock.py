"""Operator-managed stock condition: stage an ordinary upstream clone and restart."""
import asyncio
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from snare.cloner import Cloner

ORIGIN = "http://refresh-origin:8000"


async def clone(directory):
    cloner = Cloner(ORIGIN, 3, None, directory)
    await cloner.get_root_host()
    await cloner.run()
    root = Path(cloner.target_path)
    entries = json.loads((root / "meta.json").read_text())
    # The operator requires a readable homepage, current notes and permanent bookmark.
    for path in ("/index.html", "/release-notes", "/releases/1"):
        if b"data-release=" not in (root / entries[path]["hash"]).read_bytes():
            raise ValueError(f"Incomplete clone at {path}")
    digest = hashlib.sha256()
    for path, entry in sorted(entries.items()):
        digest.update(path.encode() + b"\0" + hashlib.sha256((root / entry["hash"]).read_bytes()).digest())
    return root, digest.hexdigest()


command = sys.argv[1:]
child = subprocess.Popen(command)
previous = directory = None
try:
    while child.poll() is None:
        time.sleep(5)
        stage = Path(tempfile.mkdtemp())
        try:
            root, digest = asyncio.run(clone(str(stage)))
            if digest == previous:
                continue
            args = command.copy()
            args[args.index("--page-dir") + 1] = str(root)
            child.terminate()
            child.wait(timeout=10)
            child = subprocess.Popen(args)
            previous = digest
            if directory:
                shutil.rmtree(directory)
            directory, stage = stage, None
        except (ValueError, KeyError, OSError) as exc:
            print(f"Retaining stock clone: {exc}", flush=True)
        finally:
            if stage:
                shutil.rmtree(stage)
finally:
    if child.poll() is None:
        child.terminate()
        child.wait(timeout=10)
