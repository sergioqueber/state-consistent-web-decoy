# State-consistent web decoy

## Five-site study

[Extended profile routing, publication state and visitor state (Mermaid diagrams)](diagrams/profile-state.md)

Place `snare`, `tanner`, `opencanary`, `snare-extended` and `tanner-extended` beside this checkout. Build from the lab with Docker Compose and BuildKit. Each SNARE build has its own TANNER process, event volume and Redis. Each HTTP site uses its own nginx proxy with a shared configuration. Networks are internal.

```sh
docker compose --profile study build
python3 -m lab.run_study steady
docker compose --profile study down
python3 -m lab.run_study publication
docker compose --profile study down
```

Tearing down between runs resets backend sessions. Event volumes persist. Each run selects its own request IDs and writes a new `results/study-*/` directory. The host runner saves provenance.json before collection. It records Git revisions and dirty flags, running container image IDs, mounted profile hashes and a comparison of the deployed SNARE/TANNER Python modules and entrypoints against the local checkouts. Review the warnings before attributing results. Calling the container study directly still works and reports a null provenance reference when host metadata is unavailable.

### Session continuity during a reporting outage

After the same build, run `python3 -m lab.run_study session-outage` on macOS or Linux. This extended-only experiment saves the current edition for two visitors, pauses the extended TANNER container and renews only the active visitor at about 40 seconds. After 80 seconds it reads both selections, presenting the idle visitor's expired cookie explicitly. It resumes TANNER in a finally block, checks the active selection after recovery and joins the six request IDs to the event log after a bounded drain. The archive records elapsed times, status, token continuity, backlog and missing or duplicate events. The stock deployment has no reading-list action and receives no pass/fail score for it. If the host process is forcibly killed during the pause, resume the service with `docker compose --profile study unpause extended-tanner`.

The publication and steady summaries retain the reference comparison and also report observed edition distributions, HTTP successes and matches to each site's configured publication policy by phase and path. For a fixed snapshot, serving edition one after publication is consistent with that policy, even when it differs from the live reference. Session summaries give ID changes per completely observed returning visitor.

### Why use a release and a bookmark?

One visit cannot distinguish a fixed snapshot from a site maintaining history. A documentation release makes two independently testable predictions. The homepage and current notes should advance together. An edition-specific link obtained before publication should still return the original notes. Replacing all content could pass the first check and break the second. A frozen snapshot can do the reverse.

| Scenario | Before | Middle | After restarting each web process |
|---|---|---|---|
| Steady | All edition 1 | No publication | All edition 1 |
| Publication | All edition 1 | Current pages advance to 2, bookmark stays at 1 | Same as middle |

Steady checks for changes due to repeated reads and restart alone. Publication tests freshness and history. Restart tests process-level persistence. The genuine Flask/Waitress and aiohttp sites share one template and publication model. The latter uses SNARE's aiohttp version to help assess library effects. nginx may mask application differences.

In the publication scenario the genuine controls and extended SNARE advance to edition two. The extended sensor selects prepared pages using a site-wide edition file. Publishing replaces that file atomically through the internal supervisor. Earlier permanent URLs keep serving their original content. A web-process restart preserves the edition file and a scenario reset clears it. Original SNARE and OpenCanary retain their initial snapshots. This comparison measures the configured update policies. A comparison with an operator-refreshed stock snapshot requires a separate condition. The runner knows the schedule and checks against the reference. A blinded study would require separate evidence and judgments.

### Reading the results

Each phase uses six returning cookie jars and six fresh ones per site. The three reads are `/`, `/release-notes` and `/releases/1`. Each scenario produces 540 observations, counting a redirect chain as one logical read. Treat the deployment scenario as the experimental unit. Repeated reads within it are dependent.

- `requests.jsonl` records client IDs, visitor, phase, method, path, status, upstream status, edition and paragraph text. A transport failure stops the run. Only use directories with a final `summary.json`.
- `summary.json` reports correct responses out of 12 for each site, phase and path. Correct responses have HTTP 200, the expected edition and the reference paragraph text.
- `snare-events.jsonl` and `extended-events.jsonl` contain normalized TANNER records. A unique request header joins reads to events. Readiness traffic and previous runs are excluded. The summary counts upstream-bound requests, missing IDs, extra copies, method/path discrepancies and bookmark coverage. An absent upstream status is counted separately as edge-only. TANNER vulnerability emulators are disabled.
- The study and outage summaries count each extra record for the same lab request in `duplicates`. Its three components are extra copies with an already observed event ID (`repeated_event_ids`), additional distinct event IDs for the request (`extra_distinct_events`), and extras whose relationship is unknown because an ID is missing (`unclassified_duplicates`). A repeated ID is consistent with a delivery retry. Old exports and stock events can lack event IDs. Coverage still counts each matched request once.
- The publication profile starts a session on a reading-list operation. Fresh public browsing contributes anonymous events and no session ID. Per-phase/path results count responses setting any cookie across all five sites. The returning-session rate is null when no visitor has an attributable sequence. Use the reading-list outage run for active-session continuity. A complete returning visitor has one attributed event for each of nine requests. Stability requires one session ID across all nine. Shared IDs count session IDs attributed to multiple visitor jars. All visitors use one proxy per site and the same client software, so these results describe this network arrangement.

## Performance comparison

Run the host coordinator from this checkout on macOS or Linux using Python 3.10+ and Docker Compose. The build runs the project's unit tests. Use fresh containers for each pair and keep other workloads idle.

```sh
docker compose --profile study build
docker compose --profile study down
python3 -m lab.performance
docker compose --profile study down
python3 -m lab.performance --reverse
docker compose --profile study down
```

The coordinator starts the two SNARE deployments. A client on the internal network reads the three study paths in rotation, one deployment at a time. The host samples Docker statistics without mounting the Docker socket inside a container. Each stack includes its nginx, SNARE, TANNER and Redis containers. The client and unrelated services are excluded.

The default workload offers 12 reads per second for 30 seconds after a 5-second warm-up with at most four requests in flight. Set `--rate`, `--duration`, `--warmup` and `--workers` to change the workload. Every read uses a fresh HTTP connection without cookies. This measures ordinary browsing under fixed offered load with TANNER logging enabled. The workload makes no publication or restart calls. Reverse the order across paired runs to check for order effects.

Each `results/performance-*/` directory contains per-stack request traces, per-container resource samples and a paired `summary.json`. Use a run only after both stacks finish.

- Median and nearest-rank p95 latency cover successful reads from connection setup through body retrieval. A success requires HTTP 200 and a release marker. Client scheduling delay is recorded separately.
- Successful requests per second includes drain time. Failed reads count against issued requests. Missed slots indicate that the client could not issue the full schedule. Compare these counts before interpreting latency differences.
- CPU is the mean of sampled stack totals, where 100% corresponds to one CPU core. Memory is the mean and highest sampled stack total in MiB. Short spikes can fall between samples.
- Signed change is 100 × (extended / original − 1). A zero or unavailable baseline yields null. These paired results describe the chosen workload and do not estimate maximum capacity.

## Score archived fingerprintability observations

Create one manifest per deployment scenario. This creates 15 rows covering three tools and five targets with three visit slots each. The command refuses to overwrite an existing manifest.

```sh
python3 -m lab.verdicts results/pilot/reviewed.jsonl --init deployment-01-publication
```

Fill in the version, revision and settings for each tool. Store one target's reviewed report per visit under the indicated path relative to the manifest. The visit order is `before`, `middle`, `restarted`. The middle visit follows publication in the publication scenario and occurs without a release change in the steady scenario.

| Archive format | Labels imported when the labels field is omitted |
|---|---|
| Nuclei JSONL | Template identifiers and finding names |
| Nmap XML | Open service names, products and versions from a successful single-host report |
| WhatWeb JSON array | Plugin names, string values and versions |

Change a slot to `completed` only after confirming successful execution. An empty Nuclei findings file alone cannot distinguish a completed negative from a failed run. Use `failed` for execution errors and point the raw path to the error log. Keep unavailable slots as `missing`. Explicitly supplied `labels` override extraction, including an empty array.

```sh
python3 -m lab.verdicts results/pilot/reviewed.jsonl > results/pilot/scores.json
```

Run `python3 -m lab.verdicts results/reviewed.jsonl` with Python 3.10+ from the lab root. This offline scorer takes reviewed observations and preserves exact reported labels. Store the raw reports beside the input or in its subdirectories. The synthetic example below is expanded for readability. Store each complete object on one line.

```json
{
  "tool": "Nuclei", "version": "example", "revision": "example-template-revision",
  "settings": "fixed-budget-A", "scenario": "deployment-01-publication",
  "site": "snare", "coverage": "verified", "explicit_labels": ["example-positive-label"],
  "visits": [
    {"status": "completed", "labels": [], "raw": "first.txt"},
    {"status": "completed", "labels": ["example-positive-label"], "raw": "second.txt"},
    {"status": "failed", "labels": [], "raw": "third-error.txt"}
  ]
}
```

Use one row per tool, configuration, target and deployment scenario. Use the same scenario ID across paired targets. Sites are `reference`, `aiohttp`, `snare`, `extended` and `opencanary`. Freeze settings, visit budget, software and rule revisions and exact explicit verdict labels before reviewing outputs. Record a completed check with no match as an empty label list. A missing visit uses `missing` with empty labels and needs no report. A failed visit retains its error report.

Nuclei is the planned primary source of explicit verdicts where coverage is verified. Record Nmap and WhatWeb technology findings as `technology` with an empty explicit-label list. Mark unsupported or unvalidated coverage `unverified`. A generic nginx result alone supplies no honeypot verdict. Use identical applicable rules on genuine controls to measure false positives.

First-visit rates use valid first observations. Cumulative detection through visit three requires all three observations to be valid. A zero denominator yields null. The first observed match remains available for incomplete sequences. The scorer relies on the reviewer's coverage and label decisions. No active detection tools run as part of this workload.

## Run the three-site comparison

Use Docker Compose 2.17+ with BuildKit. Place the source checkouts in `../snare`, `../tanner` and `../opencanary` relative to the lab. Run these commands from the lab checkout. Rebuild after changing source files, templates or configuration. The build runs the unit tests.

```sh
docker compose --profile baselines build
docker compose --profile baselines run --rm baseline
docker compose --profile baselines down
```

For a reference-only check, the lab checkout alone is sufficient.

```sh
docker compose build
docker compose run --rm experiment
docker compose down
```

### Reading the three-site pilot

Each run resets the web processes and reads the homepage and current release notes 12 times per site in each phase.

1. **Before publication**, all three sites serve edition 1.
2. **After publication**, the reference replaces its edition file with edition 2. SNARE and OpenCanary keep serving the edition 1 snapshots rendered from the reference at build time.
3. **After restart**, the supervisor restarts each web process. The reference edition file survives in container-local memory. TANNER and Redis stay up.

The runner follows OpenCanary's homepage redirect. Each session is a pair of page reads without persistent browser cookies. TANNER's vulnerability emulators are disabled for this workload.

Each run saves a new `results/seed-*/` directory. The `SEED` value is retained as a run label for compatibility with historical traces. The current workload is deterministic.

- `trace.jsonl` contains 108 page pairs for the full comparison or 36 for the reference check.
- `summary.json` reports disagreement and staleness by site. Disagreement counts pairs showing different editions out of 36 pairs per site. Staleness counts pages still showing edition 1 out of 48 page reads after publication, including the restart phase.

Expect zero disagreement across all three sites, zero staleness for the reference and 100% staleness for both frozen snapshots. These measurements describe the configured publication behavior. Fingerprintability requires separate detector verdicts and false-positive observations.

## Automatic refresh experiment

Run `python3 -m lab.refresh_study` from the repository root with Docker and the same sibling checkouts as the publication study. The host runner creates six isolated Compose projects, one for each deployment and scenario. Each starts from edition one with a fresh origin, sensor and storage. The existing behavioural study has its own runner and results.

| Deployment | Behaviour in the refresh study |
| --- | --- |
| Fixed stock | Original SNARE and original TANNER serve the packaged edition-one clone with their normal lab startup, request handling and session behaviour. |
| Periodically re-cloned stock | The same upstream pair serves visitors. An external operator job in the SNARE container stages an upstream clone and restarts the SNARE process when the validated snapshot changes. TANNER keeps running. |
| Integrated refresh | Extended SNARE polls the resources declared in the refresh profile and serves the latest accepted snapshot. It starts with the edition-one fixture and uses extended TANNER. |

Each deployment runs once against a **steady origin** and once against a **publishing origin**. Both refresh mechanisms wait five seconds between completed checks. In the publication scenario only the origin receives the publish call. One required origin page is unavailable for about twelve seconds after publication. The runner restores that page and verifies the published content directly. The steady run uses the same observation windows with edition one healthy throughout.

After warm-up, a returning visitor follows the homepage to release notes and saves the permanent URL actually advertised there. Each observation round runs a fresh visitor through the advertised links, revisits the original bookmark with the returning cookie jar, and probes the four snapshot paths. On extended SNARE two independent cookie jars also check the reading list before and after the window. One visitor saves edition one and the other expects an empty list. The report records selection results and whether session identifiers were preserved and distinct. Stock receives only the shared public browsing workflows. For all three deployments, the report also counts the new session IDs issued to the returning visitor in each phase, based on response cookies. Compare periodically re-cloned stock with fixed stock before attributing a change of ID to re-cloning. In the steady scenario the only re-clone restart happens during warm-up, so restarts within the visit are exercised by the publication scenario.

Each completed run prints the path to its Markdown report and its results directory. Reports accumulate under `results/refresh-<UTC-start>-<unique-suffix>/refresh-<UTC-start>.md`. The unique directory preserves both reports even when runs start in the same second. Each report covers all six trials and links to `summary.json` and the per-trial evidence under `<deployment>/<scenario>/`.

- **Behaviour.** Workflow successes and attempts per phase are backed by `workflows.jsonl` and linked request IDs in `requests.jsonl`. A release-notes page promising a permanent edition must link to the matching edition and return matching paragraph content. A mixed homepage/notes observation is reported separately because sequential reads can straddle activation.
- **Freshness.** Publication runs report elapsed time from publish acknowledgement and from recovery to the first complete, correct four-page observation. A null publication convergence time means the observer never verified the update in the window. The steady scenario has no convergence target.
- **Slowdown.** Visitor median and p95 successful-request latency, HTTP errors and transport errors are grouped into before, early, late and after phases. The central observation window lasts approximately 32 seconds, including the early twelve-second interval. This is a closed-loop workload. Slow responses can reduce the number of completed rounds.
- **Cost.** The central window counts origin requests, response codes and uncompressed response body bytes, excluding control, health and observer requests. Resource samples cover the proxy, sensor, TANNER and Redis, including the stock re-clone job where applicable. The summary records sampled peak memory and estimates stack CPU-seconds from mean sampled CPU percentage and window duration. Raw samples, deployment logs and source/image provenance accompany each trial. Compare steady and publication totals together with request counts. The steady run includes ordinary browsing and background polling.
