"""Package the same edition-one fixture for both upstream HTTP servers."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from werkzeug.exceptions import Forbidden

from lab.site import create_app


root = Path("/pages")
(root / "static").mkdir(parents=True)
metadata = {}
with TemporaryDirectory() as state:
    client = create_app(Path(state)).test_client()
    for route, filename in [
        ("/", "index.html"),
        ("/release-notes", "static/release-notes"),
        ("/releases/1", "static/releases/1"),
        ("/status_404", "404.html"),
    ]:
        response = client.get(route)
        if route != "/status_404" and response.status_code != 200:
            raise RuntimeError(f"Could not render {route}")
        (root / filename).parent.mkdir(parents=True, exist_ok=True)
        (root / filename).write_bytes(response.data)
        key = "/index.html" if route == "/" else route
        metadata[key] = {"hash": filename, "headers": [{"Content-Type": response.content_type}]}
    if client.post("/_publish").status_code != 204:
        raise RuntimeError("Could not publish the second fixture edition")
    bundle = Path("/edition-2")
    bundle.mkdir()
    entries = {}
    for route, filename in [("/", "home.html"), ("/release-notes", "notes.html")]:
        response = client.get(route)
        if response.status_code != 200:
            raise RuntimeError(f"Could not render edition 2 of {route}")
        (bundle / filename).write_bytes(response.data)
        entries[route] = {"hash": filename, "headers": [{"Content-Type": response.content_type}]}
    (bundle / "meta.json").write_text(json.dumps(entries))
(root / "403.html").write_text(Forbidden().get_body())
(root / "meta.json").write_text(json.dumps(metadata))
