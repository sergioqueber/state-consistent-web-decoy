"""Host-side snapshot of checkout identity, running images and mounted profiles."""
import hashlib
import inspect
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def code_digest(package, entrypoint):
    import hashlib
    from pathlib import Path

    package = Path(package)
    files = sorted((path.relative_to(package).as_posix(), path) for path in package.rglob("*.py"))
    if not files:
        raise ValueError(f"No Python modules found in {package}")
    digest = hashlib.sha256()
    inputs = [("entrypoint", Path(entrypoint))]
    inputs.extend(files)
    for name, path in inputs:
        digest.update(name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def output(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def capture(compose, *, stock=False, sensor=None, manifest=None):
    """compose includes the docker executable and any project/file selectors."""
    result = {"sources": {}, "services": {}, "warnings": []}
    for path in (ROOT, *(ROOT.parent / name for name in
                         ("snare", "snare-extended", "tanner", "tanner-extended", "opencanary"))):
        result["sources"][path.name] = {
            "commit": output("git", "-C", str(path), "rev-parse", "HEAD"),
            "dirty": bool(output("git", "-C", str(path), "status", "--porcelain")),
        }
    mapping = {"tanner": "tanner", "extended-tanner": "tanner-extended",
               "snare" if stock else "snare-app": "snare",
               "extended" if stock else "extended-app": "snare-extended"}
    running = output(*compose, "ps", "-q").splitlines()
    for container in running:
        info = json.loads(output("docker", "inspect", container))[0]
        service = info["Config"]["Labels"]["com.docker.compose.service"]
        record = {"image_id": info["Image"], "container_id": info["Id"]}
        result["services"][service] = record
        if service not in mapping:
            continue
        repo = mapping[service]
        package = repo.split("-")[0]
        script = inspect.getsource(code_digest) + f'\nprint(code_digest("/app/{package}", "/app/start-{package}"))'
        actual = output("docker", "exec", container, "python", "-c", script)
        checkout = code_digest(ROOT.parent / repo / package, ROOT.parent / repo / "bin" / package)
        record.update(repository=repo, running_python_sha256=actual, checkout_python_sha256=checkout)
        if actual != checkout:
            result["warnings"].append(f"{service}: deployed Python source differs from checkout")
        env = dict(item.split("=", 1) for item in info["Config"]["Env"] if "=" in item)
        profile = env.get(package.upper() + "_PROFILE")
        record["profile_path"] = profile
        record["profile_sha256"] = None
        if profile:
            data = subprocess.check_output(("docker", "exec", container, "cat", profile))
            record["profile_sha256"] = hashlib.sha256(data).hexdigest()
    if sensor is not None:
        pair = ("snare-app", "tanner") if sensor == "snare" else ("extended-app", "extended-tanner")
        for service in pair:
            record = result["services"][service]
            expected = hashlib.sha256(manifest.read_bytes()).hexdigest() if manifest else None
            if record["profile_sha256"] != expected:
                result["warnings"].append(f"{service}: unexpected active profile")
        return result
    for package in ("snare", "tanner"):
        services = [s for s, repo in mapping.items() if repo.split("-")[0] == package]
        left, right = (result["services"][s] for s in services)
        if left["running_python_sha256"] == right["running_python_sha256"]:
            result["warnings"].append(f"{package}: original and extended deployed Python source is identical")
    front = result["services"]["extended" if stock else "extended-app"]
    back = result["services"]["extended-tanner"]
    if not stock and (not front["profile_sha256"] or front["profile_sha256"] != back["profile_sha256"]):
        result["warnings"].append("Extended profile missing or inconsistent across services")
    if stock and (front["profile_path"] or back["profile_path"]):
        result["warnings"].append("Stock fixture unexpectedly has an extended profile enabled")
    manifest = ROOT / "baselines/publication-profile.json"
    if not stock:
        expected = hashlib.sha256(manifest.read_bytes()).hexdigest()
        result["checkout_profile_sha256"] = expected
        if front["profile_sha256"] != expected:
            result["warnings"].append("Running SNARE profile differs from the lab manifest")
    return result


def save(path, compose, **options):
    import sys

    result = capture(compose, **options)
    path.write_text(json.dumps(result, indent=2) + "\n")
    for warning in result["warnings"]:
        print("Provenance warning:", warning, file=sys.stderr)
