"""Verify staged Git source and launcher blobs against a local Docker image."""

import argparse
import subprocess


AUDIT = """
import hashlib
import json
from pathlib import Path
import sys

def digest(data):
    return hashlib.sha1(f'blob {len(data)}\\0'.encode() + data).hexdigest()

count = normalized = 0
errors = []
for line in sys.stdin:
    meta, name = line.rstrip('\\n').split('\\t')
    mode, expected, stage = meta.split()
    path = Path('/app/start-snare' if name == 'bin/snare' else '/app/' + name)
    if stage != '0' or not path.is_file():
        errors.append(name)
        continue
    contents = path.read_bytes()
    count += 1
    if digest(contents) == expected:
        continue
    if digest(contents.replace(b'\\r\\n', b'\\n')) == expected:
        normalized += 1
        continue
    errors.append(name)
print(json.dumps(dict(complete=bool(count) and not errors, checked=count, normalized=normalized, errors=errors)))
sys.exit(not count or bool(errors))
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("--production", action="store_true", help="exclude tests for runtime-only equivalence")
    args = parser.parse_args()
    paths = ["snare", "bin/snare"] + ([":!snare/tests/**"] if args.production else [])
    entries = subprocess.check_output(["git", "ls-files", "--stage", "--", *paths])
    subprocess.run(["docker", "run", "--rm", "--network", "none", "-i", "--entrypoint", "python",
                    args.image, "-c", AUDIT], input=entries, check=True)
