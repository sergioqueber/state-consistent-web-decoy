"""Fetch pinned detector sources and prepare the local Docker images."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / ".tools"
SOURCES = {
    "honeydet": ("https://github.com/referefref/honeydet.git", "30f6936650ffd3fdfe499520dac94d3a8adaf046"),
    "honeypots-detection": ("https://github.com/UnaPibaGeek/honeypots-detection.git",
                            "b2a194f8fccd849733938f0ccc32990d3d93ca2a"),
}
NUCLEI = "projectdiscovery/nuclei@sha256:582d5546902e67052097cb2d07296c642d50a1afc5e44623cb038845df9a32eb"


def main():
    TOOLS.mkdir(exist_ok=True)
    for name, (url, revision) in SOURCES.items():
        checkout = TOOLS / name
        if not checkout.exists():
            subprocess.run(("git", "clone", "--no-checkout", url, str(checkout)), check=True)
            subprocess.run(("git", "-C", str(checkout), "checkout", "--detach", revision), check=True)
        actual = subprocess.check_output(("git", "-C", str(checkout), "rev-parse", "HEAD"), text=True).strip()
        status = subprocess.check_output(("git", "-C", str(checkout), "status", "--porcelain"), text=True)
        if actual != revision or status:
            raise RuntimeError(f"Expected clean checkout {revision} in {checkout}")
    subprocess.run(("docker", "build", "-t", "honeydet-lab:30f6936", str(TOOLS / "honeydet")), check=True)
    subprocess.run(("docker", "pull", NUCLEI), check=True)
    subprocess.run(("docker", "pull", "httpd:2.4-alpine"), check=True)


if __name__ == "__main__":
    main()
