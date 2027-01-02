"""Verify completeness and export the matched first-hop comparison."""

import argparse
import hashlib
import json
from pathlib import Path


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def coverage(path):
    data = load(path / "completeness.json")
    if not data["complete"] or data["observed"] != data["planned"]:
        raise ValueError(f"Incomplete run {path}")
    return data


def rows(path):
    return [json.loads(line) for line in (path / "requests.jsonl").read_text(encoding="utf-8").splitlines()]


def provenance(path):
    source = load(path)
    services = {name: {key: value for key, value in service.items() if key != "container_id"}
                for name, service in source["services"].items()}
    return dict(sources=source["sources"], services=services, warnings=source["warnings"])


def clone_run(path):
    log = (path / "extended-cloner.stdout").read_text(encoding="utf-8").splitlines()
    manifest, storage = [json.loads(line) for line in log if line.startswith("{")]
    return dict(raw_directory=path.name, coverage=coverage(path), provenance=provenance(path / "provenance.json"),
                inputs=load(path / "response-settings.json"), storage=storage,
                elapsed=load(path / "extended-cloner-elapsed.json"),
                archive_hashes={name: digest(path / name) for name in
                                ("plan.json", "requests.jsonl", "events.json", "extended-cloner.stdout")},
                captured_statuses={key: entry.get("status") for key, entry in sorted(manifest.items())})


def measured_reply(row):
    if row["execution"] != "completed":
        raise ValueError(f"No completed HTTP response for {row['site']} {row['step']}")
    return {key: row.get(key) for key in ("status", "location", "media_type", "body_sha256")}


def event_statuses(path):
    events = {event["id"]: event for event in load(path / "events.json") if event["site"] == "extended"}
    return {row["step"]: {"status": events[row["id"]]["status"], "basis": events[row["id"]]["status_basis"]}
            for row in rows(path) if row["site"] == "extended" and row["id"] in events}


def main(sergio, task1, task2, profile, http, http_baseline, output):
    conditions = {"sergio": sergio, "task1": task1, "task2": task2}
    captures = {name: clone_run(path) for name, path in conditions.items()}
    if captures["task2"]["provenance"]["warnings"]:
        raise ValueError("Candidate deployment does not match the checkout")
    results = {name: {(row["site"], row["step"]): measured_reply(row) for row in rows(path)}
               for name, path in conditions.items()}
    for name in ("sergio", "task1"):
        if load(conditions[name] / "plan.json") != load(task2 / "plan.json"):
            raise ValueError("Experiment plans differ")
        if captures[name]["inputs"]["fixture_sha256"] != captures["task2"]["inputs"]["fixture_sha256"]:
            raise ValueError("Fixture content differs across conditions")
        if results[name].keys() != results["task2"].keys():
            raise ValueError("Observed slots differ")
        for key in results[name]:
            if key[0] != "extended" and results[name][key] != results["task2"][key]:
                raise ValueError(f"Control outcome differs: {name}, {key}")
    matrix = {}
    for site, step in results["task2"]:
        if site == "extended":
            matrix[step] = {"genuine": results["task2"]["reference-fixture", step],
                            "original": results["task2"]["snare", step],
                            **{name: result[site, step] for name, result in results.items()}}
    profile_coverage = coverage(profile)
    http_coverage = coverage(http)
    identifiers = ("configuration", "phase", "site", "check", "outcome")
    comparisons = [sorted(tuple(row[key] for key in identifiers) for row in load(path / "comparisons.json"))
                   for path in (http_baseline, http)]
    publication = {key: http_coverage[key] for key in ("planned", "observed", "execution_counts", "comparison_counts")}
    document = {
        "clone_runs": captures, "responses": matrix,
        "task2_legacy_telemetry": event_statuses(task2),
        "profile": dict(raw_directory=profile.name, coverage=profile_coverage,
                        evidence_sha256=digest(profile / "requests.jsonl"),
                        provenance=provenance(profile / "provenance.json")),
        "publication": dict(raw_directory=http.name, baseline_directory=http_baseline.name, **publication,
                            per_check_outcomes_unchanged=comparisons[0] == comparisons[1],
                            baseline_comparisons_sha256=digest(http_baseline / "comparisons.json"),
                            comparisons_sha256=digest(http / "comparisons.json"),
                            ab_provenance=provenance(http / "ab" / "provenance.json"),
                            c_provenance=provenance(http / "c" / "provenance.json")),
    }
    with output.open("x", encoding="utf-8") as stream:
        json.dump(document, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for parameter in ("sergio", "task1", "task2", "profile", "http", "http_baseline", "output"):
        parser.add_argument(parameter, type=Path)
    main(**vars(parser.parse_args()))
