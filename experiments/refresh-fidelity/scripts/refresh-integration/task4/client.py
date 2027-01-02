"""Scheduled local HTTP load and a separately planned live lifecycle experiment."""

import argparse
import asyncio
import json
from pathlib import Path
import time

from aiohttp import ClientError, ClientSession, ClientTimeout, DummyCookieJar, TCPConnector
from yarl import URL

from fixture import (BINARY, CAPTURED, HTML, LEFT, MISSING, OPTIONAL, PRIVATE, REDIRECT,
                     RIGHT, ROOT, SAVED, UNKNOWN, digest, representation)


ROOT_DIR = Path("/evidence")
FIXTURE = json.loads(Path("/fixture/workload.json").read_text())


def save(name, value):
    (ROOT_DIR / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def append(name, value):
    with (ROOT_DIR / name).open("a", encoding="utf-8") as file:
        file.write(json.dumps(value) + "\n")


def slot(phase, number, method, target, **fields):
    return dict(id=f"{phase}-{number}", phase=phase, method=method, target=target, **fields)


async def visit(client, plan, *, tag=None, cookie=None):
    headers = {"X-Lab-Id": plan["id"], "User-Agent": "task4-http-fixture"}
    if tag:
        headers["If-None-Match"] = tag
    if cookie:
        headers["Cookie"] = "sess_uuid=" + cookie
    start = time.perf_counter_ns()
    row = dict(plan, condition=tag, start_ns=time.time_ns())
    token = None
    try:
        endpoint = URL("http://sensor:8000" + plan["target"], encoded=True)
        async with client.request(plan["method"], endpoint, headers=headers, allow_redirects=False) as response:
            data = await response.read()
            cookie_field = response.cookies.get("sess_uuid")
            token = cookie_field.value if cookie_field else None
            row.update(status=response.status, bytes=len(data), sha256=digest(data),
                       headers={key.lower(): value for key, value in response.headers.items()
                                if key.lower() not in ("date", "server", "set-cookie")},
                       cookie=bool(token), completed=True)
            if plan["target"] == SAVED and response.status == 200:
                row["saved_edition"] = json.loads(data)["saved_edition"]
    except (ClientError, asyncio.TimeoutError, OSError, ValueError, KeyError) as error:
        row.update(completed=False, failure=type(error).__name__, detail=str(error))
    row.update(end_ns=time.time_ns(), latency_ms=(time.perf_counter_ns() - start) / 1e6)
    append("http.jsonl", row)
    return row, token


async def action(client, **change):
    async with client.post("http://origin:8001/control", json=change) as response:
        response.raise_for_status()
        return await response.json()


async def status(client):
    async with client.get("http://sensor:9000/telemetry/pending") as response:
        response.raise_for_status()
        return int(await response.text())


async def drain(client):
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        pending = await status(client)
        if pending == 0:
            return pending
        await asyncio.sleep(.2)
    return pending


async def burst(client, plan, rate, concurrency, send):
    semaphore = asyncio.Semaphore(concurrency)
    loop = asyncio.get_running_loop()
    start = loop.time()

    async def submit(index, row):
        deadline = start + index / rate
        await asyncio.sleep(max(0, deadline - loop.time()))
        async with semaphore:
            return await send(client, dict(row, queue_ms=max(0, loop.time() - deadline) * 1000))

    return await asyncio.gather(*(submit(index, row) for index, row in enumerate(plan)))


async def workload(client, args):
    plan = [slot("seed", 0, "POST", SAVED)]
    phases = {}
    warmup = {}
    # Offered rate is controlled; successive runs reverse the rate order.
    for rate in args.rates:
        phase = f"rate-{rate}"
        pattern = (("GET", ROOT), ("GET", HTML), ("GET", BINARY), ("HEAD", BINARY), ("GET", SAVED),
                   ("GET", MISSING))
        phases[phase] = [slot(phase, i, *pattern[i % len(pattern)]) for i in range(rate * args.seconds)]
        warmup[phase] = [slot("warmup-" + phase, i, "GET", HTML) for i in range(args.warmup)]
        plan.extend(warmup[phase])
        plan.extend(phases[phase])
    save("plan.json", plan)
    expected_count = len(plan)
    timeline = []
    timeline.append(dict(phase="idle", start_ns=time.time_ns()))
    await asyncio.sleep(args.idle)
    timeline[-1]["end_ns"] = time.time_ns()
    _, token = await visit(client, plan[0])
    if not token:
        raise RuntimeError("The timed workload has no visitor session")
    for rate in args.rates:
        label = f"rate-{rate}"
        # Preserve failed warm-up probes without changing the offered schedule.
        for item in warmup[label]:
            await visit(client, item)
        time_now = time.time_ns()
        phase = dict(phase=label, start_ns=time_now, offered_rps=rate, duration_s=args.seconds)
        timeline.append(phase)

        async def send(session, item):
            return await visit(session, item, cookie=token if item["target"] == SAVED else None)

        await burst(client, phases[label], rate, args.concurrency, send)
        phase["end_ns"] = time.time_ns()
        save("timeline.json", timeline)
        await asyncio.sleep(1)
    save("client-end.json", dict(planned=expected_count, pending=await drain(client)))


def lifecycle_plan():
    schedule = [
        ("initial", {}, 4),
        ("single", {"revision": 2, "versions": {LEFT: 2}}, 15),
        ("multi", {"revision": 3, "versions": {LEFT: 3, RIGHT: 2}}, 15),
        ("metadata", {"revision": 4, "languages": {RIGHT: "es"}, "hold_ms": 180}, 15),
        ("absent", {"revision": 5, "absent": [OPTIONAL]}, 15),
        ("offline", {"listening": False}, 4),
        ("required-503", {"listening": True, "revision": 6, "failure": "503", "fail_target": RIGHT}, 12),
        ("incomplete", {"revision": 7, "failure": "incomplete"}, 12),
        ("timeout", {"revision": 8, "failure": "timeout"}, 58),
        ("mixed", {"revision": 9, "failure": "mixed"}, 15),
        ("recovery", {"revision": 10, "failure": None, "absent": []}, 20),
        ("publication", {"revision": 11, "versions": {LEFT: 3, RIGHT: 2, ROOT: 2, HTML: 2}}, 15),
        ("warm-restart", {}, 4),
    ]
    waves = {}
    for phase, _, count in schedule:
        waves[phase] = [[slot(phase, f"{i}-{j}", "GET", target) for j, target in
                         enumerate((LEFT, RIGHT, OPTIONAL, ROOT))]
                        for i in range(count)]
    extras = dict(
        seed=[slot("seed", 0, "POST", SAVED), slot("seed", 1, "POST", SAVED)],
        check=[slot("check", i, method, target) for i, (method, target) in enumerate((
            ("GET", CAPTURED), ("GET", UNKNOWN), ("GET", REDIRECT), ("GET", PRIVATE), ("GET", MISSING),
            ("GET", LEFT), ("HEAD", RIGHT), ("GET", RIGHT),
        ))],
        offline_session=[slot("offline-session", i, "GET", SAVED) for i in range(3)],
        final=[slot("final", i, method, target) for i, (method, target) in enumerate((
            ("GET", SAVED), ("GET", SAVED), ("GET", SAVED), ("GET", LEFT), ("HEAD", RIGHT),
        ))],
    )
    expected = [item for rows in extras.values() for item in rows]
    expected.extend(item for samples in waves.values() for group in samples for item in group)
    return schedule, waves, extras, expected


async def restart(client):
    async with client.post("http://sensor:9000/restart", timeout=ClientTimeout(total=18)) as response:
        response.raise_for_status()


async def lifecycle(client):
    schedule, waves, extra, plan = lifecycle_plan()
    save("plan.json", plan)
    status_deadline = time.monotonic() + 8
    while True:
        async with client.get(URL("http://sensor:8000" + LEFT, encoded=True)) as response:
            await response.read()
            if response.headers.get("ETag"):
                break
        if time.monotonic() > status_deadline:
            raise RuntimeError("The query fixture never became ready")
        await asyncio.sleep(.15)
    (_, alice), (_, bob) = await asyncio.gather(*(visit(client, row) for row in extra["seed"]))
    if not alice or not bob or alice == bob:
        raise RuntimeError("The expected independent visitor cookies could not be established")
    timeline = []
    tags = {}
    for phase, change, count in schedule:
        append("lifecycle.jsonl", dict(phase=phase, kind="start", time_ns=time.time_ns(), change=change))
        if change:
            await action(client, **change)
        if phase in ("offline", "warm-restart"):
            if phase == "offline":
                try:
                    async with client.get("http://origin:8000/html") as response:
                        await response.read()
                except ClientError as error:
                    append("lifecycle.jsonl", dict(phase=phase, kind="connection-failed", failure=type(error).__name__))
                else:
                    raise RuntimeError("The origin listener was still accessible")
            await restart(client)
        start = time.time_ns()
        for index, group in enumerate(waves[phase]):
            rows = await asyncio.gather(*(visit(client, row) for row in group))
            if index == count - 1:
                tags = {row["target"]: row.get("headers", {}).get("etag") for row, _ in rows}
            await asyncio.sleep(.21)
        if phase == "initial":
            for index, row in enumerate(extra["check"]):
                tag = {5: tags[LEFT], 6: tags[RIGHT], 7: tags[LEFT]}.get(index)
                await visit(client, row, tag=tag, cookie=alice if index == 4 else None)
        if phase == "offline":
            await asyncio.gather(*(visit(client, row, cookie=cookie) for row, cookie in
                                   zip(extra["offline_session"], (alice, bob, None))))
        timeline.append(dict(phase=phase, start_ns=start, end_ns=time.time_ns()))
        save("timeline.json", timeline)
    for row, cookie, tag in zip(extra["final"], (alice, bob, None, None, None),
                                (None, None, None, tags[LEFT], tags[RIGHT])):
        await visit(client, row, cookie=cookie, tag=tag)
    save("client-end.json", dict(planned=len(plan), pending=await drain(client)))


async def session_isolation(client):
    plan = [slot("session", i, method, target) for i, (method, target) in enumerate((
        [("POST", SAVED), ("POST", SAVED)] + [("GET", ROOT)] * 16
        + [("POST", SAVED), ("GET", SAVED), ("GET", SAVED), ("GET", SAVED)]
    ))]
    save("plan.json", plan)
    sample_start = time.time_ns()
    (_, alice), (_, bob) = await asyncio.gather(*(visit(client, row) for row in plan[:2]))
    if not alice or not bob or alice == bob:
        raise RuntimeError("Two distinct session cookies are required")
    await action(client, revision=2, versions={ROOT: 2, HTML: 2})
    for row in plan[2:-4]:
        await visit(client, row)
        await asyncio.sleep(.2)
    for row, cookie in zip(plan[-4:], (bob, alice, bob, None)):
        await visit(client, row, cookie=cookie)
    save("timeline.json", [dict(phase="session", start_ns=sample_start, end_ns=time.time_ns())])
    save("client-end.json", dict(planned=len(plan), pending=await drain(client)))


async def main(args):
    async with ClientSession(timeout=ClientTimeout(total=3), cookie_jar=DummyCookieJar(),
                             connector=TCPConnector(limit=args.concurrency)) as client:
        if args.scenario == "lifecycle":
            await lifecycle(client)
        elif args.scenario == "sessions":
            await session_isolation(client)
        else:
            await workload(client, args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=("lifecycle", "workload", "sessions"))
    parser.add_argument("--rates", nargs="+", type=int, default=[12, 36])
    parser.add_argument("--seconds", type=int, default=5)
    parser.add_argument("--idle", type=int, default=3)
    parser.add_argument("--warmup", type=int, default=12)
    parser.add_argument("--concurrency", type=int, default=8)
    asyncio.run(main(parser.parse_args()))
