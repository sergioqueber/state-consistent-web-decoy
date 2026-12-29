"""Two genuine HTTP implementations share one publication model and template."""
import json
import os
from pathlib import Path

from flask import Flask, request
from jinja2 import Environment, FileSystemLoader
from waitress import serve

ROOT = Path(__file__).parent


class Publication:
    def __init__(self, root):
        self.edition = root / "edition"
        if not self.edition.exists():
            self.edition.write_text("1")
        self.releases = json.loads((ROOT / "content/releases.json").read_text())
        env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True)
        self.template = env.get_template("page.html")

    def publish(self):
        pending = self.edition.with_suffix(".tmp")
        pending.write_text("2")
        pending.replace(self.edition)

    def render(self, path, version=None):
        current = int(self.edition.read_text())
        if version is None:
            version = current
        if version > current or str(version) not in self.releases:
            return None
        notes = path != "/"
        return self.template.render(version=version, content=self.releases[str(version)],
                                    title="Release notes" if notes else "Home", notes=notes)


def create_app(root):
    app = Flask(__name__)
    publication = Publication(root)

    @app.get("/health")
    def health():
        return "ready"

    @app.post("/_publish")
    def publish():
        publication.publish()
        return "", 204

    @app.get("/")
    @app.get("/release-notes")
    @app.get("/releases/<int:version>")
    def page(version=None):
        return publication.render(request.path, version) or ("Missing release", 404)

    return app


def serve_aiohttp(root):
    from aiohttp import web

    publication = Publication(root)

    async def health(request):
        return web.Response(text="ready")

    async def publish(request):
        publication.publish()
        return web.Response(status=204)

    async def page(request):
        version = request.match_info.get("version")
        body = publication.render(request.path, int(version) if version else None)
        if body is None:
            raise web.HTTPNotFound()
        return web.Response(text=body, content_type="text/html")

    app = web.Application()
    app.router.add_get("/health", health)
    app.router.add_post("/_publish", publish)
    for route in ("/", "/release-notes", r"/releases/{version:[0-9]+}"):
        app.router.add_get(route, page)
    web.run_app(app, host="0.0.0.0", port=8000)


if __name__ == "__main__":
    if os.environ.get("REFERENCE_SERVER") == "aiohttp":
        serve_aiohttp(Path("/state"))
    else:
        serve(create_app(Path("/state")), host="0.0.0.0", port=8000, threads=1)
