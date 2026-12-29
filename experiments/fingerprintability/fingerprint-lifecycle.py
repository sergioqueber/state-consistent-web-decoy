import json
import sys

from lab.experiment import fetch, observe, wait_ready
from lab.study import CONTROLS, TARGETS

phase = sys.argv[1]
if phase == "before":
    for site in TARGETS:
        lifecycle = f"http://{site}-app:9000"
        wait_ready(lifecycle + "/health")
        fetch(lifecycle + "/reset", b"")
elif phase == "middle":
    fetch("http://extended-app:9000/publish", b"")
    for site in CONTROLS:
        fetch(f"http://{site}-app:8000/_publish", b"")
elif phase == "restarted":
    for site in TARGETS:
        fetch(f"http://{site}-app:9000/restart", b"")
else:
    raise ValueError(f"Unknown phase: {phase}")

editions = {}
for site in TARGETS:
    wait_ready(f"http://{site}/", expected=None)
    actual = observe(site, "/")
    expected = 2 if site in (*CONTROLS, "extended") and phase != "before" else 1
    if actual != expected:
        raise RuntimeError(f"{phase}: {site} expected edition {expected}, got {actual}")
    editions[site] = actual

print(json.dumps(editions))
