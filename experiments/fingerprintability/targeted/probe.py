"""First-hop client. Cookie jars remain inside their respective containers."""
import hashlib
import json
import sys
from html.parser import HTMLParser
from http.client import HTTPException
from http.cookiejar import LWPCookieJar
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

from http_observer import NoRedirect, cookie_changes, cookie_snapshot, read_bounded, response_cookies


class PageLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        self.links.extend(value for key, value in attrs if key in ("href", "src", "action") and value is not None)

    def handle_data(self, value):
        self.text.append(value)


def observe(origin, method, path, request_id, form=None):
    jar_path = Path("/tmp") / (urlsplit(origin).hostname + ".cookies")
    jar = LWPCookieJar(str(jar_path))
    if jar_path.is_file():
        jar.load(ignore_discard=True, ignore_expires=True)
    before = cookie_snapshot(jar)
    opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPCookieProcessor(jar))
    headers = {"X-Lab-Id": request_id, "User-Agent": "stanner-targeted-lab/1", "Accept-Encoding": "identity"}
    data = b"" if method == "POST" else None
    if form == "urlencoded":
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        data = b"note=field-guide"
    elif form in ("multipart-text", "reference-file"):
        headers["Content-Type"] = "multipart/form-data; boundary=lab-form"
        data = b'--lab-form\r\nContent-Disposition: form-data; name="note"\r\n\r\nfield-guide\r\n'
        if form == "reference-file":
            if urlsplit(origin).hostname != "reference-fixture":
                raise ValueError("File form is limited to the genuine fixture")
            data += (b'--lab-form\r\nContent-Disposition: form-data; name="document"; filename="note.txt"\r\n'
                     b"Content-Type: text/plain\r\n\r\nlab note\r\n")
        data += b"--lab-form--\r\n"
    try:
        try:
            response = opener.open(Request(origin + path, data=data, method=method, headers=headers), timeout=12)
        except HTTPError as exc:
            response = exc
        with response:
            body = read_bounded(response, 16385)
            content_type = response.headers.get("Content-Type")
            decoded = body[:16384].decode("utf-8", errors="replace")
            page = PageLinks()
            payload = None
            if response.headers.get_content_type() == "text/html":
                page.feed(decoded)
            if response.headers.get_content_type() == "application/json":
                try:
                    payload = json.loads(decoded)
                except ValueError:
                    pass
            issued, unparsed = response_cookies(response.headers)
            after = cookie_snapshot(jar)
            jar.save(ignore_discard=True, ignore_expires=True)
            return dict(execution="completed" if len(body) <= 16384 else "inconclusive",
                        status=response.status, media_type=content_type, location=response.headers.get("Location"),
                        cache_control=response.headers.get("Cache-Control"), etag=response.headers.get("ETag"),
                        asset_header=response.headers.get("X-Fixture-Asset"),
                        body_sha256=hashlib.sha256(body).hexdigest(),
                        visible_text=" ".join(" ".join(page.text).split()),
                        links=page.links, horizontal_rule=[mark for mark in ("<hr>", "<hr/>", "<hr />") if mark in decoded],
                        json_body=payload, set_cookies=issued, unparsed_set_cookies=unparsed,
                        cookie_changes=cookie_changes(before, after))
    except (OSError, URLError, HTTPException) as exc:
        return dict(execution="failed", error=str(exc))


if __name__ == "__main__":
    print(json.dumps(observe(*json.loads(sys.argv[1]))))
