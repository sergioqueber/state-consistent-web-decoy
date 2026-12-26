"""Fetch pinned detector sources and prepare the local Docker images."""
import subprocess

from fingerprint_runner import HONEYDET, HONEY_REV, NUCLEI, PUBLIC_REV, TOOLS

SOURCES = {
    "honeydet": ("https://github.com/referefref/honeydet.git", HONEY_REV),
    "honeypots-detection": ("https://github.com/UnaPibaGeek/honeypots-detection.git",
                            PUBLIC_REV),
}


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
    subprocess.run(("docker", "build", "-t", HONEYDET, str(TOOLS / "honeydet")), check=True)
    subprocess.run(("docker", "pull", NUCLEI), check=True)
    subprocess.run(("docker", "pull", "httpd:2.4-alpine"), check=True)


if __name__ == "__main__":
    main()
