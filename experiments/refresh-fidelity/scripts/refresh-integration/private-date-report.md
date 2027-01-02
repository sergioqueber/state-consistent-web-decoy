# Private refresh responses with a changing Date

The validated reference is Task 4 commit `246867b2c5e0b75c7cb0f8d8e8ebe8c5c58291fd`. The reference SNARE image is `sha256:20831536bd292ec5d109acfeb25689360f11aebaed98e457887321998da635d7`. The tested candidate image is `sha256:b9573922cb8559ce0e7b171c0b06411f6bea421c283aa53ce5bb6837fe968479`.

## Reproduction and change

The reference reprocessed each complete private HTTP 200. A changed origin Date also changed the persisted origin record, so the worker committed the whole snapshot even when the effective response and revision were identical. The baseline measurement reproduced both costs before the production edit.

`snare/refresh.py` still receives and validates the complete fresh response and collects the origin revision before comparing metadata. The shortcut requires both responses to be classified private by the origin-record policy and every retained origin field except Date to match. It also requires evidence from a previous preparation that the origin bytes already matched the served bytes. Equality with the freshly received bytes then makes another preparation unnecessary. The runtime flag in `snare/refresh_records.py` records this equality without storing a second body or changing SQLite records. At startup a restored body has no such proof, so the first successful fetch prepares it normally.

HTML that needs localization still goes through preparation. If the prepared bytes are identical and only private Date handling differs, the worker retains the previous origin record and skips a no-op write. Changed representation metadata, bytes, privacy and origin revisions continue through the existing candidate and commit checks. Date remains outside the effective private response policy. Public resource caching and revalidation continue to use their existing paths. The transaction that publishes a complete snapshot retains its existing schema and full-snapshot write behavior for meaningful changes.

## Measurements

The loopback fixture sent an unconditional 200 with advancing Date for each poll, using approximately 26 KiB of HTML. Each of seven repetitions started with a fresh SQLite database and performed one initial fetch followed by 20 measured polls. The table shows operation totals across 140 measured polls per cell and the median of the seven per-run median poll durations.

| Private HTML fixture | Image | HTML preparations | Snapshot writes | Median poll ms | Per-run median range ms |
| --- | --- | ---: | ---: | ---: | ---: |
| Byte-preserving | Reference | 140 | 140 | 5.371 | 5.283–5.487 |
| Byte-preserving | Candidate | 0 | 0 | 0.324 | 0.280–0.479 |
| Requires localization | Reference | 140 | 140 | 10.206 | 9.223–11.725 |
| Requires localization | Candidate | 140 | 0 | 5.120 | 3.554–5.292 |

Both images received all 140 complete origin responses for each fixture. For each fixture the prepared digest matched across images and the measured polls did not advance generation. The measurements include local HTTP and SQLite processing. They characterize the controlled worker fixture. The Task 4 common-load latency results come from refresh-disabled profiles and remain outside the scope of this change.

## Validation and limits

- The new focused test covers identical private Date-only responses, localization, language and body changes, a public-to-private and private-to-public transition, revision-only commits, snapshot restore with the listener gone, and safe recovery including a new publication. It verifies unconditional origin requests for private records and an unchanged restored view after a failed poll.
- Unittest discovery ran 124 tests with 120 passes and four existing skips. The independent refresh, storage, cache and header selection ran 22 tests.
- The standalone offline audit passed all seven slots, including conditional HEAD, reading-list continuity, deterministic expiry and recovery using the restored origin validator.
- The pinned live TANNER run `refresh-task1-34adc0cb9c8a` matched all 15 query and session probes plus three path-only conditional probes. It verified distinct visitors, restart continuity and an empty outbox. The origin produced two interruption 503s with zero visible partial-publication rounds. Provenance inspection reported no warnings.
- The image audit matched all 63 staged source, launcher and test blobs. Task 4's committed reports and historical evidence were preserved.
- The optimization is limited to responses already classified private by the existing origin-record policy. HTTP transfer and validation are still required. Transformed HTML keeps its preparation step, and restored snapshots need one full preparation to establish the equality flag. The benchmark excludes wider production workload or scalability claims.

## Reproduction

Run from the SNARE checkout with the validated Task 4 image available locally. The [pinned archive](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/README.md) preserves the original `private-date-runs` benchmark and validation files.

```powershell
docker build --network none --build-arg BASE_IMAGE=fidelity-integration3-extended-app -f docs/refresh-integration/Dockerfile -t fidelity-private-date-extended-app .
$measure = (Resolve-Path docs/refresh-integration/measure-private-date.py).Path
docker run --rm --network none --mount "type=bind,source=$measure,target=/measure.py,readonly" --env PYTHONPATH=/app --entrypoint python fidelity-integration3-extended-app /measure.py
docker run --rm --network none --mount "type=bind,source=$measure,target=/measure.py,readonly" --env PYTHONPATH=/app --entrypoint python fidelity-private-date-extended-app /measure.py
docker run --rm --network none --user root --entrypoint python fidelity-private-date-extended-app -m unittest discover -s snare/tests
python docs/refresh-integration/run-live.py ../state-consistent-web-decoy ../private-date-runs --schema 2 --queries --snare fidelity-private-date-extended-app --tanner fidelity-integration3-extended-tanner --study fidelity-integration3-study
```
