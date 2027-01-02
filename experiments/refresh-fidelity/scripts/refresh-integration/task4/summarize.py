"""Verify planned slots, correlate live TANNER events and summarize performance."""

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
import statistics

from fixture import (BINARY, CAPTURED, HTML, LEFT, MISSING, OPTIONAL, PRIVATE, REDIRECT,
                     RIGHT, ROOT, SAVED, UNKNOWN, digest, representation)


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()]


def completeness(plan, rows):
    fields = ("id", "phase", "method", "target")
    def valid(row):
        return isinstance(row, dict) and all(isinstance(row.get(key), str) and row[key] for key in fields)
    expected = Counter(tuple(slot[key] for key in fields) for slot in plan if valid(slot))
    observed = Counter(tuple(row[key] for key in fields) for row in rows if valid(row))
    duplicate_ids = Counter(slot[0] for slot, count in observed.items() for _ in range(count))
    duplicates = [slot for slot in observed if duplicate_ids[slot[0]] > 1]
    expectations = {slot["id"]: slot for slot in plan if valid(slot)}
    planned_fields = ("expected_status", "versions", "tag_target")
    invalid = [row.get("id") if isinstance(row, dict) else None for row in rows if not valid(row)
               or type(row.get("completed")) is not bool
               or any(row.get(key) != expectations.get(row["id"], {}).get(key) for key in planned_fields)
               or not isinstance(row.get("latency_ms"), (float, int))
               or not math.isfinite(row["latency_ms"]) or row["latency_ms"] < 0
               or (row["completed"] and (type(row.get("status")) is not int or not 100 <= row["status"] <= 599
                   or type(row.get("bytes")) is not int or row["bytes"] < 0
                   or not isinstance(row.get("sha256"), str) or len(row["sha256"]) != 64
                   or any(char not in "0123456789abcdef" for char in row["sha256"])))]
    return dict(planned=len(plan), observed=len(rows), missing=list((expected - observed).elements()),
                unexpected=list((observed - expected).elements()), duplicates=duplicates, invalid=invalid,
                complete=bool(plan) and len(expectations) == len(plan) and expected == observed and not invalid and
                not duplicates)


def workload_issues(plan, rows, timeline, settings):
    duration = settings["seconds"]
    rates = settings["rates"]
    expected = (dict.fromkeys(("steady", "publication", "failure", "recovery"), rates[0])
                if settings["scenario"] == "background" else {f"rate-{rate}": rate for rate in rates})
    windows = [window for window in timeline if "offered_rps" in window]
    issues = []
    if Counter(window["phase"] for window in windows) != Counter(expected.keys()):
        issues.append("Measured windows do not match scheduled phases")
    for window in windows:
        rate = expected.get(window["phase"])
        if (rate != window["offered_rps"] or duration != window.get("duration_s")
                or type(window.get("end_ns")) is not int or type(window.get("start_ns")) is not int
                or window["end_ns"] <= window["start_ns"]):
            issues.append(f"Invalid timing window {window['phase']}")
    planned = Counter(slot["phase"] for slot in plan)
    if any(planned[phase] != rate * duration for phase, rate in expected.items()):
        issues.append("Planned request counts do not match scheduled rates and durations")
    for row in rows:
        if row["phase"] in expected:
            delay = row.get("queue_ms")
            if type(delay) not in (int, float) or not math.isfinite(delay) or delay < 0:
                issues.append(f"Invalid queue delay for {row['id']}")
    return issues


def quantify(values):
    if not values:
        return None
    values = sorted(values)
    def nearest(q):
        return values[max(0, math.ceil(len(values) * q) - 1)]
    return dict(n=len(values), median=statistics.median(values), minimum=values[0], maximum=values[-1],
                p95=nearest(.95) if len(values) >= 20 else None, p99=nearest(.99) if len(values) >= 100 else None)


def response_correct(row, size):
    if not row["completed"]:
        return False
    target = row["target"]
    if target == SAVED:
        return row["status"] == 200 and row.get("saved_edition") == 1
    expected_status = row.get("expected_status", 404 if target == MISSING else 200)
    if row["status"] != expected_status:
        return False
    if expected_status == 304:
        return (bool(row["condition"]) and row["bytes"] == 0 and row["headers"].get("etag") == row["condition"]
                and "content-length" not in row["headers"])
    if expected_status == 302:
        return row["bytes"] == 0 and row["headers"].get("location") == CAPTURED
    if row["method"] == "HEAD":
        return row["bytes"] == 0
    target = "/status_404" if target == MISSING else "/doc" if target == UNKNOWN else target
    return row["sha256"] in {digest(representation(target, version, size=size)[0])
                            for version in row.get("versions", [1])}


def memory_mib(value):
    # Docker uses binary units here and formats byte-sized values without "i".
    text = value.split("/", 1)[0].strip()
    for suffix, scale in (("GiB", 1024), ("MiB", 1), ("KiB", 1 / 1024), ("B", 1 / 1048576)):
        if text.endswith(suffix):
            return float(text[:-len(suffix)]) * scale
    raise ValueError(f"Unknown Docker memory unit: {value}")


def resources(samples, timeline, containers, offset=0):
    names = {entry["name"]: component for component, entry in containers.items()}
    phases = {}
    for phase in timeline:
        series = defaultdict(list)
        total = []
        for sample in samples:
            midpoint = (sample["start_ns"] + sample["end_ns"]) // 2 + offset
            if not phase["start_ns"] <= midpoint <= phase["end_ns"]:
                continue
            same_instant = {}
            for entry in sample.get("samples", []):
                if entry["Name"] in names:
                    same_instant[names[entry["Name"]]] = (float(entry["CPUPerc"].rstrip("%")),
                                                          memory_mib(entry["MemUsage"]))
            for name, result in same_instant.items():
                series[name].append(result)
            if {"sensor", "tanner", "tanner-redis"} <= same_instant.keys():
                total.append(tuple(sum(same_instant[name][column] for name in ("sensor", "tanner", "tanner-redis"))
                                   for column in (0, 1)))
        phases[phase["phase"]] = {component: dict(cpu_one_core_pct=quantify([cpu for cpu, _ in values]),
                                                  working_set_mib=quantify([memory for _, memory in values]))
                                  for component, values in dict(series, stack=total).items()}
    return phases


def traces(run):
    trace = [json.loads(line.split("TASK4_TRACE ", 1)[1]) for line in
             (run / "deployment.stdout").read_text(encoding="utf-8").splitlines() if "TASK4_TRACE " in line]
    origin_log = run / "origin.jsonl"
    origins = lines(origin_log) if origin_log.exists() else []
    requests = [row for row in origins if row["kind"] == "request"]
    elapsed = defaultdict(list)
    start = {}
    failed = Counter()
    for row in trace:
        operation = row["operation"]
        if row["phase"] == "start":
            start[operation] = row["utc_ns"]
        elif operation in start:
            duration = (row["utc_ns"] - start.pop(operation)) / 1e6
            if row["phase"] == "finish":
                elapsed[operation].append(duration)
            else:
                failed[(operation, row.get("error"))] += 1
    cycles = []
    active = None
    for row in trace:
        if row["operation"] == "poll":
            if row["phase"] == "start":
                active = row["utc_ns"]
            elif active is not None:
                calls = [item for item in origins if item["kind"] == "request"
                         and active <= item["received_ns"] <= row["utc_ns"]]
                cycles.append(dict(result=row["phase"], duration_ms=(row["utc_ns"] - active) / 1e6,
                                   requests=len(calls), bytes=sum(item["response_bytes"] for item in calls)))
                active = None
    preparation = []
    total = None
    for row in trace:
        if row["operation"] == "poll" and row["phase"] == "start":
            total = row["utc_ns"]
        elif row["operation"] == "persist" and row["phase"] == "start" and total is not None:
            preparation.append((row["utc_ns"] - total) / 1e6)
            total = None
    active_seconds = (requests[-1]["received_ns"] - requests[0]["received_ns"]) / 1e9 if len(requests) > 1 else None
    return dict(origin_requests=dict(Counter(str(record["status"]) for record in origins
                                            if record["kind"] == "request" and record["status"] is not None)),
                origin_transport_failures=sum(record["kind"] == "request" and record["status"] is None
                                              for record in origins),
                origin_bytes=sum(row["response_bytes"] for row in origins if row["kind"] == "request"),
                origin_active_seconds=active_seconds,
                origin_requests_per_active_second=len(requests) / active_seconds if active_seconds else None,
                origin_targets=sorted({row["target"] for row in origins if row["kind"] == "request"}),
                cycle_requests=quantify([row["requests"] for row in cycles if row["result"] == "finish"]),
                cycle_rows=cycles, timing_ms={operation: quantify(values) for operation, values in elapsed.items()},
                detection_and_preparation_ms=quantify(preparation),
                failures=[dict(operation=key[0], error=key[1], count=count) for key, count in failed.items()])


def events_for(run, rows):
    grouped = defaultdict(list)
    for event in lines(run / "tanner-events.stdout"):
        headers = {key.lower(): value for key, value in event.get("headers", {}).items()}
        key = headers.get("x-lab-id")
        if key:
            grouped[key].append(event)
    expected = {row["id"]: row for row in rows if row["completed"]}
    mismatches = []
    for key in expected.keys() & grouped.keys():
        row = expected[key]
        if any(event.get("path") != row["target"] or event.get("status") != row["status"] for event in grouped[key]):
            mismatches.append(key)
    report = dict(correlated=len(expected.keys() & grouped.keys()), missing=sorted(expected.keys() - grouped.keys()),
                  unexpected=sorted(grouped.keys() - expected.keys()), incorrect=sorted(mismatches),
                  duplicates={key: len(events) for key, events in grouped.items() if len(events) > 1})
    return report, grouped


def lifecycle(run, rows, audit, timing):
    report, events = events_for(run, rows)
    invalid = []
    states = {
        "1": ({}, {}, ()),
        "2": ({LEFT: 2}, {}, ()),
        "3": ({LEFT: 3, RIGHT: 2}, {}, ()),
        "4": ({LEFT: 3, RIGHT: 2}, {RIGHT: "es"}, ()),
        "5": ({LEFT: 3, RIGHT: 2}, {RIGHT: "es"}, (OPTIONAL,)),
        "10": ({LEFT: 3, RIGHT: 2}, {RIGHT: "es"}, ()),
        "11": ({LEFT: 3, RIGHT: 2, ROOT: 2, HTML: 2}, {RIGHT: "es"}, ()),
    }
    fixed_revisions = {"offline": "5", "required-503": "5", "incomplete": "5", "timeout": "5", "mixed": "5",
                       "warm-restart": "11"}
    terminal_revisions = {"initial": "1", "single": "2", "multi": "3", "metadata": "4", "absent": "5",
                          "recovery": "10", "publication": "11"}
    allowed_revisions = dict(initial={"1"}, single={"1", "2"}, multi={"2", "3"}, metadata={"3", "4"},
                             absent={"4", "5"}, recovery={"5", "10"}, publication={"10", "11"})
    generations = defaultdict(set)
    revision_times = {}
    stable_tags = defaultdict(set)
    activated_targets = defaultdict(set)
    for row in rows:
        if not row["completed"] or not events[row["id"]]:
            invalid.append(row["id"])
            continue
        event = events[row["id"]][0]
        detection = event.get("response_msg", {}).get("response", {}).get("message", {}).get("detection", {})
        revision = event.get("origin_revision")
        edition = 2 if revision == "11" else 1
        if (revision not in states or event.get("publication_edition") != edition or not event.get("snapshot_generation")
                or not event.get("event_id") or detection.get("name") != "snapshot" or row["phase"] in fixed_revisions
                and revision != fixed_revisions[row["phase"]]
                or row["phase"] in allowed_revisions and revision not in allowed_revisions[row["phase"]]):
            invalid.append(row["id"])
            continue
        generations[revision].add(event["snapshot_generation"])
        target = row["target"]
        versions, languages, absent = states[revision]
        status = 200
        expected = target
        if target in absent or target == MISSING:
            status, expected = 404, "/status_404"
        elif target == UNKNOWN:
            expected = "/doc"
        elif target == REDIRECT:
            status = 302
        if row["condition"] and (row["phase"] == "final" or row["id"] in ("check-5", "check-6")):
            status = 304
        body, fields = representation(expected, versions.get(target, 1), languages.get(target, "en"))
        row_headers = row["headers"]
        if status in (304, 302) or row["method"] == "HEAD":
            body = b""
        correct = row["status"] == status
        if target == SAVED:
            saved = 1 if row["id"] not in ("offline-session-2", "final-2") else None
            correct &= row.get("saved_edition") == saved and row_headers["cache-control"] == "no-store"
        else:
            correct &= row["sha256"] == digest(body)
        if target in (LEFT, RIGHT, OPTIONAL, ROOT):
            correct &= event.get("refresh_resource") == target and not row["cookie"]
            if status == 200:
                tag = row_headers.get("etag")
                correct &= bool(tag) and row_headers.get("cache-control") == "no-cache"
                correct &= row_headers.get("content-type") == fields["Content-Type"]
                correct &= row_headers.get("content-language") == fields["Content-Language"]
                stable_tags[(target, row["sha256"], fields["Content-Language"])].add(tag)
            elif status == 304:
                correct &= not row_headers.get("content-length") and row_headers.get("etag") == row["condition"]
            elif target in absent:
                correct &= row_headers.get("cache-control") == "no-store"
        if target == PRIVATE:
            correct &= not row["cookie"] and not row_headers.get("etag") and "no-store" in row_headers["cache-control"]
        if target == REDIRECT:
            correct &= row_headers.get("location") == CAPTURED
        if not correct:
            invalid.append(row["id"])
        if terminal_revisions.get(row["phase"]) == revision:
            revision_times.setdefault(row["phase"], []).append(row["end_ns"])
            activated_targets[row["phase"]].add(row["target"])
    origin = lines(run / "origin.jsonl")
    controls = {str(record["revision"]): record for record in origin if record["kind"] == "control"
                and record["failure"] is None and record["listening"]}
    for record in origin:
        if record["kind"] == "request" and record["condition"]:
            previous = [item for item in origin if item["kind"] == "request" and item["status"] == 200
                        and not item["failure"] and item["target"] == record["target"]
                        and item["received_ns"] < record["received_ns"]]
            if not any(item["etag"] == record["condition"] for item in previous):
                invalid.append("cross-target-origin-validator-" + str(record["received_ns"]))
    convergence = {phase: (min(times) - controls[terminal_revisions[phase]]["time_ns"]) / 1e6
                   for phase, times in revision_times.items() if terminal_revisions[phase] in controls}
    expected_targets = set(load(run / "fixture/workload.json")["resources"])
    markers = lines(run / "lifecycle.jsonl")
    boundaries = [(row["phase"], row["time_ns"]) for row in markers if row["kind"] == "start"]
    windows = {phase: (start, end) for (phase, start), (_, end) in zip(boundaries, boundaries[1:])}
    trace_rows = [json.loads(line.split("TASK4_TRACE ", 1)[1]) for line in
                  (run / "deployment.stdout").read_text(encoding="utf-8").splitlines() if "TASK4_TRACE " in line]
    milestones = {}
    affected = {"single": {LEFT}, "multi": {LEFT, RIGHT}, "metadata": {RIGHT}, "absent": {OPTIONAL},
                "recovery": {OPTIONAL}, "publication": {ROOT}}
    for phase in convergence:
        revision = terminal_revisions[phase]
        start = controls[revision]["time_ns"]
        wire = [row["end_ns"] for row in rows if row["phase"] == phase and row["target"] in affected[phase]
                and events[row["id"]] and events[row["id"]][0].get("origin_revision") == revision]
        if not wire:
            continue
        first = min(wire)
        detected = [item["received_ns"] for item in origin if item["kind"] == "request"
                    and item["revision"] == revision and start <= item["received_ns"] <= first]
        trace = [item for item in trace_rows if start <= item["utc_ns"] <= first]
        activated = [item["utc_ns"] for item in trace if item["operation"] == "activate"
                     and item["phase"] == "finish" and item["generation"] in generations[revision]]
        if not detected or not activated:
            continue
        activation = min(activated)
        persists = {point: [item["utc_ns"] for item in trace if item["operation"] == "persist"
                            and item["phase"] == point and item["utc_ns"] <= activation]
                    for point in ("start", "finish")}
        if not persists["start"] or not persists["finish"]:
            continue
        poll_starts = [item["utc_ns"] for item in trace_rows if item["operation"] == "poll"
                       and item["phase"] == "start" and item["utc_ns"] <= max(persists["start"])]
        successful_poll = max(poll_starts, default=start)
        detected_success = min((value for value in detected if value >= successful_poll), default=None)
        milestones[phase] = {point: (value - start) / 1e6 for point, value in {
            "first_origin_request": min(detected), "preparation_complete": max(persists["start"]),
            "persistence_complete": max(persists["finish"]), "activated": activation, "correct_wire_response": first,
            "first_origin_request_in_successful_poll": detected_success,
        }.items() if value is not None}
    exercised = {}
    for phase, failure, error in (("required-503", "503", "ValueError"),
                                  ("incomplete", "incomplete", "ClientPayloadError"),
                                  ("timeout", "timeout", "TimeoutError"), ("mixed", "mixed", "ValueError")):
        start, end = windows[phase]
        exercised[phase] = (any(item["kind"] == "request" and item["target"] == RIGHT and
                                item["failure"] == failure and start <= item["received_ns"] < end for item in origin)
                            and any(item["operation"] == "poll" and item["phase"] == "failed"
                                    and item.get("error") == error and start <= item["utc_ns"] < end
                                    for item in trace_rows))
    exercised["offline"] = any(row["kind"] == "connection-failed" and row["phase"] == "offline" for row in markers)
    reverse_tags = defaultdict(set)
    for (target, body, language), tags in stable_tags.items():
        for tag in tags:
            reverse_tags[tag].add((body, language))
    order = [next(iter(generations[key])) for key in states if generations[key]]
    complete = (audit["complete"] and not invalid and not report["missing"] and not report["unexpected"]
                and not report["incorrect"] and terminal_revisions.keys() <= revision_times.keys()
                and set(timing["origin_targets"]) == expected_targets
                and all(targets >= {ROOT, LEFT, RIGHT, OPTIONAL} for targets in activated_targets.values())
                and all(len(tags) == 1 for tags in stable_tags.values())
                and all(len(values) == 1 for values in reverse_tags.values())
                and all(len(values) == 1 for values in generations.values())
                and order == sorted(set(order)) and all(exercised.values()))
    representatives = {}
    for row in rows:
        if row["phase"] in terminal_revisions or row["phase"] in fixed_revisions or row["phase"] == "check":
            if not row["completed"] or not events[row["id"]]:
                continue
            event = events[row["id"]][0]
            key = row["id"] if row["phase"] == "check" else row["target"]
            representatives.setdefault(row["phase"], {})[key] = {
                "status": row["status"], "method": row["method"], "target": row["target"], "sha256": row["sha256"],
                "condition": row["condition"], "effective_etag": row["headers"].get("etag"),
                "language": row["headers"].get("content-language"), "cache_control": row["headers"].get("cache-control"),
                **{field: event.get(field) for field in ("snapshot_generation", "publication_edition",
                                                         "origin_revision", "refresh_resource")},
            }
    return dict(complete=complete, completeness=audit, telemetry=report, invalid_http=invalid,
                origin_revision_generations={key: sorted(values) for key, values in sorted(generations.items())},
                convergence_ms=convergence, milestones_ms=milestones,
                response_latency_ms={phase: quantify([row["latency_ms"] for row in rows if row["phase"] == phase])
                                     for phase in sorted({row["phase"] for row in rows})},
                stable_representation_count=len(stable_tags), exercised_faults=exercised,
                representative_responses=representatives)


def collect(run):
    settings = load(run / "settings.json")
    record = {key: settings[key] for key in ("project", "cell", "mode", "scenario", "repeat", "scale", "size",
                                              "status", "config_sha256", "fixture", "containers",
                                              "rates", "seconds", "idle", "concurrency") if key in settings}
    if record["project"] != run.name:
        raise ValueError(f"Project metadata does not match the archive directory {run.name}")
    if settings["status"] != "collected":
        if (run / "plan.json").exists() and (run / "http.jsonl").exists():
            record["completeness"] = completeness(load(run / "plan.json"), lines(run / "http.jsonl"))
        return dict(record, complete=False, reason=settings["phase"])
    plan = load(run / "plan.json")
    rows = lines(run / "http.jsonl")
    audit = completeness(plan, rows)
    if not audit["complete"]:
        return dict(record, complete=False, reason="Invalid HTTP observation coverage", completeness=audit)
    timeline = load(run / "timeline.json")
    outbox = load(run / "client-end.json")
    if (outbox.get("planned") != len(plan) or type(outbox.get("pending")) is not int or outbox["pending"] != 0):
        return dict(record, complete=False, reason="Client finalisation or delivery incomplete", completeness=audit)
    if settings["scenario"] not in ("lifecycle", "sessions"):
        issues = workload_issues(plan, rows, timeline, settings)
        if issues:
            return dict(record, complete=False, reason="Invalid workload timing coverage", completeness=audit,
                        workload_issues=issues)
    stats_rows = lines(run / "stats.jsonl")
    timing = traces(run)
    offset = settings.get("clock", {}).get("vm_minus_host_ns", 0)
    record.update(completeness=audit, resources=resources(stats_rows, timeline, settings["containers"], offset),
                  resource_samples=len(stats_rows), failed_resource_samples=sum("failure" in item for item in stats_rows),
                  edges=timing, storage={phase: load(run / ("storage-" + phase + ".stdout"))
                                         for phase in ("before", "after")})
    if settings["scenario"] == "lifecycle":
        live = lifecycle(run, rows, audit, timing)
        return dict(record, complete=live["complete"], live=live)
    if settings["scenario"] == "sessions":
        event_report, events = events_for(run, rows)
        results = {row["id"]: row.get("saved_edition") for row in rows if row["target"] == SAVED}
        expected = {"session-0": 1, "session-1": 1, "session-18": 2, "session-19": 1,
                    "session-20": 2, "session-21": None}
        alice = events["session-0"][0]["profile_visitor"] if events["session-0"] else None
        bob = events["session-1"][0]["profile_visitor"] if events["session-1"] else None
        fresh = events["session-21"][0]["profile_visitor"] if events["session-21"] else None
        identities = {"session-18": bob, "session-19": alice, "session-20": bob}
        complete = (audit["complete"] and results == expected and all((alice, bob, fresh))
                    and len({alice, bob, fresh}) == 3
                    and not event_report["missing"] and not event_report["unexpected"] and not event_report["incorrect"]
                    and all(events[key][0]["profile_visitor"] == value for key, value in identities.items()))
        return dict(record, complete=bool(complete), telemetry=event_report, saved_editions=results)
    phases = {}
    for window in timeline:
        if "offered_rps" not in window:
            continue
        phase = window["phase"]
        subset = [row for row in rows if row["phase"] == phase]
        intervals = (window["end_ns"] - window["start_ns"]) / 1e9
        elapsed = max(window["duration_s"], intervals)
        expected = window["offered_rps"] * window["duration_s"]
        passed = [row for row in subset if response_correct(row, settings["size"])]
        completed = [row for row in subset if row["completed"]]
        distribution = {str(code): quantify([row["latency_ms"] for row in completed if row["status"] == code])
                        for code in sorted({row["status"] for row in completed})}
        phases[phase] = dict(planned=expected, observed=len(subset), correct=len(passed), completed=len(completed),
                             offered_rps=window["offered_rps"], achieved_rps=len(completed) / elapsed,
                             correct_rps=len(passed) / elapsed, measured_s=elapsed,
                             unexpected_http=len(completed) - len(passed),
                             timeouts=sum(row.get("failure") in ("TimeoutError", "ServerTimeoutError") for row in subset),
                             transport_or_invalid=Counter(row["failure"] for row in subset if not row["completed"]
                                                          and "Timeout" not in row["failure"]),
                             latency_all_ms=quantify([row["latency_ms"] for row in subset]),
                             scheduled_completion_ms=quantify([row["queue_ms"] + row["latency_ms"] for row in subset]),
                             latency_http_ms=distribution, queue_ms=quantify([row["queue_ms"] for row in subset]))
    warmup = [row for row in rows if row["phase"].startswith("warmup-")]
    coupled = {}
    telemetry = None
    if settings["scenario"] in ("background", "conditional"):
        telemetry, _ = events_for(run, rows)
        coupled["telemetry_correlated"] = not (telemetry["missing"] or telemetry["incorrect"] or telemetry["unexpected"])
    if settings["scenario"] == "background":
        for phase, version in (("publication", 2), ("recovery", 3)):
            coupled[phase + "_converged"] = all(any(row["phase"] == phase and row["target"] == target
                                                   and row.get("sha256") == digest(representation(target, version)[0])
                                                   for row in rows) for target in (ROOT, HTML))
        coupled["required_503"] = bool(timing["origin_requests"].get("503")) and any(
            failure["operation"] == "poll" and failure["error"] == "ValueError" for failure in timing["failures"])
    return dict(record, complete=audit["complete"] and bool(phases) and all(coupled.values()), workload=phases,
                warmup=dict(observed=len(warmup), correct=sum(response_correct(row, settings["size"]) for row in warmup)),
                capability_checks=coupled, telemetry=telemetry,
                outbox_pending=outbox["pending"])


def series_projects(plan, reports, indexed):
    unique = Counter(report.get("project") for report in reports)
    projects = []
    for expected, report in zip(plan, reports):
        project = report.get("project")
        run = indexed.get(project, {})
        if (unique[project] == 1 and report.get("collected") and report.get("plan") == expected
                and run.get("complete") and all(run.get(key) == value for key, value in expected.items())):
            projects.append(project)
    return projects


def summarize(root, performance_series=None):
    runs = [collect(run) for run in sorted(root.glob("task4-*")) if (run / "settings.json").is_file()]
    indexed = {run["project"]: run for run in runs}
    available = sorted(root.glob("performance-series-*"))
    if performance_series is None and len(available) > 1:
        raise ValueError("Select the performance series explicitly before comparing repetitions")
    selected = root / performance_series if performance_series else next(iter(available), None)
    if selected is not None and selected not in available:
        raise ValueError("The selected performance series does not exist")
    projects = set()
    if selected is not None and (selected / "progress.json").exists():
        plan = load(selected / "plan.json")
        projects.update(series_projects(plan, load(selected / "progress.json"), indexed))
    performance = [run for run in runs if run["project"] in projects and run["complete"]]
    groups = defaultdict(list)
    for run in performance:
        if run["mode"] == "static" and run["repeat"] and run["complete"]:
            for phase, row in run["workload"].items():
                groups[(run["cell"], phase)].append((run, row))
    comparison = {}
    for (cell, phase), series in sorted(groups.items()):
        measurements = [row for _, row in series]
        stack = [run["resources"].get(phase, {}).get("stack", {}) for run, _ in series]
        comparison.setdefault(cell, {})[phase] = {
            "repetitions": len(series),
            "latency_medians_ms": quantify([r["latency_all_ms"]["median"] for r in measurements]),
            "latency_p95_ms": quantify([r["latency_all_ms"]["p95"] for r in measurements if r["latency_all_ms"]["p95"]]),
            "latency_p99_ms": quantify([r["latency_all_ms"]["p99"] for r in measurements if r["latency_all_ms"]["p99"]]),
            "correct_rps": quantify([r["correct_rps"] for r in measurements]),
            "achieved_rps": quantify([r["achieved_rps"] for r in measurements]),
            "offered_rps": measurements[0]["offered_rps"],
            "requests": sum(r["planned"] for r in measurements),
            "incorrect_http": sum(r["unexpected_http"] for r in measurements),
            "timeouts": sum(r["timeouts"] for r in measurements),
            "transport_or_invalid": sum(sum(r["transport_or_invalid"].values()) for r in measurements),
            "stack_cpu_one_core_pct": quantify([row["cpu_one_core_pct"]["median"] for row in stack
                                                if row.get("cpu_one_core_pct")]),
            "stack_working_set_mib": quantify([row["working_set_mib"]["median"] for row in stack
                                               if row.get("working_set_mib")]),
        }
    for cell, phases in comparison.items():
        if cell == "A":
            continue
        for phase, current in phases.items():
            baseline = comparison.get("A", {}).get(phase)
            if baseline:
                differences = {}
                for metric in ("latency_medians_ms", "correct_rps", "stack_cpu_one_core_pct", "stack_working_set_mib"):
                    if baseline.get(metric) and current.get(metric):
                        original, new = baseline[metric]["median"], current[metric]["median"]
                        differences[metric] = {"absolute": new - original,
                                               "relative_pct": (new - original) * 100 / original if original else None}
                current["difference_vs_a"] = differences
    series_audits = {}
    for series in sorted(root.glob("*-series-*")):
        plan = load(series / "plan.json")
        reports = load(series / "progress.json") if (series / "progress.json").exists() else []
        valid = series_projects(plan, reports, indexed)
        series_audits[series.name] = dict(planned=len(plan), attempted=len(reports), valid=len(valid),
                                         missing=max(0, len(plan) - len(reports)),
                                         incomplete=[dict(project=item.get("project"), plan=item["plan"],
                                                          collected=item.get("collected", False))
                                                     for item in reports if item.get("project") not in valid])
    paired = defaultdict(list)
    baselines = {(run["repeat"], phase): row for run in performance if run["mode"] == "static" and run["complete"]
                 and run["repeat"] and run["cell"] == "A" for phase, row in run["workload"].items()}
    for run in performance:
        if run["mode"] != "static" or not run["complete"] or not run["repeat"] or run["cell"] == "A":
            continue
        for phase, row in run["workload"].items():
            baseline = baselines.get((run["repeat"], phase))
            if baseline:
                paired[(run["cell"], phase)].append(dict(
                    repeat=run["repeat"], latency_ms=row["latency_all_ms"]["median"] - baseline["latency_all_ms"]["median"],
                    correct_rps=row["correct_rps"] - baseline["correct_rps"]))
    return dict(runs=runs, series=series_audits, performance_comparison=comparison,
                performance_projects=[run["project"] for run in performance],
                paired_differences=[dict(cell=cell, phase=phase, observations=measurements,
                                         median_latency_ms=statistics.median(item["latency_ms"] for item in measurements),
                                         median_correct_rps=statistics.median(item["correct_rps"] for item in measurements))
                                    for (cell, phase), measurements in sorted(paired.items())],
                unsupported={"A": ["refresh", "exact query replay", "conditional replay"],
                             "B": ["refresh"], "C": ["query refresh", "conditional replay"],
                             "D": []})


def enrich(root, evidence):
    evidence["host"] = load(root / "host-hardware.json")
    evidence["historical_regression"] = load(root / "historical-comparison.json")
    logs = root / "regressions"
    plan = load(logs / "plan.json")
    results = load(logs / "progress.json")
    expected = Counter(item["name"] for item in plan)
    if expected != Counter(item["name"] for item in results) or any(row["exit"] for row in results):
        raise ValueError("Historical test or regression command failed or did not run")
    suites = {}
    for row in results:
        name = row["name"]
        log = (logs / (name + ".stderr")).read_text(encoding="utf-8")
        count = re.findall(r"^Ran (\d+) tests? ", log, re.M)
        skipped = re.findall(r"^OK \(skipped=(\d+)\)", log, re.M)
        if count:
            suites[name] = dict(total=int(count[-1]), skipped=int(skipped[-1]) if skipped else 0)
    evidence["regression_test_counts"] = suites
    # aiohttp's launcher prints its startup banner on the same stream.
    records = [json.loads(line) for line in (logs / "offline-supplement.stdout").read_text(
        encoding="utf-8-sig").splitlines() if line.startswith("{")]
    if len(records) != 1:
        raise ValueError("Expected one structured result from the offline audit")
    supplemental = records[0]
    if not supplemental["complete"] or not supplemental["origin_unreachable"] or (
            supplemental["observed"] != len(supplemental["plan"])):
        raise ValueError("The supplemental offline path and expiration checks did not complete")
    evidence["offline_supplement"] = supplemental
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--with-regressions", action="store_true")
    parser.add_argument("--performance-series")
    args = parser.parse_args()
    evidence = summarize(args.runs, args.performance_series)
    if args.with_regressions:
        enrich(args.runs, evidence)
    args.output.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
