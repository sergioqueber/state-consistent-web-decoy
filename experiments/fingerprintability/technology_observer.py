"""Run one local service observation and interpret it as technology evidence only."""
import json
import re
import xml.etree.ElementTree as ET

from fingerprint_runner import archive, docker, run_detector
from lab.verdicts import report_labels

IMAGE = "fingerprint-technology:7.93-0.5.5"
VERSIONS = {"nmap": "7.93+dfsg1-1", "whatweb": "0.5.5-1"}
ERROR = re.compile(r"connection refused|connection reset|timed? out|timeout|unable to resolve|"
                   r"could not resolve|getaddrinfo|network is unreachable|no route to host", re.I)


def classify(tool, raw, stderr, code):
    if code or ERROR.search(stderr):
        return "failed", []
    try:
        if tool == "Nmap":
            root = ET.parse(raw).getroot()
            if root.find("./runstats/finished[@exit='error']") is not None or any(
                host.get("timedout") == "true" for host in root.findall("host")
            ):
                return "failed", []
            if root.find(".//service[@method='probed']") is None:
                return "inconclusive", []
        else:
            reports = json.loads(raw.read_text(encoding="utf-8"))
            if isinstance(reports, list) and any(isinstance(report, dict) and report.get("error")
                                                 for report in reports):
                return "failed", []
        labels = report_labels(tool, raw)
        return ("completed" if labels else "inconclusive"), labels
    except (ValueError, KeyError, TypeError, AttributeError, ET.ParseError):
        return "inconclusive", []


def tool_metadata():
    versions = dict(line.split() for line in docker(
        "run", "--rm", "--network", "none", IMAGE, "dpkg-query", "-W", *VERSIONS
    ).stdout.splitlines())
    if versions != VERSIONS:
        raise ValueError(f"Unexpected detector packages: {versions}")
    return {"versions": versions, "image_id": docker("image", "inspect", "-f", "{{.Id}}", IMAGE).stdout.strip()}


def evidence(tool, raw):
    if tool == "Nmap":
        root = ET.parse(raw).getroot()
        finished = root.find("./runstats/finished")
        timeout = any(host.get("timedout") == "true" for host in root.findall("host"))
        services = [service.attrib for port in root.findall("./host/ports/port")
                    if port.find("./state[@state='open']") is not None
                    for service in port.findall("./service[@method='probed']")]
        return dict(services=services, host_timeout=timeout,
                    elapsed=finished.get("elapsed") if finished is not None else None)
    reports = json.loads(raw.read_text(encoding="utf-8"))
    if not isinstance(reports, list) or len(reports) != 1:
        raise ValueError("Expected one first-hop WhatWeb result")
    entry = reports[0]
    plugins = entry["plugins"]
    return dict(http_status=entry["http_status"], plugins=sorted(plugins),
                cookie_names=plugins.get("Cookies", {}).get("string", []))


def observe(output, stem, tool, network, host, port, host_timeout=20):
    if tool == "Nmap":
        args = ("nmap", "-n", "-Pn", "-sT", "-sV", "--version-light", "--host-timeout", f"{host_timeout}s",
                "-p", str(port), "-oX", "-", host)
        suffix = ".xml"
    else:
        args = ("sh", "-c",
                'whatweb -a 1 --max-threads=1 --follow-redirect=never --open-timeout=4 '
                '--read-timeout=4 --quiet --log-json=/tmp/report.json "$1"; '
                'rc=$?; if test -f /tmp/report.json; then cat /tmp/report.json; fi; exit "$rc"',
                "whatweb", f"http://{host}:{port}/")
        suffix = ".json"
    result, reason = run_detector(tool, "--network", network, "--cap-drop", "ALL",
                                  "--read-only", "--tmpfs", "/tmp", IMAGE, *args)
    archive(output, stem, result)
    raw = output / (stem + suffix)
    raw.write_text(result.stdout, encoding="utf-8")
    status, labels = classify(tool, raw, result.stderr, result.returncode)
    try:
        details = evidence(tool, raw)
    except (ValueError, KeyError, TypeError, AttributeError, ET.ParseError):
        details = {}
    if details.get("host_timeout"):
        reason = "Nmap host time budget reached"
    if status == "completed" and not details:
        status, labels = "inconclusive", []
    if status == "failed" and not reason:
        reason = "Tool execution or transport failed; see archived output"
    return dict(observation=tool, status=status, labels=labels, exit=result.returncode, argv=args,
                raw=raw.name, stderr=stem + ".stderr", coverage="technology", evidence=details, reason=reason)
