"""Internal lifecycle control for a lab site or an upstream HTTP process."""
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

from flask import Flask
from waitress import serve

app = Flask(__name__)
child = None
command = sys.argv[1:] if __name__ == "__main__" else []


def stop():
    if child is not None and child.poll() is None:
        child.terminate()
        child.wait(timeout=10)


def start():
    global child
    child = subprocess.Popen(command or [sys.executable, "-m", "lab.site"])
    probe = "/" if command else "/health"
    for _ in range(100):
        if child.poll() is not None:
            raise RuntimeError("Site exited during startup")
        try:
            with urlopen(f"http://127.0.0.1:8000{probe}", timeout=1):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("Site did not become ready")


@app.get("/health")
def health():
    return "ready"


@app.post("/reset")
def reset():
    stop()
    if not command or os.environ.get("LAB_PUBLISH_SNAPSHOT") == "1":
        for filename in ("edition", "edition.tmp"):
            (Path("/state") / filename).unlink(missing_ok=True)
    start()
    return "", 204


@app.post("/publish")
def publish():
    if os.environ.get("LAB_PUBLISH_SNAPSHOT") != "1":
        return "", 404
    edition = Path("/state/edition")
    pending = edition.with_suffix(".tmp")
    pending.write_text("2")
    pending.replace(edition)
    return "", 204


@app.get("/telemetry/pending")
def pending_events():
    if not os.environ.get("SNARE_PROFILE"):
        return "", 404
    db = sqlite3.connect("file:/tmp/snare/profile-state/events.sqlite?mode=ro", uri=True)
    try:
        return str(db.execute("SELECT COUNT(*) FROM pending").fetchone()[0])
    finally:
        db.close()


@app.post("/restart")
def restart():
    stop()
    start()
    return "", 204


if __name__ == "__main__":
    start()
    serve(app, host="0.0.0.0", port=9000, threads=1)
