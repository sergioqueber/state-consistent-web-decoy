"""Internal lifecycle control for one fixed application process."""
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

from flask import Flask, request
from waitress import serve

app = Flask(__name__)
child = None
seed = 42


def stop():
    if child is not None and child.poll() is None:
        child.terminate()
        child.wait(timeout=10)


def start():
    global child
    child = subprocess.Popen([sys.executable, "-m", "lab.site"],
                             env={**os.environ, "RUN_SEED": str(seed)})
    for _ in range(100):
        if child.poll() is not None:
            raise RuntimeError("Site exited during startup")
        try:
            with urlopen("http://127.0.0.1:8000/health", timeout=1):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("Site did not become ready")


@app.get("/health")
def health():
    return "ready"


@app.post("/reset")
def reset():
    global seed
    seed = int(request.get_data(as_text=True))
    stop()
    for filename in ("edition", "edition.tmp", "persona.sqlite", "persona.sqlite-journal"):
        (Path("/state") / filename).unlink(missing_ok=True)
    start()
    return "", 204


@app.post("/restart")
def restart():
    stop()
    start()
    return "", 204


if __name__ == "__main__":
    start()
    serve(app, host="0.0.0.0", port=9000, threads=1)
