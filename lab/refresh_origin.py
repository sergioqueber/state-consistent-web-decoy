"""Isolated origin with an observable release and an interruptible required page."""
import hashlib
from collections import Counter
from pathlib import Path

from flask import jsonify, request
from waitress import serve

from .site import create_app

app = create_app(Path("/state"))
blocked = False
traffic = Counter()


@app.post("/_break")
def interrupt():
    global blocked
    blocked = True
    return "", 204


@app.post("/_recover")
def recover():
    global blocked
    blocked = False
    return "", 204


@app.get("/_traffic")
def totals():
    return jsonify(traffic)


@app.before_request
def inject_failure():
    if blocked and request.path == "/release-notes":
        return "Temporary failure", 503


@app.after_request
def account(response):
    if request.path.startswith("/_") or request.path == "/health":
        return response
    revision = Path("/state/edition").read_text()
    if revision == "2" and request.path == "/":
        response.set_data(response.get_data() + b'<a href="/releases/1">Earlier release</a>')
    response.headers["X-Source-Revision"] = revision
    if response.status_code == 200:
        response.set_etag(hashlib.sha256(response.get_data()).hexdigest())
        response.make_conditional(request)
    if request.headers.get("X-Lab-Observer") == "1":
        return response
    traffic["requests"] += 1
    traffic["body_bytes"] += len(response.get_data()) if response.status_code != 304 else 0
    traffic[str(response.status_code)] += 1
    return response


if __name__ == "__main__":
    # Serialize publication, body rendering and revision tagging.
    serve(app, host="0.0.0.0", port=8000, threads=1)
