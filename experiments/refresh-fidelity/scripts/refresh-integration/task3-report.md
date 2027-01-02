# Integration Task 3 — Query-dependent automatic refresh

## Configuration and response selection

Task 2 could replay captured query variants, but the refresh configuration admitted only path keys and activation replaced entire path entries. Task 3 extends the same local-to-origin map. For example, an operator can configure:

```json
{
  "origin": "http://refresh-origin:8000",
  "version_header": "X-Source-Revision",
  "resources": {
    "/docs": "/documentation",
    "/docs?lang=en&version=2": "/documentation?edition=2&locale=en",
    "/docs?version=2&lang=en": "/documentation?locale=en&edition=2",
    "/docs?preview": "/documentation?preview"
  },
  "optional_routes": ["/docs?preview"]
}
```

Both sides are explicit targets. Refresh sends each configured origin target as written, with redirects disabled. The visitor never supplies a value to the poller. Parameter order, repeated fields, empty and missing values, plus, valid percent escapes and escape case are identity-bearing. Use percent-encoded UTF-8 for Unicode query input. Configured bare `?`, malformed escapes, fragments, ambiguous encoded local paths and non-origin-relative source targets are rejected. The capture transport still drops a bare trailing `?` on outgoing requests. Existing replay can distinguish it when the incoming request and manifest contain it.

Managed queries overlay explicit or clone-backed `QueryRoute` entries. The raw path must match a managed query declaration. An explicitly prepared route retains its original decoded-path dispatch for captured and default responses. Clone fallback retains its limited legacy aliases and does not treat an encoded path separator as an ordinary slash. Unmanaged captured variants keep their own bodies, redirects and statuses. Unknown queries follow the route's existing default or return 404 if there is none. An absent optional query has its own 404 with `Cache-Control: no-store`. This preserves the distinction between an unknown query and a declared variant that the origin removed. A path-only refresh declaration still cannot replace an existing query group unless that path also has explicit managed query declarations. Session, emulation, hidden and error-route protections apply before refresh. Future public resources may still be declared.

Each target has its own origin record and prepared response. An unchanged conditional poll reuses prepared bytes. Local GET and HEAD evaluate the selected representation's effective ETag, and incompatible variants can receive different tags even when the origin's own tags are unsuitable for visitor use. An unchanged representation can share an effective tag with an equivalent variant. Managed visitor Last-Modified remains omitted. Shared HTML preparation localizes self-links and uniquely mapped origin query links. A link to an ambiguous origin-query alias retains its origin-relative target. Configuring several local targets for the same source is allowed, and each counts as a separate poll entry.

The worker remains serial and stages a whole candidate. A required failure, inconsistent revision, bad metadata, exceeded body budget or failed persistence keeps the prior view. A query-only response change can advance snapshot generation. The existing publication-edition rule still evaluates the path-only managed representations. A revision can change independently of either counter. Version 2 SQLite storage retains its table layout, inventory and path-only identity. The `path` column stores the full target for query entries. Visitor state is kept in its existing separate database.

## Verified results

| Check | Result |
| --- | --- |
| Task 2 replay and refresh baseline | Eight tests passed. Captured queries could replay and query refresh configuration was rejected. |
| Stage 2 query wire fixture | 60/60 visitor slots and 60 exact target and status correlations with the local TANNER test double. The fixture identified actual origin targets at the aiohttp listener. |
| Stage 3 independent review | Fixed clone fallback for encoded path aliases, Task 2 decoded Unicode path compatibility, and HTML peer links with different local and upstream query names. Added a no-store policy for absent optional queries and strengthened evidence completeness, offline and concurrency checks. |
| Full and focused test suites | 119 SNARE tests passed with four existing skips. All 13 focused groups and 56 lab tests passed. |
| Path-only wire and cross-image compatibility | 49/49 path-only wire slots. A fresh Task 2 image wrote a v2 snapshot that Task 3 restored with the origin unreachable and the identity, effective body and both validators unchanged. |
| Historical A/B/C | 480/480 observations. All 280 comparison outcomes matched Task 2. |
| Historical clone and publication | 49/49 clone observations matched Task 2. Publication collected 22/22 and drained the outbox. |
| Live pinned TANNER and refresh origin | 15/15 query and reading-list probes correlated by ID, exact target and effective status, plus three path-only validator probes. The origin logged 22 query requests, including 19 conditional 304s. Two interrupted-origin 503s produced zero rounds with partial visible publication. The returning visitor kept the saved edition after restart and the fresh visitor did not inherit it. The outbox drained to zero. |

The loopback fixture exercised a blocked concurrent poll, exact configured variants, unknown fallback, retained captured redirects, cross-variant conditional reads, a metadata-only update, required 404 and 503, inconsistent revisions, budget rejection, optional removal and reappearance, and complete origin unavailability during restart. All configured targets had an offline check, including the absent optional variant. The cache and persistence suites separately exercised corrupted rows, transactional rollback, cancellation and private-response policy. The live study verified query probes after publication and restart. The query fixture used distinct existing Flask paths behind the declared origin queries. Single-variant and metadata-only updates were controlled in the loopback fixture. Per-request consistency was verified during a blocked poll. Multi-request transactional consistency and response behavior behind a shared intermediary cache were outside the fixture.

## Measured costs

The worker issues one request per declared target on a normal cycle. A 304 that cannot safely identify retained bytes may add one unconditional request for that target. The 18-target controlled cycle sent 18 initial origin requests. Unknown visitor queries added none. SQLite persistence rewrites the full snapshot when relevant state changes. The controlled benchmark took seven samples per operation and used approximately 64 KiB per prepared body.

| Configured variants | Median exact lookup | Median conditional lookup | Median persist | Median restore | SQLite file |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 0.75 µs | 6.65 µs | 4.97 ms | 0.31 ms | 80 KiB |
| 8 | 0.76 µs | 8.37 µs | 7.53 ms | 1.55 ms | 528 KiB |
| 24 | 0.76 µs | 9.80 µs | 12.44 ms | 5.34 ms | 1,564 KiB |

Traced Python restore peaks were approximately 72, 535 and 1,592 KiB. Tracing covers Python allocations during restoration and excludes SQLite native allocations, network traffic and total process memory. The benchmark excludes HTTP round trips and application load. End-to-end performance and the combined research evaluation remain Integration Task 4 work.

## Reproduction and provenance

Run from the integrated SNARE checkout. The starting checkpoint is `499cb741af095bce5884c00671e7666557e7cb0d`. Use extended TANNER `232a6fa1e8fd7ad35317337e15bcf119624db4d5`, historical SHA-256 lab `662ac40f7d85bb17c228d8330662b5a9a28f5e73a32ef63f2e6b5cf8edbae29b` and refresh SHA-256 lab `1611631137ca5a3fd794bb9952dd3b3b665d79bb18e94250346f7377e2b6cde0`. The final candidate image was `sha256:20831536bd292ec5d109acfeb25689360f11aebaed98e457887321998da635d7`. Historical Docker experiments used image `sha256:978637f085a46cc54fc5ca08d396a2bef1511e48d7e13b841db84ef28f7bf7eb`. All 24 staged runtime files matched both images. The final image also matched all 62 staged source, launcher and test files, with 54 Windows line-ending normalizations.

```sh
mkdir -p ../task3-runs
docker build --network none --build-arg BASE_IMAGE=fidelity-integration2-extended-app \
  -f docs/refresh-integration/Dockerfile -t fidelity-integration3-extended-app .
docker run --rm --network none --user root \
  --mount "type=bind,source=$PWD/../task3-runs,target=/evidence" \
  -e SNARE_QUERY_EVIDENCE=/evidence/query-wire-final.json \
  -e SNARE_REFRESH_REPORT=/evidence/targeted-final.json \
  --entrypoint python fidelity-integration3-extended-app -m unittest discover -s snare/tests
python docs/refresh-integration/verify-image-tree.py fidelity-integration3-extended-app
python docs/refresh-integration/run-live.py ../state-consistent-web-decoy ../task3-runs \
  --schema 2 --queries --snare fidelity-integration3-extended-app \
  --tanner fidelity-integration3-extended-tanner --study fidelity-integration3-study
```

Tag the existing Task 2 control images `study`, `reference-app`, `aiohttp-app`, `snare-app`, `tanner`, `extended-tanner` and `opencanary-app` with the `fidelity-integration3-` prefix. In the clean historical lab use `FINGERPRINT_SOURCE_PROJECT=fidelity-integration3` and the existing `experiments/fingerprintability/run-observation-expansion.py http --configuration all` and `run-targeted-investigation.py profile` entry points. Run `python docs/response-fidelity/run-comparison.py ../historical-fidelity-lab ../task3-runs` from SNARE with the same environment variable. The historical Windows runs used lowercase temporary project-name characters. For the v2 audit, bind-mount `verify-task3-compatibility.py` and the same output directory into two network-disabled containers. Run `write /evidence/task2-snapshot` with the Task 2 image and `restore /evidence/task2-snapshot` with Task 3. Set `PYTHONPATH=/app` for mounted scripts, including `benchmark-task3.py`. Use `collect-task3.py --help` for the processed evidence command.

Raw live provenance, Compose settings, origin requests, visitor headers and hashes, TANNER event matches, and stderr are preserved in the [pinned archive](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/README.md) under run ID `refresh-task1-29fa9169f17d`. The progress record lists initial failed attempts and final archive names. The collector verifies planned slots, checks the historical comparisons, and records the image audits and benchmark samples. [Progress record](PROGRESS.md) · [Processed evidence](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/refresh-integration/task3-evidence.json)
