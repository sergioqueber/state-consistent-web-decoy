"""Plan coverage independently of collected responses and report descriptive observations."""
from collections import Counter
import math
import re

SITES = {
    "A": ("reference", "aiohttp", "snare", "extended", "opencanary"),
    "B": ("reference", "aiohttp", "snare", "extended", "opencanary"),
    "C": ("nginx-control", "apache-control", "snare", "extended", "opencanary"),
}
PHASES = {"A": ("before", "middle", "restarted"), "B": ("before", "middle", "restarted"),
          "C": ("before", "restarted")}
TECHNOLOGY = ("Nmap", "WhatWeb")
# role, method, path, cookie jar. A HEAD query here is a read of ordinary text.
GENERAL = (
    ("home-initial", "GET", "/", "returning"),
    ("home-returning", "GET", "/", "returning"),
    ("home-fresh", "GET", "/", "fresh"),
    ("home-head", "HEAD", "/", "independent"),
    ("home-options", "OPTIONS", "/", "independent"),
    ("home-unsupported", "LABPROBE", "/", "independent"),
    ("missing-one", "GET", "/lab-observation-missing-one", "independent"),
    ("missing-two", "GET", "/lab-observation-missing-two", "independent"),
)
PUBLICATION = (
    ("notes", "GET", "/release-notes", "returning"),
    ("notes-query", "GET", "/release-notes?view=field-guide", "returning"),
    ("historical", "GET", "/releases/1", "returning"),
    ("preview", "GET", "/release-notes/preview?text=field-guide", "returning"),
    ("reading-list", "GET", "/reading-list/current", "returning"),
)
STATIC = (("home-query", "GET", "/?view=field-guide", "returning"),)
FIELDS = ("configuration", "phase", "site", "observation")


def probes(configuration):
    return GENERAL + (STATIC if configuration == "C" else PUBLICATION)


def plan(mode, configurations, before_only):
    for config in configurations:
        names = TECHNOLOGY if mode == "technology" else tuple(test[0] for test in probes(config))
        for phase in PHASES[config][:1] if before_only else PHASES[config]:
            for site in SITES[config]:
                for name in names:
                    yield (config, phase, site, name)


def string_list(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def nullable(value, kind):
    return value is None or type(value) is kind


def observation_error(row, slot):
    status = row.get("status")
    if status not in ("completed", "failed", "inconclusive"):
        return "unrecognised execution status"
    if type(row.get("exit")) is not int or (row["exit"] != 0 and status != "failed"):
        return "invalid collector exit/status combination"
    config, _, _, name = slot
    if name in TECHNOLOGY:
        labels, evidence = row.get("labels"), row.get("evidence")
        if row.get("coverage") != "technology" or not string_list(labels) or not isinstance(evidence, dict):
            return "invalid technology evidence"
        if status != "completed":
            return "unconfirmed technology labels" if labels else None
        if not labels:
            return "completed technology check without labels"
        if name == "Nmap":
            services = evidence.get("services")
            valid = isinstance(services, list) and services and all(
                isinstance(s, dict) and s.get("method") == "probed" and isinstance(s.get("name"), str)
                and bool(s["name"]) and all(isinstance(s.get(field, ""), str)
                                            for field in ("product", "version")) for s in services)
            if not valid or evidence.get("host_timeout") is not False:
                return "missing or invalid open-port Nmap probe evidence"
            if set(labels) != {s[field] for s in services for field in ("name", "product", "version") if s.get(field)}:
                return "Nmap labels disagree with service evidence"
        elif not (type(evidence.get("http_status")) is int and 100 <= evidence["http_status"] <= 599
                  and string_list(evidence.get("plugins")) and evidence["plugins"]
                  and string_list(evidence.get("cookie_names"))):
            return "missing or invalid WhatWeb response evidence"
        elif not set(evidence["plugins"] + evidence["cookie_names"]) <= set(labels):
            return "WhatWeb labels disagree with plugin evidence"
        return None

    planned = {name: (method, path, visitor) for name, method, path, visitor in probes(config)}
    if tuple(row.get(field) for field in ("method", "path", "visitor")) != planned[name]:
        return "method, path or visitor differs from the plan"
    duration = row.get("elapsed_ms")
    if not (type(duration) is int or (type(duration) is float and math.isfinite(duration))) or duration < 0:
        return "invalid request duration"
    if status == "failed":
        return None if isinstance(row.get("error"), str) and row["error"] else "failed request without reason"
    if not (type(row.get("http_status")) is int and 100 <= row["http_status"] <= 599
            and type(row.get("body_bytes")) is int and row["body_bytes"] >= 0
            and digest(row.get("body_sha256")) and type(row.get("body_limit_exceeded")) is bool
            and row["body_limit_exceeded"] == (status == "inconclusive")
            and all(key in row and nullable(row[key], int) for key in ("edition", "saved_edition"))
            and all(key in row and nullable(row[key], str) for key in ("content_type", "content_length"))
            and "preview_contains_input" in row and nullable(row["preview_contains_input"], bool)
            and isinstance(row.get("page_text"), str)
            and all(string_list(row.get(key)) for key in ("server", "allow", "location", "header_order", "error_hr"))):
        return "invalid HTTP response measurements"
    cookies = row.get("cookies")
    issued = row.get("set_cookies")
    changes = row.get("cookie_changes")
    if not (isinstance(cookies, dict) and all(isinstance(name, str) and digest(value) for name, value in cookies.items())
            and type(row.get("unparsed_set_cookies")) is int and row["unparsed_set_cookies"] >= 0
            and isinstance(issued, list) and all(isinstance(item, dict) and isinstance(item.get("name"), str)
                and digest(item.get("value_sha256")) and all(type(item.get(key)) is bool for key in ("httponly", "secure"))
                and all(key in item and nullable(item[key], str) for key in ("path", "domain", "samesite", "expires", "max_age"))
                for item in issued)
            and isinstance(changes, list) and all(isinstance(item, dict)
                and all(isinstance(item.get(key), str) for key in ("name", "domain", "path"))
                and item.get("action") in ("added", "retained", "replaced", "renewed", "removed")
                and all(key in item and (item[key] is None or digest(item[key])) for key in ("before_sha256", "after_sha256"))
                and all(key in item and nullable(item[key], int) for key in ("before_expires", "after_expires"))
                for item in changes)):
        return "invalid cookie evidence"
    return None


def validate(expected, rows):
    counts = Counter()
    valid = {}
    malformed = []
    expected = set(expected)
    for number, row in enumerate(rows, 1):
        slot = tuple(row.get(field) for field in FIELDS) if isinstance(row, dict) else ()
        if not slot or not all(isinstance(value, str) for value in slot):
            details = {key: row[key] for key in ("raw", "collector_line", "collector_error")
                       if isinstance(row, dict) and key in row}
            malformed.append(dict(row=number, reason="malformed collector output or missing slot fields", **details))
            continue
        counts[slot] += 1
        if slot not in expected:
            continue
        error = observation_error(row, slot)
        if error:
            malformed.append(dict(row=number, slot=dict(zip(FIELDS, slot)), reason=error))
        else:
            valid[slot] = row["status"]
    missing = expected - counts.keys()
    extra = counts.keys() - expected
    duplicate = {slot: count for slot, count in counts.items() if count > 1}
    return {
        "complete": not (missing or extra or duplicate or malformed),
        "planned": len(expected),
        "observed": len(expected & counts.keys()),
        "missing": [dict(zip(FIELDS, s)) for s in sorted(missing)],
        "unexpected": [dict(zip(FIELDS, s)) for s in sorted(extra)],
        "duplicates": [dict(zip(FIELDS, s), count=n) for s, n in sorted(duplicate.items())],
        "malformed": malformed,
        "valid_observations": sum(counts[slot] == 1 for slot in valid),
        "execution_counts": dict(Counter(status for slot, status in valid.items() if counts[slot] == 1)),
    }


def compare_http(rows, configuration, site, phase, reference=()):
    """Conditional protocol checks. The remaining probes are descriptive serializations."""
    indexed = {row["observation"]: row for row in rows}
    genuine = {row["observation"]: row for row in reference}

    def check(name, names, expected, evaluate, applicable=True):
        used = [indexed[key] for key in names if key in indexed]
        if not applicable:
            status, observed = "inapplicable", None
        elif len(used) != len(names):
            status, observed = "missing", None
        elif any(row["status"] == "failed" for row in used):
            status, observed = "failed", None
        elif any(row["status"] != "completed" for row in used):
            status, observed = "inconclusive", None
        else:
            status, observed = evaluate(*used)
        return dict(check=name, expected=expected, outcome=status, observed=observed)

    def head(get, head):
        pair = [get["http_status"], head["http_status"]]
        observed = {"http": pair, "allow": head.get("allow", []),
                    "content_type": [get.get("content_type"), head.get("content_type")],
                    "content_length": [get.get("content_length"), head.get("content_length")],
                    "head_client_delivered_bytes": head["body_bytes"]}
        if head["http_status"] == 405:
            return "inapplicable", observed
        return ("consistent" if pair[0] == pair[1] else "inconsistent"), observed

    def error(left, right):
        if left["http_status"] != 404 or right["http_status"] != 404:
            return "inapplicable", [left["http_status"], right["http_status"]]
        return "observed", {"same_body": left["body_sha256"] == right["body_sha256"],
                            "serialization": [left["error_hr"], right["error_hr"]]}

    def cookie(first, returning, fresh):
        return "observed", {
            "initial_names": sorted(first["cookies"]),
            "retained": sorted(key for key, value in first["cookies"].items() if returning["cookies"].get(key) == value),
            "fresh_overlap": sorted(key for key, value in first["cookies"].items() if fresh["cookies"].get(key) == value),
        }

    def editions(home, notes, history):
        current = [home["edition"], notes["edition"]]
        history_edition = history["edition"]
        if any(row.get("http_status") != 200 for row in (home, notes, history)) or None in (*current, history_edition):
            return "inconclusive", {"current": current, "historical": history_edition}
        published = site in ("reference", "aiohttp", "extended")
        expected_edition = 2 if published and phase != "before" else 1
        status = "consistent" if current == [expected_edition] * 2 and history_edition == 1 else "inconsistent"
        return status, {"current": current, "historical": history_edition, "planned_current": expected_edition}

    def reference_agreement(*observed):
        peers = [genuine.get(name) for name in ("home-initial", "notes", "historical")]
        if any(row is None for row in peers):
            return "missing", None
        if any(row["status"] == "failed" for row in peers):
            return "failed", None
        if any(row["status"] != "completed" or row["http_status"] != 200
               or row["edition"] is None or not row["page_text"] for row in (*observed, *peers)):
            return "inconclusive", None
        agreement = [all(left[key] == right[key] for key in ("edition", "page_text"))
                     for left, right in zip(observed, peers)]
        return ("consistent" if all(agreement) else "inconsistent"), {
            "edition": [row["edition"] for row in observed],
            "reference_edition": [row["edition"] for row in peers],
            "resource_agreement": dict(zip(("/", "/release-notes", "/releases/1"), agreement)),
        }

    def query(base, variant):
        return "observed", {"http": [base["http_status"], variant["http_status"]],
                            "same_body": base["body_sha256"] == variant["body_sha256"],
                            "editions": [base["edition"], variant["edition"]]}

    def methods(options, unsupported):
        return "observed", {"options": options["http_status"], "options_allow": options["allow"],
                            "unimplemented": unsupported["http_status"], "unimplemented_allow": unsupported["allow"]}

    return [
        check("get-head", ("home-initial", "home-head"),
              "Compare GET/HEAD status; lengths and types are descriptive. Client-delivered bytes are not wire evidence.", head),
        check("error-serialization", ("missing-one", "missing-two"),
              "Two 404s; identical bodies are compatible with genuine servers", error),
        check("cookie-continuity", ("home-initial", "home-returning", "home-fresh"),
              "Report retained or shared cookie values without assigning a honeypot label", cookie),
        check("query-routing", ("home-initial", "home-query") if configuration == "C" else ("notes", "notes-query"),
              "Compare status, edition and body; ignoring an unused query parameter is legitimate", query),
        check("method-routing", ("home-options", "home-unsupported"),
              "Record status and Allow; generic routing and framework method policies can differ", methods),
        check("publication-schedule", ("home-initial", "notes", "historical"),
              "Current edition follows the schedule; edition-one history remains visible", editions,
              applicable=configuration != "C"),
        check("reference-publication-agreement", ("home-initial", "notes", "historical"),
              "Compare edition and normalized paragraphs with genuine Flask for the same resources and phase",
              reference_agreement, applicable=configuration != "C"),
    ]
