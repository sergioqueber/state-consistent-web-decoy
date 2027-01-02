"""Run exact-target conditional probes and check local reading-list continuity."""

from contextlib import closing
import hashlib
import http.client
from http.cookies import SimpleCookie
import json
from pathlib import Path
import sys
import time


phase, prefix, left, right = sys.argv[1:]
state = Path("/tmp/task3-visitors.json")
saved = "/reading-list/current"
rows = []


def visit(label, target, status, *, method="GET", tag=None, cookie=None):
    key = prefix + "-" + label
    headers = {"X-Lab-Id": key, "User-Agent": "refresh-query-fixture"}
    if tag:
        headers["If-None-Match"] = tag
    if cookie:
        headers["Cookie"] = cookie
    with closing(http.client.HTTPConnection("127.0.0.1", 8000, timeout=5)) as client:
        client.request(method, target, headers=headers)
        response = client.getresponse()
        data = response.read()
        if response.status != status:
            raise RuntimeError((phase, target, method, status, response.status))
        row = dict(id=key, phase=phase, target=target, method=method, status=status,
                   sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), condition=tag,
                   etag=response.getheader("ETag"), cache_control=response.getheader("Cache-Control"),
                   cookie=response.getheader("Set-Cookie") is not None)
        rows.append(row)
        if target != saved and (row["cookie"] or row["cache_control"] != "no-cache"
                                or (status == 304 and (data or response.getheader("Content-Length")))):
            raise RuntimeError(("Invalid passive resource policy", row))
        return row, data, response.getheader("Set-Cookie")


if phase == "restarted":
    for attempt in range(50):
        try:
            with closing(http.client.HTTPConnection("127.0.0.1", 8000, timeout=1)) as client:
                client.request("GET", "/")
                client.getresponse().read()
            break
        except OSError:
            time.sleep(.2)
    else:
        raise RuntimeError("Restarted SNARE did not become ready")

first, _, _ = visit("left", left, 200)
second, _, _ = visit("right", right, 200)
if not first["etag"] or not second["etag"] or first["etag"] == second["etag"] or first["sha256"] == second["sha256"]:
    raise RuntimeError("Independent origin bodies and visitor validators were expected")
visit("match-get", left, 304, tag=first["etag"])
visit("match-head", right, 304, method="HEAD", tag=second["etag"])
visit("cross-get", right, 200, tag=first["etag"])
if phase == "published":
    _, data, field = visit("save", saved, 200, method="POST")
    token = SimpleCookie(field)["sess_uuid"].value
    if json.loads(data)["saved_edition"] != 2:
        raise RuntimeError("Could not save published edition")
    state.write_text(json.dumps([token, first["etag"], second["etag"]]))
else:
    token, left_tag, right_tag = json.loads(state.read_text())
    state.unlink()
    if (left_tag, right_tag) != (first["etag"], second["etag"]):
        raise RuntimeError("Validator changed on restart")
_, remembered, _ = visit("returning-visitor", saved, 200, cookie="sess_uuid=" + token)
_, independent, _ = visit("independent-visitor", saved, 200)
if json.loads(remembered)["saved_edition"] != 2 or json.loads(independent)["saved_edition"] is not None:
    raise RuntimeError("Returning and independent reading-list state disagree with the fixture")
print(json.dumps(rows))
