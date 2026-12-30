"""Plan coverage independently of collected responses and report descriptive observations."""
from collections import Counter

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


def validate(expected, rows):
    counts = Counter(tuple(row[field] for field in FIELDS) for row in rows)
    expected = set(expected)
    missing = expected - counts.keys()
    extra = counts.keys() - expected
    duplicate = {slot: count for slot, count in counts.items() if count > 1}
    return {
        "complete": not (missing or extra or duplicate),
        "planned": len(expected),
        "observed": len(expected & counts.keys()),
        "missing": [dict(zip(FIELDS, s)) for s in sorted(missing)],
        "unexpected": [dict(zip(FIELDS, s)) for s in sorted(extra)],
        "duplicates": [dict(zip(FIELDS, s), count=n) for s, n in sorted(duplicate.items())],
        "execution_counts": dict(Counter(row["status"] for row in rows)),
    }


def compare_http(rows, configuration, site, phase):
    """Conditional protocol checks. The remaining probes are descriptive serializations."""
    indexed = {row["observation"]: row for row in rows}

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
        if head["http_status"] == 405:
            return "inapplicable", {"http": pair, "allow": head.get("allow", [])}
        outcome = "consistent" if get["http_status"] == head["http_status"] and head["body_bytes"] == 0 else "inconsistent"
        return outcome, {"http": pair, "head_body_bytes": head["body_bytes"]}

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
        if None in (*current, history_edition):
            return "inconclusive", {"current": current, "historical": history_edition}
        published = site in ("reference", "aiohttp", "extended")
        expected_edition = 2 if published and phase != "before" else 1
        status = "consistent" if current == [expected_edition] * 2 and history_edition == 1 else "inconsistent"
        return status, {"current": current, "historical": history_edition, "planned_current": expected_edition}

    def query(base, variant):
        return "observed", {"http": [base["http_status"], variant["http_status"]],
                            "same_body": base["body_sha256"] == variant["body_sha256"],
                            "editions": [base["edition"], variant["edition"]]}

    def methods(options, unsupported):
        return "observed", {"options": options["http_status"], "options_allow": options["allow"],
                            "unimplemented": unsupported["http_status"], "unimplemented_allow": unsupported["allow"]}

    return [
        check("get-head", ("home-initial", "home-head"),
              "Comparable GET/HEAD status, with no HEAD body; HEAD rejection may be legitimate", head),
        check("error-serialization", ("missing-one", "missing-two"),
              "Two 404s; identical bodies are compatible with genuine servers", error),
        check("cookie-continuity", ("home-initial", "home-returning", "home-fresh"),
              "Report retained or shared cookie values without assigning a honeypot label", cookie),
        check("query-routing", ("home-initial", "home-query") if configuration == "C" else ("notes", "notes-query"),
              "Compare status, edition and body; ignoring an unused query parameter is legitimate", query),
        check("method-routing", ("home-options", "home-unsupported"),
              "Record status and Allow; generic routing and framework method policies can differ", methods),
        check("publication-editions", ("home-initial", "notes", "historical"),
              "Current edition follows the schedule; edition-one history remains visible", editions,
              applicable=configuration != "C"),
    ]
