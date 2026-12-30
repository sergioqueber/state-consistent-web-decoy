"""HTTP client for a bounded, single-origin sequence inside a lab network."""
import hashlib
import json
import sys
import time
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, ProxyHandler, Request, build_opener

from lab.study import Page
from observation_report import probes

MAX_BODY = 128 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def observe(origin, method, path, client, jar):
    start = time.monotonic()
    request = Request(origin + path, method=method, headers={"User-Agent": "stanner-lab-observer/1",
                                                            "Accept-Encoding": "identity"})
    try:
        try:
            response = client.open(request, timeout=4)
        except HTTPError as error:
            response = error
        with response:
            body = response.read(MAX_BODY + 1)
            headers = response.headers
            text = body[:MAX_BODY].decode("utf-8", errors="replace")
            page = Page()
            page.feed(text)
            reading = None
            if path == "/reading-list/current" and headers.get_content_type() == "application/json":
                try:
                    value = json.loads(text)
                    reading = value.get("saved_edition") if isinstance(value, dict) else None
                except ValueError:
                    pass
            return dict(
                status="completed" if len(body) <= MAX_BODY else "inconclusive",
                http_status=response.status,
                body_bytes=len(body),
                body_sha256=hashlib.sha256(body).hexdigest(),
                body_limit_exceeded=len(body) > MAX_BODY,
                edition=page.edition,
                saved_edition=reading,
                preview_contains_input="field-guide" in text if path.startswith("/release-notes/preview") else None,
                server=headers.get_all("Server", []),
                allow=headers.get_all("Allow", []),
                location=headers.get_all("Location", []),
                content_type=headers.get("Content-Type"),
                content_length=headers.get("Content-Length"),
                header_order=[key for key, _ in headers.raw_items()],
                error_hr=[mark for mark in ("<hr>", "<hr/>", "<hr />") if mark in text],
                cookies={c.name: hashlib.sha256(c.value.encode()).hexdigest() for c in jar},
                elapsed_ms=round((time.monotonic() - start) * 1000, 3),
            )
    except (OSError, URLError) as exc:
        return dict(status="failed", error=str(exc), elapsed_ms=round((time.monotonic() - start) * 1000, 3))


def browser():
    jar = CookieJar()
    return build_opener(ProxyHandler({}), NoRedirect(), HTTPCookieProcessor(jar)), jar


def run(config, origin):
    returning = browser()
    for name, method, path, role in probes(config):
        client, jar = returning if role == "returning" else browser()
        yield dict(observation=name, method=method, path=path, visitor=role,
                   **observe(origin, method, path, client, jar))


if __name__ == "__main__":
    for row in run(*sys.argv[1:]):
        print(json.dumps(row), flush=True)
