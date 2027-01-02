# Task 2 — Captured HTTP statuses and redirects

## What changed

Task 2 builds on `865f6d9`. The cloner had followed redirects before reading the response, so the first hop was lost and the final body was stored under the original key. The capture manifest recorded the body file and headers, and both legacy and profiled replay returned 200 for a captured resource. The legacy middleware also rendered its generic template for every 404 and 500, even when a particular captured resource carried that status.

The cloner now requests one hop at a time and stores an integer `status` beside each entry's existing `hash` and `headers`. Redirects and their destinations occupy separate keys. A redirect discovered at the current crawl depth can queue its destination at that same depth, with a ten-hop budget and a shared visited-key check. Redirect bodies are omitted. For 204, 205 and 304 the body is empty. Failed or incomplete reads do not create a capture entry. Legacy captures without `status` keep their 200 default. Status information cannot be recovered from such a capture without recapturing it.

The shared response policy resolves same-origin destinations relative to the response URL and stores a local absolute-path reference in `Location`, retaining query and fragment. Scheme, hostname and effective port must match. A cross-origin redirect, including a scheme or port change, is recorded with its origin status but without a usable destination. Replay of a 301, 302, 303, 307 or 308 with missing, malformed or nonlocal `Location` produces a local 502. Unsupported 3xx statuses do not forward navigation headers. The policy does not infer a redirect for any uncaptured spelling. Historical asset discovery rules are separate from redirect traversal.

An explicit session or emulation route still generates its own response. The legacy TANNER decision likewise overrides the capture when it selects a generated response. An explicitly mapped profile asset can carry a captured status. Implicit profile fallback can select the exact captured query target while preserving declared and hidden route precedence. Captured 404 and 500 bodies pass through the error middleware. A missing resource still uses the configured error page. Framing headers are regenerated for the replayed representation.

Profile telemetry records the selected response status when the event is written to the outbox. Legacy telemetry sends the available capture candidate status with `status_basis: capture_candidate` before TANNER decides. Its status can differ from a generated decision, a file changing after selection, or the response the client receives. Neither path treats an event acknowledgement as proof of network delivery.

## Independent review

A separate reviewer performed a static adversarial review after the first functional tests passed. The review found unsupported 3xx navigation headers, stale framing headers, unsafe malformed header fields, profile query destinations dropped by the fallback index, third-party redirect collisions, and verification-tag mutation of an empty root capture. The corrections cover each finding. Tests exercise blocked redirects, malformed status and location metadata, framing, partial reads, an unrelated asset origin, loop and chain bounds, profile query destinations, generated route precedence, captured and generated errors, and telemetry.

Redirect sanitization and replay metadata handling are independent of acquisition. A future refresh worker could use the same schema and preparation functions, but should publish a complete snapshot atomically. The cloner's individual body writes and manifest update do not provide an atomic directory swap. Sergio's implementation was not available for inspection or testing. Compatibility remains unverified.

## Reproduction

Use the lab at `662ac40`, original SNARE `b17fdfe` and TANNER `3bc9ae2`, and extended TANNER `232a6fa`. Build or use the pinned lab images. The three extended SNARE image conditions are Sergio's `92f73e3`, Task 1 at `865f6d9`, and this branch with Task 2. Build all three with the same dependencies and tag the unchanged study, reference, aiohttp, original SNARE/TANNER, extended TANNER and OpenCanary images under each prefix. OpenCanary is part of the full lab regression run.

From the extended SNARE repository, run the matched comparison once for each prefix. Supply the lab checkout and a directory for the raw evidence.

```sh
FINGERPRINT_SOURCE_PROJECT=PREFIX python docs/response-fidelity/run-comparison.py LAB RAW_OUTPUT
```

The script uses a temporary overlay to make slashless redirects and their targets discoverable in all three runs. It runs the original cloner and the selected STANNER cloner into separate directories in the same project-owned volume. It records the hashes of the modified fixture and overlay. The original fixture and lab checkout remain intact. Each matched run includes genuine HTTP responses, original SNARE/TANNER, and the selected STANNER condition. The companion `summarize-comparison.py` combines the three clone runs with the targeted profile run and the A/B/C HTTP run from the lab. Its help lists the required paths.

Run `python -m unittest snare.tests.test_captured_response` independently, then the Task 1 resource-lookup tests and full SNARE discovery. The local HTTP tests use loopback only. In the lab, run `run-targeted-investigation.py profile` and `run-observation-expansion.py http --configuration all` with the Task 2 prefix for the existing profile and publication regressions.

## Measured results

| Request | Genuine | Task 1, matched fixture | Task 2 |
|---|---:|---:|---:|
| `/only-slash/` | 200 | 200 | 200 |
| `/only-slash` | 308 | 200 | 308 |
| `/directory/` | 200 | 200 | 200 |
| `/directory` | 308 | 200 | 308 |
| `/accepted` | 202 | 200 | 202 |
| `/go` | 302 | 200 | 302 |
| `/missing-item` | 404 | 200 | 404 |

The original Task 1 fixture was also rerun before editing and reproduced 404 for the undiscovered `/only-slash`. In the matched fixture, both redirect spellings are linked. Task 1 and Sergio's cloner followed those links and stored the terminal response under each redirect key. Task 2 returned `/only-slash/`, `/directory/` and `/asset.txt` as local destinations. All three clone runs recorded 49/49 planned observations. The candidate's correlated legacy TANNER records carried the expected captured statuses for these routes.

The matched Task 1 and Task 2 captures each held 14 entries. Stored body bytes changed from 842 to 774 and metadata from 2,028 to 2,311 bytes. One capture per condition took about 1.63 and 3.08 seconds respectively including Docker startup. These single-run timings include shared lab overhead and do not establish a performance difference. Request latency was not benchmarked.

The targeted profile run recorded 22/22 observations, including saved selections across a restart and an empty TANNER telemetry backlog after recovery. The A/B/C run collected all 480 planned observations. All 280 per-check outcome labels matched the Task 1 archive, including the known discrepancies on frozen original SNARE. Full SNARE discovery passed 82 tests with four existing skips. The lab suites passed 47 tests. New and relevant existing SNARE test modules also passed independently.

The [processed evidence](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/response-fidelity/evidence.json) records the configurations, image and source digests, exact observation counts, archive hashes and outcome comparisons. The Task 1 and Sergio runs intentionally used older images from the shared Task 2 checkout. Their running Python digests and image identities were checked against the earlier verified archives `targeted-clone-lmjuh5j6` and `targeted-clone-y2atint8` respectively. The candidate matched the working source without warnings.

This evaluation establishes HTTP fidelity for the measured fixture. Scanner detection rates and general web behaviour beyond the tested responses were outside this evaluation.
