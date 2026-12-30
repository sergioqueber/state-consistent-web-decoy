"""Run one local service observation and interpret it as technology evidence only."""
import json
import re
import xml.etree.ElementTree as ET

from fingerprint_runner import archive, docker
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


def observe(output, stem, tool, network, host, port):
    if tool == "Nmap":
        args = ("nmap", "-n", "-Pn", "-sT", "-sV", "--version-light", "--host-timeout", "20s",
                "-p", str(port), "-oX", "-", host)
        suffix = ".xml"
    else:
        args = ("sh", "-c",
                'whatweb -a 1 --max-threads=1 --follow-redirect=never --open-timeout=4 '
                '--read-timeout=4 --quiet --log-json=/tmp/report.json "$1"; '
                'rc=$?; if test -f /tmp/report.json; then cat /tmp/report.json; fi; exit "$rc"',
                "whatweb", f"http://{host}:{port}/")
        suffix = ".json"
    result = docker("run", "--rm", "--network", network, "--cap-drop", "ALL",
                    "--read-only", "--tmpfs", "/tmp", IMAGE, *args, check=False)
    archive(output, stem, result)
    raw = output / (stem + suffix)
    raw.write_text(result.stdout, encoding="utf-8")
    status, labels = classify(tool, raw, result.stderr, result.returncode)
    return dict(observation=tool, status=status, labels=labels, exit=result.returncode, argv=args,
                raw=raw.name, stderr=stem + ".stderr", coverage="technology")
