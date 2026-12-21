"""Paired, fixed-rate measurements of the two lab deployments."""
import argparse
import fcntl
import json
import math
import re
import statistics
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException, HTTPConnection
from pathlib import Path

from .experiment import wait_ready
from .study import PATHS, SENSORS, save_rows

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "--profile", "study"]
STACKS = {
    "snare": ("snare", "snare-app", "tanner", "tanner-redis"),
    "extended": ("extended", "extended-app", "extended-tanner", "extended-redis"),
}


def read_page(site, path, due):
    started = time.monotonic()
    connection = HTTPConnection(site, timeout=5)
    status = error = None
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        status = response.status
        body = response.read()
        if status != 200 or b"data-release=" not in body:
            error = "unexpected_response"
    except (OSError, HTTPException) as exc:
        error = type(exc).__name__
    finally:
        connection.close()
    return dict(path=path, status=status, error=error,
                delay_ms=(started - due) * 1000,
                latency_ms=(time.monotonic() - started) * 1000)


def workload(site, rate, seconds, workers):
    # Bound outstanding work. Account for missed slots instead of queuing a backlog.
    pending = []
    capacity = threading.BoundedSemaphore(workers)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        start = time.monotonic()
        for index in range(rate * seconds):
            due = start + index / rate
            time.sleep(max(0, due - time.monotonic()))
            path = PATHS[index % len(PATHS)]
            if time.monotonic() >= due + 1 / rate or not capacity.acquire(blocking=False):
                continue
            future = pool.submit(read_page, site, path, due)
            future.add_done_callback(lambda _: capacity.release())
            pending.append((index, future))
        time.sleep(max(0, start + seconds - time.monotonic()))
    elapsed = time.monotonic() - start
    return [dict(slot=i, **future.result()) for i, future in pending], elapsed


def client(args):
    site = args.client
    wait_ready(f"http://{site}/", expected=None)
    warm, _ = workload(site, args.rate, args.warmup, args.workers)
    if not warm or any(row["error"] for row in warm):
        raise RuntimeError(f"{site} failed warm-up")
    print("measuring", flush=True)
    rows, elapsed = workload(site, args.rate, args.duration, args.workers)
    print("finished", flush=True)
    print(json.dumps(dict(elapsed=elapsed, rows=rows)))


def memory_mib(value):
    quantity = value.split("/")[0].strip()
    match = re.fullmatch(r"([0-9.]+)\s*(B|KiB|MiB|GiB|TiB)", quantity)
    if not match:
        raise ValueError(f"Unknown Docker memory unit: {quantity}")
    exponent = ("B", "KiB", "MiB", "GiB", "TiB").index(match[2]) - 2
    return float(match[1]) * 1024 ** exponent


def sample_resources(containers, stop, start):
    samples = []
    while not stop.is_set():
        result = subprocess.check_output(
            ["docker", "stats", "--no-stream", "--format", "{{json .}}", *containers],
            text=True, timeout=20)
        if stop.is_set():
            break
        services = {}
        for line in result.splitlines():
            row = json.loads(line)
            service = containers[row["Name"]]
            services[service] = dict(cpu_percent=float(row["CPUPerc"].rstrip("%")),
                                     memory_mib=memory_mib(row["MemUsage"]))
        if len(services) != len(containers):
            raise RuntimeError("Incomplete Docker stats sample")
        samples.append(dict(offset_s=time.monotonic() - start, services=services,
                            cpu_percent=sum(s["cpu_percent"] for s in services.values()),
                            memory_mib=sum(s["memory_mib"] for s in services.values())))
        stop.wait(0.5)
    return samples


def summarize(rows, elapsed, offered, samples):
    if not samples:
        raise RuntimeError("No complete resource sample. Increase the measurement duration.")
    latencies = sorted(r["latency_ms"] for r in rows if r["error"] is None)
    success = len(latencies)
    return dict(offered=offered, issued=len(rows), missed_slots=offered-len(rows),
                successes=success, failures=len(rows)-success,
                failure_rate=(len(rows)-success)/len(rows) if rows else None,
                elapsed_s=elapsed, successful_rps=success/elapsed,
                median_ms=statistics.median(latencies) if success else None,
                p95_ms=latencies[math.ceil(0.95 * success)-1] if success else None,
                samples=len(samples),
                mean_cpu_percent=statistics.mean(s["cpu_percent"] for s in samples),
                mean_memory_mib=statistics.mean(s["memory_mib"] for s in samples),
                peak_sampled_memory_mib=max(s["memory_mib"] for s in samples))


def measure(site, args, folder):
    containers = {}
    for service in STACKS[site]:
        name = subprocess.check_output(
            [*COMPOSE, "ps", "--status", "running", "--format", "{{.Name}}", service],
            text=True).strip()
        if not name or "\n" in name:
            raise RuntimeError(f"Expected one running container for {service}")
        containers[name] = service

    command = [*COMPOSE, "run", "--rm", "-T", "--no-deps", "study",
               "python", "-m", "lab.performance", "--client", site,
               "--rate", str(args.rate), "--duration", str(args.duration),
               "--workers", str(args.workers), "--warmup", str(args.warmup)]
    stop = threading.Event()
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process, ThreadPoolExecutor(1) as pool:
        if process.stdout.readline().strip() != "measuring":
            raise RuntimeError(f"{site} client did not start measurement")
        sampler = pool.submit(sample_resources, containers, stop, time.monotonic())
        try:
            if process.stdout.readline().strip() != "finished":
                raise RuntimeError(f"{site} client stopped during measurement")
        finally:
            stop.set()
        result = json.load(process.stdout)
        if process.wait():
            raise RuntimeError(f"{site} client failed")
        samples = sampler.result()
    save_rows(folder / f"{site}-requests.jsonl", result["rows"])
    save_rows(folder / f"{site}-resources.jsonl", samples)
    return summarize(result["rows"], result["elapsed"], args.rate * args.duration, samples)


def benchmark(args):
    results = ROOT / "results"
    results.mkdir(exist_ok=True)
    with (results / ".experiment.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        subprocess.run([*COMPOSE, "up", "-d", *SENSORS], check=True)
        folder = Path(tempfile.mkdtemp(prefix="performance-", dir=results))
        print(f"Saving {folder}", flush=True)
        order = list(reversed(SENSORS)) if args.reverse else list(SENSORS)
        summary = {"configuration": vars(args), "order": order}
        for site in order:
            summary[site] = measure(site, args, folder)
        changes = {}
        for metric in ("median_ms", "p95_ms", "successful_rps", "mean_cpu_percent", "mean_memory_mib"):
            original = summary["snare"][metric]
            extended = summary["extended"][metric]
            changes[metric] = 100 * (extended/original - 1) if original and extended is not None else None
        summary["extended_change_percent"] = changes
        report = json.dumps(summary, indent=2)
        (folder / "summary.json").write_text(report + "\n")
        print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rate", type=int, default=12, choices=range(1, 61), metavar="RPS")
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 17), metavar="N")
    parser.add_argument("--duration", type=int, default=30, metavar="SECONDS")
    parser.add_argument("--warmup", type=int, default=5, metavar="SECONDS")
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--client", choices=SENSORS, help=argparse.SUPPRESS)
    options = parser.parse_args()
    if not 10 <= options.duration <= 600 or not 1 <= options.warmup <= 60:
        parser.error("Use a duration of 10–600 seconds and a warm-up of 1–60 seconds")
    if options.client:
        client(options)
    else:
        benchmark(options)
