# Integration Task 1 — shared prepared resources

## Result

The path-only refresh worker now prepares the same response triples as initial capture uses. Each resource is associated with its route key and a `(body, headers, status)` triple. Unrelated explicit `QueryRoute` objects and exact clone fallback continue to use the fidelity resolver. A request pins one snapshot and copies its selected headers before applying visitor policy or recording telemetry.

The integration is a local two-parent merge from Task 0 (`2d72f23`) and Sergio’s pinned refresh head (`2cb6c676bdc1535b5e0f4e8c5745eb0acb1b0d64`). Their common ancestor is `92f73e302f0f5032796782504ffbf9ce5df1ec8f`. The branch incorporates the refresh-specific lifecycle and storage history while retaining the fidelity implementation through `6cdfdcd`.

## Conflicts and implementation

| File | Resolution |
|---|---|
| `snare/profile.py` | Actual conflict. Kept the fidelity loader, raw-target lookup and path/handler precedence. Added a refresh-aware snapshot accessor and a path-only overlay that refuses to replace query-route groups and encoded clone identities. Explicitly configured future paths remain supported. |
| `test_cloner_get_root_host.py` | Actual conflict. Kept the scoped session mock and assertions for the fidelity first-hop, no-follow behavior. |
| `test_html_handler_get_dorks.py` | Actual conflict. Adopted the scoped response mock and kept the fidelity list-valued fixture. |
| `snare/captured_response.py`, `snare/cloner.py`, `snare/html_document.py` | The cloner and worker share source-header selection and the HTML span-edit pipeline. The crawler still owns link discovery. Refresh supplies only a local link resolver, so preparation never expands polling scope. Binary bytes skip HTML processing. Localized HTML preserves the query spelling and handles relative base references when the local path differs. |
| `snare/refresh.py` | The worker keeps conditional origin GETs, revision checks, bounded candidate retrieval, optional removal, failure retention, transaction ordering and the one-step view swap. Its entries now carry prepared triples and separate origin validators. |
| `snare/server.py`, `bin/snare` | Pins the request view, preserves first-request policy and passive public reads, and closes workers on shutdown and failed bind. Launcher retains ownership handling for both SQLite files. Existing clone and TANNER classification code retain their behavior. |
| `snare/tests/test_refresh.py`, `snare/tests/test_refresh_integration.py` | Retained the original refresh coverage and added wire parity, invalid configuration, timeout, failure retention, concurrent reads, optional removal, restart, cookie/state behavior and cancelled persistence. |

Managed resources accept fresh 200 responses and conditional 304 responses. Configured optional 404s remove their route. A required failure or unsupported status rejects the entire candidate. Originally captured redirects and non-200 responses still use the fidelity replay path. The worker does not turn a temporary origin failure into a visitor response.

## Interim cache and storage behavior

Refreshed resources use `private, no-store` and omit visitor validators. Origin ETags and dates are used only for revalidation. A normal origin 304 reuses the prepared body and headers. If it advertises incompatible representation fields, the worker performs one unconditional retrieval within the same revision check so the new metadata and body are prepared together. Initial resources outside refresh retain the complete Task 5 cache policy. If a managed route started as a passive public read, it stays passive with a session-route profile after activation, even with the interim restrictive cache policy.

SQLite keeps the existing transactional replacement and now stores an ordered effective header list in the former MIME field under a new preparation identity. Restore checks the route inventory, budget, row types, digest and allowed headers before activation. Incompatible MIME-only snapshots or invalid new rows fall back to the initial snapshot and a new poll. Cancellation waits for an in-flight write. If the disk transaction completes before cancellation, restart can restore the new state even though the interrupted process did not activate it. Existing visitor state remains in its separate outbox database.

Generation still advances for a body, MIME type or route-presence change. Other header-only activation can keep the same generation. Activation is atomic for a single selected request. Successive requests can span a valid generation change. Large candidates retain their original prepared snapshot during assembly and can temporarily hold decoded and transformed copies. The configured budget bounds candidate body bytes rather than peak process memory. [Task 0 baseline and Task 1 checkpoints](PROGRESS.md)

## Review and validation

The independent review found aliased relative-base resolution, malformed persisted JSON, changed handling of encoded clone identities and passive cookie renewal risks. Corrections preserve local base resolution, reject unsafe managed aliases, retain the base view on invalid persisted rows, and preserve passive reads. The review also led to a bind-failure cleanup guard, a cancellation regression and an independent plan for wire observations. Incomplete payloads rely on the existing aiohttp client-error rejection path. No dedicated truncated-response wire fixture was run.

| Check | Result |
|---|---|
| Independent refresh baseline | Sergio’s original refresh unit test passed in a detached checkout. |
| Final SNARE suite | 111 passed, 4 existing skips. All 12 independently executed patterns passed. |
| Lab tests | 47 passed in the historical lab and 9 in the refresh lab. |
| Loopback wire | 35/35 planned observations. All six initial/refreshed assets matched on compared bytes and representation fields. Refresh applied the expected restrictive cache policy. |
| Activation and restore | Four in-flight requests returned the previous body, then the new body became visible after activation. Failed candidates retained the original view. Restart restored generation 2, and invalid stored metadata returned to the base view. |
| Historical live TANNER | Clone 49/49 with no compared changes. Historical publication profile 22/22 with telemetry drained. A/B/C 480/480 with all 280 outcome labels unchanged from Task 6. |
| PR #6 live automatic publication | 375 HTTP records and 97 successful workflow observations. Two origin 503s, zero interrupted rounds with a visible content change, and complete matching publication content 2.82 seconds after recovery in this run. Both visitors kept distinct, stable sessions. Persisted generation 2, with zero pending events. |
| Image and cleanup | All 58 staged source/test paths matched the tested Docker image after Windows line-ending normalization where applicable. No matching temporary containers, volumes or networks remained. |

The isolated benchmark used seven samples of 2,000 calls. Median header-plus-body preparation was 13.0 µs for the binary fixture, 71.1 µs for unchanged HTML and 74.2 µs for localized HTML. One-route activation measured 0.57 µs. These fixtures were small. The timings exclude network, SQLite, TANNER and end-to-end visitor latency. The live convergence measurement is a single controlled run. Peak memory and storage cost under load were not measured.

## Reproduction and follow-up

Run from the integration checkout. Use the unchanged sibling Task 0 dependency layout, the historical lab at `662ac40f7d85bb17c228d8330662b5a9a28f5e73a32ef63f2e6b5cf8edbae29b` and the refresh lab at `1611631137ca5a3fd794bb9952dd3b3b665d79bb18e94250346f7377e2b6cde0`. Both lab repositories use SHA-256 object names. Extended TANNER is pinned at `232a6fa1e8fd7ad35317337e15bcf119624db4d5`. The validated candidate image is `sha256:2970aac53d715bd37390fe290764f5b31d45cbf07cfcffba662afe9188ca7ced`.

```sh
docker build --network none -f docs/refresh-integration/Dockerfile -t fidelity-integration1-extended-app .
docker run --rm --network none --user root --entrypoint python fidelity-integration1-extended-app -m unittest discover -s snare/tests
python docs/refresh-integration/run-live.py ../state-consistent-web-decoy ../task1-runs
```

The live driver validates its running SNARE and TANNER source and profile digests, invokes the pinned PR #6 client, and stores each attempt separately. The first attempt stopped during provenance collection before client observations. The successful retry uses an explicit Compose environment file. Its running source digest is preserved even though Git still reported the Task 0 parent during the uncommitted integration run. [Processed evidence](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/refresh-integration/task1-evidence.json) · [Live driver](run-live.py) · [Archive collector](collect-task1.py) · [Benchmark](benchmark.py)

Task 2 remains responsible for complete effective visitor validator and metadata-only update semantics, schema and generation policy. Task 3 remains responsible for refreshing explicitly configured query variants. The broader refresh acceptance policy and comprehensive research evaluation remain outside this checkpoint.
