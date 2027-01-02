"""HTTP client for a bounded, single-origin sequence inside a lab network."""
import hashlib
from http.client import HTTPException, IncompleteRead
import json
import sys
import time
from http.cookiejar import CookieJar
from http.cookies import CookieError, SimpleCookie
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, ProxyHandler, Request, build_opener

from observation_report import probes

MAX_BODY = 128 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def value_digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def cookie_snapshot(jar):
    return {(cookie.name, cookie.domain, cookie.path): (value_digest(cookie.value), cookie.expires)
            for cookie in jar}


def response_cookies(headers):
    issued = []
    unparsed = 0
    for header in headers.get_all("Set-Cookie", []):
        parsed = SimpleCookie()
        try:
            parsed.load(header)
        except CookieError:
            unparsed += 1
            continue
        if not parsed:
            unparsed += 1
        for name, item in parsed.items():
            issued.append(dict(name=name, value_sha256=value_digest(item.value),
                               path=item["path"] or None, domain=item["domain"] or None,
                               httponly=bool(item["httponly"]), secure=bool(item["secure"]),
                               samesite=item["samesite"] or None, expires=item["expires"] or None,
                               max_age=item["max-age"] or None))
    return issued, unparsed


def cookie_changes(before, after):
    changes = []
    for key in sorted(before.keys() | after.keys()):
        previous, current = before.get(key), after.get(key)
        if previous is None:
            action = "added"
        elif current is None:
            action = "removed"
        elif previous[0] != current[0]:
            action = "replaced"
        elif previous[1] != current[1]:
            action = "renewed"
        else:
            action = "retained"
        changes.append(dict(name=key[0], domain=key[1], path=key[2], action=action,
                            before_sha256=previous[0] if previous else None,
                            after_sha256=current[0] if current else None,
                            before_expires=previous[1] if previous else None,
                            after_expires=current[1] if current else None))
    return changes


def read_bounded(response, size):
    body = response.read(size)
    remaining = getattr(response, "length", None)
    if len(body) < size and remaining:
        # A bounded read may return early on a truncated Content-Length response.
        raise IncompleteRead(body, remaining)
    return body


def observe(origin, method, path, client, jar):
    from lab.study import Page

    start = time.monotonic()
    before = cookie_snapshot(jar)
    request = Request(origin + path, method=method, headers={"User-Agent": "stanner-lab-observer/1",
                                                            "Accept-Encoding": "identity"})
    try:
        try:
            response = client.open(request, timeout=4)
        except HTTPError as error:
            response = error
        with response:
            body = read_bounded(response, MAX_BODY + 1)
            headers = response.headers
            text = body[:MAX_BODY].decode("utf-8", errors="replace")
            page = Page()
            page.feed(text)
            issued, unparsed = response_cookies(headers)
            after = cookie_snapshot(jar)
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
                page_text=" ".join(" ".join(page.text).split()),
                saved_edition=reading,
                preview_contains_input="field-guide" in text if path.startswith("/release-notes/preview") else None,
                server=headers.get_all("Server", []),
                allow=headers.get_all("Allow", []),
                location=headers.get_all("Location", []),
                content_type=headers.get("Content-Type"),
                content_length=headers.get("Content-Length"),
                header_order=[key for key, _ in headers.raw_items()],
                error_hr=[mark for mark in ("<hr>", "<hr/>", "<hr />") if mark in text],
                cookies={key[0]: digest for key, (digest, _) in after.items()},
                set_cookies=issued,
                unparsed_set_cookies=unparsed,
                cookie_changes=cookie_changes(before, after),
                elapsed_ms=round((time.monotonic() - start) * 1000, 3),
            )
    except (OSError, URLError, HTTPException) as exc:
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
