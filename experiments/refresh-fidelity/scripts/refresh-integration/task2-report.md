# Integration Task 2 — Validators and persistent snapshots

## Result

Task 1 retained origin validators for polling and applied private no-store to every refreshed visitor response. Task 2 separates the two lifecycles and gives eligible refreshed public resources the existing fidelity publication cache policy. The refresh path is still operator-declared and path-only. It accepts 200, valid conditional 304 and configured optional 404 under the existing failure rules.

| Record | Purpose |
|---|---|
| Origin metadata | A bounded, ordered field list carries upstream validators, representation inputs and cache inputs. A flag records sensitivity without storing origin cookie or authentication values. Polling uses eligible origin ETags or reliable origin modification dates. |
| Effective representation | The prepared body, status, allowed headers and a digest over its bytes and representation fields. Task 5's cache-policy and conditional-response code handles visitor GET and HEAD after selecting the representation. |
| Snapshot context | A committed origin revision, a local generation for visible representation changes, and the inherited application edition. Each request uses one selected view. |

Managed public representations revalidate using no-cache. A valid origin ETag or reliable modification date can yield a digest-bound effective ETag for identity, localized HTML and decoded compressed content. An upstream tag change can leave the effective tag unchanged. Managed mutable resources omit effective Last-Modified, Expires, Age and unsupported Vary. Resources with no adequate public signal stay restrictive. Private and no-store origin responses remain restrictive, and first-request profiles continue to enforce their session policy. Unmanaged resources retain their existing validator and Last-Modified behavior.

## Origin revalidation and consistency

A 304 needs an eligible retained response and a conditional request actually sent to that origin. Supported fields present in the 304 replace their counterparts. Omitted fields are retained. A conflicting tag, a contradictory date on an IMS-only poll, changed coding or changed Content-Type triggers one unconditional fetch under the same revision consistency check. A rejected fetch leaves the previous complete view active. A language or disposition change can recalculate the effective digest on existing prepared bytes. Cache-only changes reuse the bytes and existing representation digest. Date-only updates with unchanged validator admissibility keep the prior record. They do not restart effective freshness or cause SQLite body rewrites.

Origin revalidation is skipped when response privacy depends on cookies or authentication, when it has a no-store directive, or when its variation is unsupported. Ineligible source validators do not become visitor validators. The configured origin client has no cookie jar state, and the worker sends the configured source target instead of forwarding visitor requests. [HTTP conditional semantics](https://www.rfc-editor.org/rfc/rfc9110.html#section-13) · [Origin validation and 304 metadata](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.4)

The local generation advances when the effective view changes, including supported header or cache-policy changes. The inherited publication edition advances for body, Content-Type or route-presence changes. Origin revision can advance independently of both. The reading-list operation still uses the application edition. SNARE's outbox includes the request target, selected managed resource, status, generation, origin revision and edition. The full TANNER local event log preserves these fields. Its Redis session summary still uses the existing smaller field set.

## Persistence

The `refresh_snapshot_v2` and `refresh_resources_v2` tables are separate from the original refresh tables and `events.sqlite`. Rows contain the effective body, prepared status and headers, representation digest, bounded origin fields and a privacy marker. There is one prepared body per route. Task 2 does not persist a second copy of the pre-transformation body. An incompatible metadata update obtains fresh bytes before preparation.

The versioned identity covers refresh configuration, managed base paths, bodies, statuses, effective headers and application context. Restore uses one SQLite read transaction for context, inventory, bounds and rows. It verifies a checksummed complete inventory, including absent optional entries, and regenerates effective fields from the validated origin record and prepared bytes. Digests detect inconsistent local records. The SQLite file remains trusted operator storage. Validation never activates a partial view.

Sergio's original and Task 1 rows are left intact and ignored by Task 2. Invalid, stale or incompatible v2 records also fall back to the initial snapshot and a fresh poll. If the origin is unavailable, the initial snapshot remains available. An unreadable database can require operator repair because a valid poll still needs a successful commit to activate. Visitor state is unaffected by refresh schema invalidation. The writer commits metadata and bodies before publishing the in-memory view. If cancellation occurs after SQLite commits, restart can see the new committed view even if the interrupted process retained the previous one. Failure before commit does not activate the candidate.

## Implementation and review

| File | Purpose |
|---|---|
| `snare/cache_policy.py` | Reused publication cache policy and shared validator validity checks. |
| `snare/refresh_records.py` | Separated bounded origin inputs from effective prepared responses. Supports safe metadata-only reuse. |
| `snare/refresh_storage.py` | Versioned transactional rows, snapshot identity, bounds, integrity, coherent restoration. |
| `snare/refresh.py`, `snare/server.py` | Origin polling, candidate transitions, generation and request telemetry. |
| `snare/tests/test_refresh*.py` | Wire and storage regression tests, including private policy, conditional GET/HEAD, recovery, cancellation and WAL interleaving. |

Independent review found a missing explicit restore read transaction, cancellation that could be replaced by a failed asynchronous write, unreliable origin modification dates, contradictory IMS-only 304s and oversized restore-context reads. It also identified Date-only persistence churn. Each finding was corrected. The reviewer distinguished full TANNER local event records from its reduced Redis session summary. The live fixture checks the former without changing TANNER. [Progress record](PROGRESS.md)

## Measured results

| Check | Result |
|---|---|
| Before and after | Task 1 collected 35/35 planned slots. Task 2 collected 49/49. The six common refreshed resources had identical status and body digests. Five moved from private no-store to no-cache with an effective ETag. The cookie-bearing compressed fixture stayed private no-store. A separate public compressed fixture received a digest-bound identity validator. |
| Visitor preconditions | The baseline public wildcard returned 200. Task 2 returned 304. Targeted requests also verified weak and multiple tags, empty HEAD 304, origin-tag rotation, an old tag after body replacement, privacy changes on 304, conditional restart and first-request cookie issuance. |
| Failure and restoration | Rejected candidate, timeout and injected write failure kept the previous complete view. Warm restore retained the effective tag while a required origin resource failed. SQLite WAL and cancellation tests verified coherent restore and both successful and failed in-flight writes. |
| Final test suites | 117 SNARE tests passed, with four existing skips. All 13 independent groups passed. The two lab suites passed 56 tests in total. |
| Historical regressions | Clone 49/49 with no compared changes. Profile 22/22 and outbox drained. A/B/C 480/480 with all 280 compared outcomes unchanged. |
| Live refresh and TANNER | 311 publication HTTP observations and 81 workflow observations, plus three conditional visitor probes. Three origin 503s caused zero interrupted rounds with a visible update. In this run the publication converged 4.41 seconds after recovery, with both visitor sessions retained. TANNER recorded 200, GET 304 and HEAD 304 with generation 3, edition 2 and origin revision 2. Outbox pending count finished at zero. |
| Provenance and cleanup | All 61 staged package and launcher paths matched the final image after Windows line-ending normalization where applicable. No Task 2 containers, networks or volumes remained. |

Seven repeated isolated samples gave medians of 22.9 µs for unchanged 304 field processing, 39.2 µs for a metadata-only update and 61.9 µs for a new effective validator. Eight roughly 64 KiB prepared bodies totalled 524,272 bytes, and the SQLite file occupied 540,672 bytes. Median transaction and restore times in the fixture were 13.33 ms and 1.06 ms. These measurements exclude the origin network, visitor latency and application load. The live recovery time is a single controlled run. Peak memory and controlled end-to-end performance remain unmeasured.

Passive public GET and 304 responses do not renew an existing visitor's 75-second idle deadline. The original state and cookie expiration behavior therefore still applies to long sequences of passive reads. The fixtures verified suppression of renewal and retained reading-list state over the measured interval. They did not measure long-idle expiration.

The resumption audit reused implementation commit `716aa0713d5affa1c3120ff7643438d4e7c06c9d` and its exact validated image. All seven planned slots completed with the origin listener stopped before restart. The restored body, effective ETag, conditional HEAD and reading-list state remained correct. After the origin returned, polling sent the stored origin ETag and a visitor still received 304 with the same effective ETag. Injecting an expired idle deadline produced an anonymous 304 without a cookie. This verifies expiry handling without measuring real elapsed idle time. The existing processed evidence regenerated byte for byte. [Supplemental audit fixture](verify-offline-task2.py) · [Supplemental evidence](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/refresh-integration/task2-offline-evidence.json)

## Reproduction

Run from the integration checkout with the established sibling layout. Source pins are Task 1 `a7d36854b68a79f7814fc010163011f927fbfa5c`, historical SHA-256 lab `662ac40f7d85bb17c228d8330662b5a9a28f5e73a32ef63f2e6b5cf8edbae29b`, refresh SHA-256 lab `1611631137ca5a3fd794bb9952dd3b3b665d79bb18e94250346f7377e2b6cde0` and extended TANNER `232a6fa1e8fd7ad35317337e15bcf119624db4d5`.

```sh
docker build --network none --build-arg BASE_IMAGE=fidelity-integration1-extended-app \
  -f docs/refresh-integration/Dockerfile -t fidelity-integration2-extended-app .
docker run --rm --network none --user root --entrypoint python fidelity-integration2-extended-app \
  -m unittest discover -s snare/tests
python docs/refresh-integration/run-live.py ../state-consistent-web-decoy ../task2-runs \
  --schema 2 --snare fidelity-integration2-extended-app
docker run --rm --network none --user root \
  --mount "type=bind,source=$PWD/docs/refresh-integration/verify-offline-task2.py,target=/audit.py,readonly" \
  --env PYTHONPATH=/app --entrypoint python fidelity-integration2-extended-app /audit.py
```

The historical YAML and fixture code remain unchanged. The live driver uses the pinned PR #6 origin/client, compares running source digests and profile hashes, and correlates three conditional-sequence requests with TANNER local-log events before teardown. Separate archives record the Task 1 baseline and Task 2 result. [Collector](collect-task2.py) · [Benchmark](benchmark-task2.py)

The final candidate image was `sha256:d68b35f390c82f796cfc2a28986f93223fbf3cb06f4d3e449e4347e5bf00404e`. The live archive records the running source digests and profile hashes. The [pinned archive](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/README.md) contains the raw artifacts named in the progress record. [Processed evidence](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/refresh-integration/task2-evidence.json)

## Remaining work

Query variants remain supported for independently captured replay. Query-dependent polling and the comprehensive performance and research evaluations are separate tasks. Managed dates are deliberately conservative. Large transactions still rewrite the full versioned snapshot when relevant state changes. No detector-specific evaluation was added.
