import json
import os
from pathlib import Path

from flask import Flask, render_template, request
from waitress import serve

from .policies import make_policy


def create_app(name, root, seed):
    app = Flask(__name__)
    releases = json.loads((Path(__file__).parent / "content/releases.json").read_text())
    # One Waitress worker thread owns the policy and its SQLite connection.
    policy = None

    def current_policy():
        nonlocal policy
        if policy is None:
            policy = make_policy(name, root, seed)
        return policy

    @app.get("/health")
    def health():
        return "ready"

    @app.post("/_publish")
    def publish():
        current_policy().publish()
        return "", 204

    @app.get("/")
    @app.get("/release-notes")
    def page():
        notes = request.path == "/release-notes"
        version = current_policy().read()
        return render_template("page.html", version=version, content=releases[str(version)],
                               title="Release notes" if notes else "Home", notes=notes)

    return app


if __name__ == "__main__":
    serve(create_app(os.environ["POLICY"], Path("/state"), int(os.environ["RUN_SEED"])),
          host="0.0.0.0", port=8000, threads=1)
