"""Time capability-specific workloads on the same isolated pinned stack."""

import argparse
import asyncio
import time

from aiohttp import ClientSession, ClientTimeout, DummyCookieJar, TCPConnector

from client import action, burst, drain, save, slot, visit
from fixture import BINARY, CAPTURED, HTML, LEFT, OPTIONAL, REDIRECT, RIGHT, ROOT, UNKNOWN


async def background(client, args):
    scenario = (
        ("steady", {}, (1,)),
        ("publication", {"revision": 2, "versions": {ROOT: 2, HTML: 2}}, (1, 2)),
        ("failure", {"revision": 3, "versions": {ROOT: 3, HTML: 3}, "failure": "503", "fail_target": BINARY}, (2,)),
        ("recovery", {"revision": 4, "failure": None}, (2, 3)),
    )
    phases = {}
    for phase, _, versions in scenario:
        rate = args.rates[0]
        phases[phase] = [slot(phase, i, "GET", (ROOT, HTML, BINARY)[i % 3],
                              versions=versions if i % 3 != 2 else (1,))
                         for i in range(rate * args.seconds)]
    plan = [row for probes in phases.values() for row in probes]
    save("plan.json", plan)
    idle = dict(phase="idle", start_ns=time.time_ns())
    await asyncio.sleep(args.idle)
    idle["end_ns"] = time.time_ns()
    timeline = [idle]
    for phase, change, _ in scenario:
        if change:
            await action(client, **change)
        window = dict(phase=phase, start_ns=time.time_ns(), offered_rps=args.rates[0], duration_s=args.seconds)
        await burst(client, phases[phase], args.rates[0], args.concurrency, visit)
        window["end_ns"] = time.time_ns()
        timeline.append(window)
        save("timeline.json", timeline)
    save("client-end.json", dict(planned=len(plan), pending=await drain(client)))


async def conditional(client, args):
    pattern = (("GET", LEFT, LEFT, 304), ("HEAD", RIGHT, RIGHT, 304), ("GET", RIGHT, LEFT, 200),
               ("GET", OPTIONAL, None, 200), ("GET", CAPTURED, None, 200), ("GET", UNKNOWN, None, 200),
               ("GET", REDIRECT, None, 302))
    seed = [slot("seed-tag", i, "GET", target) for i, target in enumerate((LEFT, RIGHT))]
    phases = {}
    for rate in args.rates:
        phase = f"rate-{rate}"
        phases[phase] = [slot(phase, i, method, target, tag_target=tag_target, expected_status=status)
                         for i in range(rate * args.seconds)
                         for method, target, tag_target, status in (pattern[i % len(pattern)],)]
    plan = seed + [row for probes in phases.values() for row in probes]
    save("plan.json", plan)
    idle = dict(phase="idle", start_ns=time.time_ns())
    await asyncio.sleep(args.idle)
    idle["end_ns"] = time.time_ns()
    timeline = [idle]
    results = await asyncio.gather(*(visit(client, row) for row in seed))
    tags = {row["target"]: row.get("headers", {}).get("etag") for row, _ in results}

    async def send(session, item):
        return await visit(session, item, tag=tags.get(item["tag_target"]))

    for rate in args.rates:
        phase = f"rate-{rate}"
        window = dict(phase=phase, start_ns=time.time_ns(), offered_rps=rate, duration_s=args.seconds)
        await burst(client, phases[phase], rate, args.concurrency, send)
        window["end_ns"] = time.time_ns()
        timeline.append(window)
        save("timeline.json", timeline)
        await asyncio.sleep(1)
    save("client-end.json", dict(planned=len(plan), pending=await drain(client)))


async def main(args):
    async with ClientSession(timeout=ClientTimeout(total=3), cookie_jar=DummyCookieJar(),
                             connector=TCPConnector(limit=args.concurrency)) as client:
        driver = background if args.scenario == "background" else conditional
        await driver(client, args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=("background", "conditional"))
    parser.add_argument("--rates", nargs="+", type=int, required=True)
    parser.add_argument("--seconds", type=int, required=True)
    parser.add_argument("--idle", type=int, required=True)
    parser.add_argument("--concurrency", type=int, required=True)
    asyncio.run(main(parser.parse_args()))
