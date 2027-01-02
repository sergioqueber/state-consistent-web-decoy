"""Record raw query requests around the pinned PR #6 WSGI fixture."""

import json

from waitress import serve

from lab.refresh_origin import app


def observe(environ, start):
    # Waitress provides the original target in REQUEST_URI, including escaping.
    target = environ.get("REQUEST_URI", "")

    def record(status, fields, exc_info=None):
        if environ.get("QUERY_STRING"):
            headers = dict(fields)
            print("TASK3_ORIGIN " + json.dumps(dict(raw_target=target, status=int(status.split()[0]),
                                                   condition=environ.get("HTTP_IF_NONE_MATCH"),
                                                   tag=headers.get("ETag"),
                                                   revision=headers.get("X-Source-Revision"))), flush=True)
        return start(status, fields, exc_info)

    return app(environ, record)


if __name__ == "__main__":
    serve(observe, host="0.0.0.0", port=8000, threads=1)
