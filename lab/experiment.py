"""Run one repeatable, local publication scenario."""
import fcntl
import json
import os
import tempfile
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

SITES = ("reference",)
BASELINES = ("snare", "opencanary")
SESSIONS = 12


class EditionParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.edition = None

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.edition = int(dict(attrs)["data-release"])


def fetch(url, data=None):
    with urlopen(Request(url, data=data), timeout=20) as response:
        return response.read().decode()


def wait_ready(url, expected="ready"):
    for _ in range(60):
        try:
            body = fetch(url)
            if expected is None or body == expected:
                return
        except OSError:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"Timed out waiting for {url}")


def observe(site, path):
    parser = EditionParser()
    parser.feed(fetch(f"http://{site}{path}"))
    if parser.edition not in (1, 2):
        raise ValueError(f"Missing release on {site}{path}")
    return parser.edition


def summarize(rows):
    later = [row for row in rows if row["phase"] != "before"]
    disagreements = sum(r["home"] != r["notes"] for r in rows)
    stale = sum(r[key] == 1 for r in later for key in ("home", "notes"))
    return {"disagreeing_sessions": disagreements, "sessions": len(rows),
            "disagreement_rate": disagreements / len(rows), "stale_pages": stale,
            "post_publication_pages": 2 * len(later), "staleness_rate": stale / (2 * len(later))}


def run(seed, output, sites=SITES):
    rows = []
    for site in sites:
        control = f"http://{site}-app:9000"
        wait_ready(control + "/health")
        fetch(control + "/reset", b"")
        if site in BASELINES:
            wait_ready(f"http://{site}/", expected=None)
        else:
            wait_ready(f"http://{site}/health")

    for phase in ("before", "published", "restarted"):
        for site in sites:
            if phase == "published" and site == "reference":
                fetch(f"http://{site}-app:8000/_publish", b"")
            if phase == "restarted":
                fetch(f"http://{site}-app:9000/restart", b"")
            for session in range(SESSIONS):
                rows.append({"site": site, "phase": phase, "session": session, "seed": seed,
                             "home": observe(site, "/"), "notes": observe(site, "/release-notes")})
    summary = {site: summarize([r for r in rows if r["site"] == site]) for site in sites}
    directory = Path(tempfile.mkdtemp(prefix=f"seed-{seed}-", dir=output))
    (directory / "trace.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (directory / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    print(f"Saved results/{directory.name}/")


if __name__ == "__main__":
    output = Path("/results")
    with (output / ".experiment.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        sites = SITES + BASELINES if os.environ.get("INCLUDE_BASELINES") == "1" else SITES
        run(int(os.environ.get("SEED", "42")), output, sites)
