"""Render one completed refresh experiment from the collected measurements."""

DEPLOYMENTS = {
    "fixed": "Fixed stock SNARE and TANNER",
    "reclone": "Periodically re-cloned stock SNARE and TANNER",
    "automatic": "Extended SNARE and TANNER with integrated refresh",
}


def display(value):
    if value is None:
        return "N/A"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def table(headers, rows):
    def line(cells):
        return "| " + " | ".join(display(cell) for cell in cells) + " |"

    return [line(headers), line(["---"] * len(headers)), *(line(row) for row in rows), ""]


def write_report(bundle, started, finished, summary):
    path = bundle / f"refresh-{started:%Y%m%dT%H%M%SZ}.md"
    lines = ["# Automatic refresh experiment", "",
             f"Started {started:%Y-%m-%d %H:%M:%S UTC}. Finished {finished:%Y-%m-%d %H:%M:%S UTC}.", "",
             "Each deployment ran once with a steady origin and once with a publication. "
             "Only the origin received the publication command. The first correct update required "
             "a complete four-page observation after the required origin page recovered.", "",
             "[Machine-readable run summary](summary.json)", "", "## Run comparison", ""]
    overview = []
    for condition, scenarios in summary.items():
        for scenario, data in scenarios.items():
            convergence = data["first_complete_s"]
            if scenario == "publication" and convergence is None:
                convergence = "Unobserved"
            overview.append((DEPLOYMENTS[condition], scenario, data["observed_seconds"], convergence,
                             data["post_recovery_convergence_s"], data["estimated_stack_cpu_seconds"],
                             data["peak_sampled_stack_mib"], data["origin_traffic_delta"].get("requests", 0),
                             data["origin_traffic_delta"].get("body_bytes", 0)))
    lines.extend(table(("Deployment", "Scenario", "Window (s)", "First update (s)", "From recovery (s)",
                        "Est. CPU (s)", "Peak MiB", "Origin requests", "Origin bytes"), overview))
    lines.extend(["Unobserved means the observer never verified the update within the publication window. "
                  "Steady runs have no update target. CPU time and peak memory are based on stack samples.", ""])

    for condition, scenarios in summary.items():
        lines.extend([f"## {DEPLOYMENTS[condition]}", ""])
        for scenario, data in scenarios.items():
            folder = f"{condition}/{scenario}"
            lines.extend([f"### {scenario.capitalize()} origin", "", "#### Visitor workflows", ""])
            rows = []
            for phase, checks in data["workflows_by_phase"].items():
                for check, counts in checks.items():
                    visitor, workflow = check.split("/", 1)
                    rows.append((phase, visitor, workflow, counts["passed"], counts["attempts"]))
            lines.extend(table(("Phase", "Visitor", "Workflow", "Passed", "Attempts"), rows))
            rows = [(phase, v["requests"], v["new_ids"]) for phase, v in data["returning_session_ids"].items()]
            lines.extend(table(("Phase", "Returning visitor requests", "New session IDs issued"), rows))
            lines.extend(["A preserved session receives one ID and no new ones afterwards.", ""])
            continuity = data["session_continuity"]
            if continuity is not None:
                lines.extend(table(("Session check", "Result"), [
                    ("Returning visitor kept identity", continuity["returning"]),
                    ("Independent visitor kept identity", continuity["independent"]),
                    ("Visitors had distinct identities", data["distinct_visitor_sessions"])]))

            lines.extend(["#### Visitor latency and availability", "",
                          "Latency covers successful visitor requests. Snapshot probes are excluded.", ""])
            rows = [(phase, v["requests"], v["successes"], v["http_errors"], v["transport_errors"],
                     v["median_success_ms"], v["p95_success_ms"])
                    for phase, v in data["visitor_latency_by_phase"].items()]
            lines.extend(table(("Phase", "Requests", "Successes", "HTTP errors", "Transport errors",
                                "Median (ms)", "p95 (ms)"), rows))

            lines.extend(["#### Snapshot and resource observations", ""])
            rows = [("Mixed homepage and notes rounds", data["mixed_home_notes_rounds"]),
                    ("Moving-page reads", data["moving_reads"]),
                    ("Mean stack CPU (%)", data["mean_stack_cpu_percent"]),
                    ("Stack resource samples", data["resource_samples"])]
            if scenario == "publication":
                rows.extend([("Origin recovery after publication (s)", data["origin_recovered_s"]),
                             ("Stale moving-page reads", data["stale_moving_reads"]),
                             ("Interrupted rounds with changed content", data["interrupted_rounds_with_content_change"]),
                             ("Origin 503s during interruption", data["interrupted_origin_503s"])])
            for code, count in sorted(data["origin_traffic_delta"].items()):
                if code.isdigit():
                    rows.append((f"Origin HTTP {code} responses", count))
            lines.extend(table(("Measurement", "Value"), rows))
            lines.extend(["A mixed round can span a valid release change because the reads are sequential.", ""])
            evidence = ("client.json", "requests.jsonl", "workflows.jsonl", "resources.jsonl",
                        "provenance.json", "deployment.log")
            lines.extend([" · ".join(f"[{name}]({folder}/{name})" for name in evidence), ""])
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
