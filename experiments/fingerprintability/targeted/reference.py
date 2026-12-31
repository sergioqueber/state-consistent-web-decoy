"""Small genuine Flask application used only as a targeted experiment control."""
from datetime import timedelta
from secrets import token_hex

from flask import Flask, Response, jsonify, redirect, request, session
from waitress import serve

app = Flask(__name__)
app.config.update(SECRET_KEY=token_hex(32), SESSION_COOKIE_NAME="fixture_session",
                  PERMANENT_SESSION_LIFETIME=timedelta(seconds=75), SESSION_COOKIE_SAMESITE="Lax")


@app.get("/")
def home():
    links = ("/only-slash/", "/directory", "/colors", "/colors?shade=red", "/colors?shade=blue",
             "/asset.txt", "/accepted", "/go", "/form")
    return "<h1>Field guide</h1>" + "".join(f'<a href="{link}">Resource</a>' for link in links)


@app.get("/only-slash/")
@app.get("/directory/")
def directory():
    return "<p>Directory resource</p>"


@app.get("/colors")
def colors():
    shade = request.args.get("shade", "default")
    return f"<p>Color {shade if shade in ('red', 'blue', 'green') else 'default'}</p>"


@app.get("/asset.txt")
def asset():
    return Response("field-guide asset\n", content_type="text/plain",
                    headers={"X-Fixture-Asset": "yes", "Cache-Control": "public, max-age=60", "ETag": '"asset-v1"'})


@app.get("/accepted")
def accepted():
    return "<p>Accepted reference response</p>", 202


@app.get("/go")
def go():
    return redirect("/asset.txt", 302)


@app.route("/form", methods=["GET", "POST"])
def form():
    if request.method == "GET":
        return '<form method="post"><input name="note"></form>'
    upload = request.files.get("document")
    return jsonify(note=request.form.get("note"), file_bytes=len(upload.read(256)) if upload else None)


@app.get("/release-notes/preview")
def preview():
    text = request.args.get("text", "")
    return jsonify(preview=text, publication_edition=1, saved_edition=session.get("saved_edition"))


@app.route("/reading-list/current", methods=["GET", "POST", "DELETE"])
def reading_list():
    session.permanent = True
    if request.method == "POST":
        session["saved_edition"] = 1
    elif request.method == "DELETE":
        session.pop("saved_edition", None)
    return jsonify(saved_edition=session.get("saved_edition"))


@app.errorhandler(404)
def missing(_):
    return "<!doctype html><title>Missing resource</title><p>No such resource</p><hr>", 404


if __name__ == "__main__":
    serve(app, host="0.0.0.0", port=8000, threads=2)
