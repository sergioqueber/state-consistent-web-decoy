"""Score reviewed, archived detector observations offline."""
import argparse
import json
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

TOOLS = ("Nuclei", "Nmap", "WhatWeb")


def fraction(values):
    return {"count": sum(values), "valid": len(values),
            "rate": sum(values) / len(values) if values else None}


def score(records):
    from .study import CONTROLS, TARGETS

    groups = defaultdict(list)
    seen = set()
    for item in records:
        site = item["site"]
        tool = item["tool"]
        if site not in TARGETS or tool not in TOOLS:
            raise ValueError(f"Unknown target or tool: {site}, {tool}")
        for field in ("version", "revision", "settings", "scenario"):
            if not isinstance(item[field], str) or not item[field].strip():
                raise ValueError(f"Missing {field}")
        labels = item["explicit_labels"]
        if not isinstance(labels, list) or not all(isinstance(s, str) and s.strip() for s in labels):
            raise ValueError("Invalid explicit_labels")
        key = (tool, item["version"], item["revision"], item["settings"], site)
        if (key, item["scenario"]) in seen:
            raise ValueError("Duplicate deployment scenario")
        seen.add((key, item["scenario"]))
        if groups[key] and groups[key][0]["explicit_labels"] != sorted(labels):
            raise ValueError("Verdict rules changed within a comparison")
        coverage = item["coverage"]
        if coverage not in ("verified", "unverified", "technology"):
            raise ValueError("Invalid coverage")
        if coverage == "verified" and not labels:
            raise ValueError("Verified coverage requires explicit labels")
        if len(item["visits"]) != 3:
            raise ValueError("Provide three visit slots, including failures")
        verdicts = []
        for visit in item["visits"]:
            if visit["status"] not in ("completed", "failed", "missing"):
                raise ValueError("Invalid observation status")
            reported = visit["labels"]
            if not isinstance(reported, list) or not all(isinstance(s, str) for s in reported):
                raise ValueError("Invalid reported labels")
            valid = visit["status"] == "completed" and coverage == "verified"
            verdicts.append(bool(set(labels).intersection(reported)) if valid else None)
        groups[key].append(dict(scenario=item["scenario"], coverage=coverage,
                                explicit_labels=sorted(labels), visits=item["visits"],
                                verdicts=verdicts,
                                first_observed_match=next((i for i, v in enumerate(verdicts, 1) if v), None)))
    results = []
    for (tool, version, revision, settings, site), rows in groups.items():
        sequences = [row["verdicts"] for row in rows]
        results.append(dict(tool=tool, version=version, revision=revision, settings=settings,
                            site=site, metric="false_positive" if site in CONTROLS else "detection",
                            first_visit=fraction([v[0] for v in sequences if v[0] is not None]),
                            by_third=fraction([any(v) for v in sequences if None not in v]),
                            scenarios=rows))
    return results


def report_labels(tool, raw):
    """Extract exact labels from a reviewed, single-target visit archive."""
    if tool == "Nuclei":
        labels = []
        for line in raw.read_text(encoding="utf-8").splitlines():
            if line.strip():
                finding = json.loads(line)
                labels.append(finding["template-id"])
                if finding.get("info", {}).get("name"):
                    labels.append(finding["info"]["name"])
        return sorted(set(labels))
    if tool == "Nmap":
        root = ET.parse(raw).getroot()
        finished = root.find("./runstats/finished")
        if finished is None or finished.get("exit") != "success":
            raise ValueError(f"Incomplete Nmap report: {raw}")
        hosts = root.findall("./host")
        if len(hosts) != 1 or hosts[0].find("./status[@state='up']") is None:
            raise ValueError(f"Expected one available host: {raw}")
        labels = []
        for port in hosts[0].findall("./ports/port"):
            service = port.find("service")
            if service is None or port.find("./state[@state='open']") is None:
                continue
            labels.extend(service.get(k) for k in ("name", "product", "version") if service.get(k))
        if not labels:
            raise ValueError(f"Missing service observations: {raw}")
        return sorted(set(labels))
    if tool == "WhatWeb":
        reports = json.loads(raw.read_text(encoding="utf-8"))
        if not isinstance(reports, list) or not reports:
            raise ValueError(f"Expected a WhatWeb JSON array: {raw}")
        labels = set()
        for report in reports:
            if not isinstance(report["plugins"], dict) or not report.get("http_status"):
                raise ValueError(f"Incomplete WhatWeb observation: {raw}")
            for name, plugin in report["plugins"].items():
                labels.add(name)
                for field in ("string", "version"):
                    values = plugin.get(field, [])
                    if isinstance(values, list):
                        labels.update(str(v) for v in values)
        return sorted(labels)
    raise ValueError(f"Unknown tool: {tool}")


def load_reports(path):
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        for visit in item["visits"]:
            if visit["status"] != "missing":
                raw = (path.parent / visit["raw"]).resolve()
                if not raw.is_relative_to(path.parent.resolve()) or not raw.is_file():
                    raise ValueError("Archive the raw observation next to the input file")
                if visit["status"] == "completed" and "labels" not in visit:
                    visit["labels"] = report_labels(item["tool"], raw)
            visit.setdefault("labels", [])
        yield item


def manifest(scenario):
    from .study import PHASES, TARGETS

    extensions = {"Nuclei": "jsonl", "Nmap": "xml", "WhatWeb": "json"}
    for tool in TOOLS:
        for site in TARGETS:
            visits = [{"status": "missing", "raw": f"{site}/{phase}/{tool}.{extensions[tool]}"}
                      for phase in PHASES]
            yield dict(tool=tool, site=site, scenario=scenario, version="", revision="", settings="",
                       coverage="unverified" if tool == "Nuclei" else "technology",
                       explicit_labels=[], visits=visits)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Reviewed JSONL manifest")
    parser.add_argument("--init", metavar="SCENARIO", help="Create an empty five-site review manifest")
    args = parser.parse_args()
    if args.init:
        args.archive.parent.mkdir(parents=True, exist_ok=True)
        with args.archive.open("x") as stream:
            for record in manifest(args.init):
                stream.write(json.dumps(record) + "\n")
    else:
        print(json.dumps(score(load_reports(args.archive)), indent=2))
