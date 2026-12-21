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
(root / "403.html").write_text(Forbidden().get_body())
(root / "meta.json").write_text(json.dumps(metadata))
