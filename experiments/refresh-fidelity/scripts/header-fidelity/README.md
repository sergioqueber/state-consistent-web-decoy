# Task 4 — HTTP response header fidelity

## Root cause and implementation

Task 4 extends `3159b0f`. The cloner already removed origin lengths, dates, content encodings and some cache headers. aiohttp decoded gzip before STANNER stored the body, while its response object still carried the origin's encoding header. Task 3 therefore already sent decoded bytes with a new length in the measured case. Its handling was inconsistent across response paths. Legacy replay and generic error handlers could still reuse origin cookies, origin-specific headers, connection fields, and stale validators that survived capture. Profile replay already excluded captured cookies, but legacy emulation copied its template's headers separately.

The shared policy in `response_headers.py` validates names, values, field counts and sizes, applies `Connection` nominations case-insensitively, and selects representation metadata. Capture uses the policy before persisting headers. Ordinary replay and prepared profile assets use the same policy for imported manifests. Generic error and emulation paths apply it to captured templates, while explicitly generated application state, session cookies, methods, and valid emulation header overrides retain their precedence.

| Field | Task 4 policy |
|---|---|
| Content-Type | Preserve a valid, unambiguous media type and charset. Use the existing legacy field when present and eligible. Generated UTF-8 text declares UTF-8. |
| Content-Language | Preserve valid values separately and in their input order. |
| Content-Disposition | Preserve a single inline or attachment directive for an eligible body, with an optional safe filename. Ambiguous parameters and path-like filenames are excluded. |
| Server | Preserve a single simple product banner. An explicit STANNER override takes precedence. Comments and ambiguous values are excluded. |
| X-Content-Type-Options, X-Frame-Options | Preserve recognized fixed policy tokens. Origin-bound policies, including CORS and CSP, are excluded. |
| Content-Length, Date, Connection, Transfer-Encoding | aiohttp supplies framing and dates for the actual response. Hop-by-hop fields and their nominated fields are excluded. |
| Content-Encoding | Capture requests identity. If the origin still sends a single gzip or deflate coding, the capture client decodes it and STANNER serves the decoded bytes. Unsupported codings are skipped. Explicitly coded imported bodies with unknown representation are rejected. |
| Content-Range | Preserve a valid single range when the recorded identity-body length agrees. Unsupported multipart or encoded partial captures do not receive a successful replay verdict. |
| Location | Task 2 local first-hop policy. Redirects replay with an empty body. |
| Set-Cookie and authentication fields | Origin cookies and credential or authentication fields are excluded. STANNER alone issues its session cookie. Origin 401 and 405 statuses can retain their status while source challenges and method declarations are omitted. Explicit application method checks still supply their own Allow. |
| Cache-Control, ETag, Last-Modified, Expires, Vary, Age | Source fields are neither emitted nor newly retained. Task 5 will need fresh or verified representation metadata. Explicit profile no-store survives. |
| Unrecognized fields, link and routing hints | Excluded from captured responses. A snapshot cannot establish that these fields are safe or accurate locally. |

The manifest format remains the existing ordered list of header mappings with optional legacy `content_type` and `status` fields. Legacy syntax does not require migration. Per-entry header bounds apply during capture and replay. Whole-file JSON loading remains bounded by the supplied snapshot, which is an operator input. The manifest is now published by atomic replacement following a successful crawl. That protects readers from partial JSON writes. It does not make separate body updates atomic. A refresh worker should stage and publish body and metadata together, and run the same policy when preparing a snapshot. Sergio's refresh implementation was unavailable for inspection or testing.

Generated error pages and emulation templates do not serve opaque coded artifacts, and the filesystem lookup confines imported body paths to the capture directory. Optional index verification markup uses the stored encoding. Cookie isolation is independent of request forwarding and TANNER telemetry. Header casing and ordering reflect the captured field list and aiohttp's handling. No custom wire serializer was added.

## Review and reproduction

An independent reviewer inspected the implementation after the first wire test passed. The review found remaining coded-body paths in generic 404, emulation and imported redirects, malformed MIME parameter handling, and body-path containment gaps. The fixes cover those paths. The review also called out intentionally omitted source 401/405 headers and the limits of per-entry validation.

Use the pinned lab at `662ac40`, original SNARE `b17fdfe` and TANNER `3bc9ae2`, Sergio's SNARE `92f73e3`, and extended TANNER `232a6fa`. Task 1 at `865f6d9`, Task 2 at `d7534a4` and Task 3 at `3159b0f` remain independently evaluable. The candidate uses the same pinned runtime dependencies. The earlier comparison archives retain all preceding deployments.

Mount [measure.py](measure.py) into each of the Task 3 and Task 4 SNARE images and run it with `python` and Docker `--network none`. It starts the genuine origin and actual STANNER HTTP server on loopback. A fixed TANNER decision stub isolates header policy. The fixture's cookie and infrastructure values are synthetic. Each run records the same eight first-hop observations, the captured manifest, raw header name/value pairs and body digests.

The lab's [matched driver](../response-fidelity/run-comparison.py) runs the genuine and original controls alongside the candidate with live TANNER. Use the Task 4 source-image prefix and the lab at `662ac40`.

```sh
FINGERPRINT_SOURCE_PROJECT=PREFIX python docs/response-fidelity/run-comparison.py LAB RAW_OUTPUT
python -m unittest snare.tests.test_response_headers
python -m unittest discover -s snare/tests
```

In the lab, run `run-targeted-investigation.py profile` and `run-observation-expansion.py http --configuration all`. Run [benchmark.py](benchmark.py) and `measure.py` together in the same mounted directory in each image. The benchmark isolates header capture and preparation without HTTP, files, Docker startup, or application latency.

## Measured results

| Wire observation | Genuine fixture | Task 3 | Task 4 |
|---|---|---|---|
| `/gzip` Content-Type and languages | Windows-1252 HTML, `es` and `en` | Same | Same, with separate language fields |
| `/gzip` coding and GET/HEAD length | gzip, 81 bytes | Identity, 45 bytes | Identity, 45 bytes |
| `/gzip` Date | Fixed origin date | Generated | Generated |
| `/gzip` Last-Modified and Vary | Present | Replayed | Excluded |
| `/gzip` Cache-Control, ETag and Expires | Present | Omitted | Deferred |
| `/gzip` Set-Cookie | Origin fixture cookie | Origin cookie and STANNER session | STANNER session only |
| `/gzip` auth, CORS and private fixture fields | Present | Replayed | Excluded |
| `/nominated` origin connection fields | Connection nominates the language and internal field | Nominated fields leaked through after Connection was removed | Nominated fields excluded |
| `/asset` Content-Disposition | Attachment with `asset.bin` | Same | Same |

Both wire runs completed eight planned observations. The compressed response was decoded and its absolute link localized before replay. Its HEAD response advertised the same length as the corresponding decoded GET and carried no body. The stored manifest shrank from 1,840 to 1,502 bytes in this fixture. Those are JSON bytes and exclude stored bodies.

The matched clone runs recorded 49/49 observations and agreed on the compared status, location, media type and body digests. The targeted profile run recorded 22/22 and drained the telemetry queue. The A/B/C run collected all 480 planned observations. All 280 per-check outcome labels matched Task 3. Full SNARE discovery ran 92 passing tests with four existing skips. The lab suites passed all 47 tests, and the relevant SNARE modules passed independently.

The [processed evidence](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/header-fidelity/evidence.json) contains the wire comparisons, raw archive references, image and source digests, and timing samples. Actual session values are redacted in the processed comparison. These measurements establish response consistency and the effect of the replay policy. Detector effectiveness was outside this evaluation.

## Processing cost

Seven samples of 2,000 operations each were run in each pinned image. Median capture filtering increased from 4.3 to 27.4 microseconds per operation. Median replay preparation increased from 12.8 to 14.4 microseconds. Peak traced Python allocation in the single-operation probe moved from 2,760 to 3,679 bytes for capture and from 1,674 to 2,642 bytes for replay preparation. These are isolated costs for the supplied header fixture. They exclude path lookup, reads, TANNER, HTTP, and server latency. Prepared profiles still filter an asset when loading it and copy its headers per request.

For the original collector inputs, see the [archive reproduction guide](../refresh-integration/EVIDENCE.md#reproduce-the-published-results).
