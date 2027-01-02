# Task 5 — HTTP cache fidelity

Task 4 dropped cache fields during capture and offered no conditional processing on either replay path. The HTTP client can decode a resource and the cloner can rewrite it before saving. An origin validator attached to the original bytes can therefore be invalid for the selected STANNER representation. [RFC 9110 §13](https://www.rfc-editor.org/rfc/rfc9110.html#section-13), [RFC 9111 §5](https://www.rfc-editor.org/rfc/rfc9111.html#section-5)

## Policy and lifecycle

| Response class | Replay policy |
|---|---|
| Public captured 200, static or HTML | Eligible when supported freshness, expiration or validator metadata supplies a positive signal. An identity response with compatible representation fields can preserve a valid origin ETag and reliable Last-Modified. |
| Transformed HTML, decoded coding or changed representation fields | Replace the source validator with a strong digest-based tag when the source offered a valid validator. Omit origin modification time. |
| Mutable publication profile | Prepare each edition and bind its validator to the selected bytes and representation fields. Eligible assets revalidate. Omit Last-Modified and Expires because the edition marker can change while source timestamps stay equal. |
| Private, credentialed, origin cookie-bearing or unsupported variation | Enforce a restrictive policy and omit validators. |
| Session state, preview and explicit emulation | Explicit no-store takes precedence. Captured eligibility does not propagate through a generated template. An explicit first-request session policy takes precedence over caching for that profile. |
| Redirects, captured errors, non-retrieval methods, older manifests | Prepared cache fields apply to eligible retrievals. Earlier captures require no migration. |

Supported policies include public, no-cache, no-store, private, max-age, s-maxage and must-revalidate, with conservative fallback for qualified or unsupported policies. No-cache allows storage with revalidation. No-store forbids storage. Immutable content cannot be established from one capture. Age is omitted. Known stale freshness or expiration is downgraded to revalidation. A future Expires deadline remains absolute across restarts and supersedes relative freshness on replay. Without an absolute deadline, supported fresh relative lifetimes describe the local snapshot; they do not track origin freshness after capture. Accept-Encoding variation can be reduced to the one identity representation STANNER serves. Other Vary dimensions are unsupported.

The optional cache mapping in each captured entry holds the effective fields plus a SHA-256 digest binding the body to Content-Type, Content-Language and Content-Disposition. Invalid or mismatched replay records fall back to private no-store. Cloning derives the record after HTML rewriting and decoding. Profile snapshots prepare records on load. The legacy path memoizes the result per opened capture file identity and manifest entry. Unchanged files do no new validator hashing.

Conditional GET and HEAD use weak comparison for If-None-Match and give that header precedence over If-Modified-Since. If-Match uses strong comparison and takes precedence over If-Unmodified-Since. A failed supported prerequisite returns 412. Malformed or excessive lists are ignored without falling through to a lower-priority date. Non-ASCII entity-tag values are conservatively omitted or ignored. A 304 is empty and carries the selected cache fields. Profile telemetry records the actual status. A session-route profile associates known visitors without renewing or creating their session on public asset reads. Cache-eligible legacy retrievals suppress client cookie emission, while TANNER can still allocate session state internally. Legacy TANNER telemetry records the explicitly labelled capture candidate before its decision. STANNER cannot know the eventual replay status at that point.

A future refresh worker should stage bodies and manifests in a new bundle, prepare and verify that bundle, and atomically switch the published snapshot. A legacy reader checks file identity during a read and verifies new identities against the manifest. The same-path fallback on mismatched metadata is private no-store. This check is not an atomic multi-file publication protocol. Arbitrary concurrent in-place rewrites were not validated. A new manifest that accurately describes changed bytes can still repeat an incorrect source ETag or a second-precision modification timestamp. Refresh should compare old and new representations and replace repeated validators when they become ambiguous. Sergio’s worker was unavailable for inspection. This task covers visitor requests against the served snapshot. Origin polling, origin revalidation, Range, content negotiation and query variants are outside the implementation.

## Reproduction

The starting SNARE checkpoint is `5e0d02a56b5200b4afdabfa15874265228ab4801`. Earlier checkpoints are `865f6d9`, `d7534a4` and `3159b0f`. The lab is pinned at `662ac40`, original SNARE and TANNER at `b17fdfe` and `3bc9ae2`, Sergio’s SNARE baseline at `92f73e3`, and extended TANNER at `232a6fa`. Prior conditions and their archives are documented in the [Task 4 results](../header-fidelity/README.md).

Mount [measure.py](measure.py) at `/measure.py` in the matching Task 4 and Task 5 SNARE runtime images. Execute `python /measure.py` with Docker networking disabled. Both the genuine fixture and actual STANNER HTTP application start on loopback. A fixed TANNER replay decision isolates the cache policy. The candidate lab runs use live TANNER and the existing [matched clone driver](../response-fidelity/run-comparison.py). The command below assumes the pinned images carry the same source project prefix.

```sh
export FINGERPRINT_SOURCE_PROJECT=fidelity-task5
python -m unittest discover -s snare/tests
python docs/response-fidelity/run-comparison.py LAB RAW_OUTPUT
cd LAB
python experiments/fingerprintability/run-targeted-investigation.py profile
python experiments/fingerprintability/run-observation-expansion.py http --configuration all
```

[benchmark.py](benchmark.py) isolates hashing, metadata preparation and ordinary and conditional decisions. Its numbers exclude capture retrieval, filesystem calls, TANNER, HTTP, Docker startup and application costs.

## Measured results

| Matched wire scenario | Genuine fixture | Task 4 | Task 5 |
|---|---|---|---|
| Public initial and repeat | 200, stable origin tag | 200, ETag omitted | 200, same tag as genuine |
| Conditional GET, HEAD and date | 304 on all three | 200 on all three | 304 on all three |
| Transformed HTML and revalidation | 200 with origin tag, then 304 | 200 then 200 | 200 with local tag, then 304 |
| Private initial | 200, private no-store | 200, origin policy omitted | 200, private no-store |
| Unchanged asset after STANNER restart | 304 on equivalent repeat | 200 | 304 |
| New capture with previous, then current tag | 200 then 304 | 200 then 200 | 200 then 304 |

The genuine service remained running for the restart comparison. The replacement fixture performs two explicit captures and starts a fresh reader for the second bundle. The profiled test separately exercises changing an existing application edition marker. These experiments measure response behavior on the supplied sequences. Aggregate detector effectiveness requires detector-specific runs.

The matched wire fixture collected 11/11 rows per service and checkpoint. Task 5 matched all genuine status outcomes, including six empty 304 responses. The replacement returned 200 to the prior tag and 304 to the new tag. The clone regression completed 49/49 rows with live TANNER. The only change in the compared fields was that STANNER served `public, max-age=60` and `"asset-v1"` on the captured asset. All compared status, location, media type and body outcomes agreed with Task 4. The profile completed 22/22 rows, collected telemetry and drained to zero pending events. The A/B/C HTTP run completed 480/480 observations, and all 280 outcome labels matched Task 4. This run covers the existing HTTP observation suite. Nuclei and Honeydet were not rerun.

The independent review found inconsistent legacy cookie behavior across 200 and 304, bypass of the profile's explicit first-request policy, loss of absolute expiration after restart, literal-only private policy checks and memo retention across manifest replacement. The final implementation addresses those findings, and the limitations of trusting reused source validators are described above. The full SNARE suite passed 100 tests with four existing skips. Ten relevant test groups passed independently. All 47 lab tests and all four effective Compose models passed. The test-specific containers, networks and volumes were removed.

The [processed evidence](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/cache-fidelity/evidence.json) includes the response sequences, manifest samples, comparison counts, timing samples, image identities and fixture hashes. Reproduce the aggregation with [collect-evidence.py](collect-evidence.py) and the [pinned raw archive](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/README.md). The run IDs are listed in [PROGRESS.md](PROGRESS.md). Docker 29.9.3, Compose 5.7.1, Python 3.10.22 and aiohttp 3.12.15 were used.

## Measured processing cost

The stored manifest grew from 875 to 1,342 bytes per capture in the wire fixture, an increase of 467 bytes. This counts JSON only. The cloner uses the same captured bodies and adds a cache record only where source metadata is applicable.

| Body size | Capture median | Load verification median | Ordinary decision median | Matching decision median |
|---|---:|---:|---:|---:|
| 1 KiB | 14.76 µs | 6.53 µs | 3.29 µs | 7.63 µs |
| 64 KiB | 46.49 µs | 41.34 µs | 2.90 µs | 7.69 µs |
| 1 MiB | 600.97 µs | 588.42 µs | 3.54 µs | 7.32 µs |

These are seven isolated timing samples with 2,000 operations per sample in the final Task 5 image. Capture and load verify the body once; request decisions reuse the prepared metadata. The evidence includes traced Python allocation measurements per isolated call. End-to-end latency, CPU usage, process memory, and live refresh cost were not measured under controlled repeated load.
