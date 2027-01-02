# Targeted SNARE, TANNER and STANNER investigation

The existing A/B/C results and signature definitions remain the historical record. The five previously validated, configuration-dependent mechanisms are SNARE session cookie, OpenCanary redirect, stock error serialization, cloned header order and default OpenCanary footer. This investigation adds controlled implementation discrepancies, behavioural checks and telemetry measurements. Its single matched genuine fixture and repeated requests cannot establish a new detector or estimate population false-positive rates.

## Design and reproduction

Build the lab images from the pinned sibling checkouts following the fingerprintability README. The targeted runner uses those existing images, creates separate internal Docker networks and removes its Compose project on exit. Set `FINGERPRINT_SOURCE_PROJECT` if the lab images use a Compose project name other than `state-consistent-web-decoy`. Run from the repository root.

```sh
python experiments/fingerprintability/run-targeted-investigation.py clone
python experiments/fingerprintability/run-targeted-investigation.py profile
python -m lab.run_study session-outage
```

Run the existing timed outage study in a dedicated Compose project and tear that project down after collection. It requires a POSIX host Python. The targeted clone mode overlays configuration C: the original upstream cloner captures a local Flask/Waitress origin and both decoys consume that exact capture with the profile inactive. Profile mode overlays the existing study Compose file and uses the original fixture for original SNARE and the current publication profile for STANNER. Its genuine Flask control implements the equivalent reading-list and preview operations. The two clients have separate container addresses and cookie jars. The collector records first-hop responses and correlates TANNER records by synthetic request IDs. Correlation and lifecycle operations are experimental verification.

The expected slots are fixed before startup. Clone mode collected 49/49 and profile mode 22/22. All 71 returned bounded HTTP responses, including an HTTP 504 during intentional unavailability. Coverage counts execution records independently of HTTP outcomes. The processed evidence records request/response fields, hashed cookies, telemetry, source and image digests, and checksums of the raw evidence. The staged lab checkout was dirty because it contained the evaluation tooling. Running SNARE and TANNER Python digests matched their respective clean checkout digests, with no provenance warnings. OpenCanary did not implement the cloned or profiled functionality; its default-skin evidence remains in C. No publication cycle is required for cloning, brief outage or independent-session coverage.

To re-export a run or reinterpret the archived scanner logs locally, substitute the paths printed by the runners.

```sh
python experiments/fingerprintability/summarize-targeted.py clone PATH_TO_CLONE_RUN NEW_OUTPUT_DIR
python experiments/fingerprintability/summarize-targeted.py profile PATH_TO_PROFILE_RUN NEW_OUTPUT_DIR
python experiments/fingerprintability/audit-nuclei-archive.py NEW_OUTPUT_DIR PATH_TO_RAW_AB PATH_TO_RAW_C
```

[Clone evidence](evidence/targeted/clone/summary.json) · [Profile evidence](evidence/targeted/profile/summary.json) · [Nuclei verdict transitions](evidence/targeted/nuclei-transitions.json)

## Cloned response fidelity

| Observation | Genuine fixture | Original SNARE and STANNER with profile inactive | Assessment |
|---|---|---|---|
| Linked slash-only directory | `/only-slash/` returned 200; slashless request redirected with 308 | Both variants returned 404 despite the captured slash key | Reproduced #339. The request lookup strips the slash. With a captured bare key, both forms replayed 200 and lost the slashless redirect. |
| Status and redirects | `/accepted` returned 202; `/go` returned 302 and a destination | Same accepted-page body with 200; `/go` returned the destination asset with 200 and no Location | Replay discrepancy. The cloner follows redirects and stores bodies and selected headers without the origin status. |
| Navigation and asset | Homepage links, text asset, media type, custom header, ETag and cache policy | Homepage bytes and listed links preserved, including the broken slash-only link. Asset bytes, media type and custom header preserved. ETag and cache policy omitted | Metadata loss follows the cloner's header exclusions. Scope is one fixture and one text asset. |
| Captured and uncaptured queries | Default, red, blue and green distinct | Captured default/red/blue replayed; uncaptured green returned default | Static replay works for exact captured variants. Genuine dynamic processing lies outside the capture. |
| Missing page | 404 with visible fixture error and `<hr>` | 404 with the same visible text and `<hr/>`, different digest | Reproduced the known HTML serialization difference under a controlled source. This is the same mechanism as the prior stock result. |

Generated dorks and auto-updates were disabled in the deployed commands. Dork templates and generated links are therefore inapplicable to this baseline. The documented single-site capture and snapshot replay architecture explains missing server-side behaviour without implying each difference identifies a decoy. [SNARE quick start](https://snare.readthedocs.io/en/latest/quick-start.html) · [SNARE #339](https://github.com/mushorg/snare/issues/339)

## Forms, classification and visitor state

| Check | Observed evidence | Interpretation |
|---|---|---|
| Ordinary URL-encoded and text-only multipart POST | Genuine fixture returned JSON. Both unprofiled decoys returned static HTML with 200. All four decoy POSTs reached TANNER with the `note` field and classification `unknown`. | Static response discrepancy, with verified telemetry delivery for these encodings. |
| File fields, #342 | The genuine-only upload control returned JSON. Source review found that both unprofiled builds turn the POST data into a dictionary without normalizing file objects before the JSON telemetry path. STANNER's profiled branch limits request-body handling by content type. | Applicable source-level serialization concern for the unprofiled path. File-object handling and telemetry loss on the decoys were not tested live. |
| Emulator inputs, #445 | Non-string handling remains a source-level concern for the upstream emulator code. The relevant emulators are disabled in this lab's TANNER configuration. | Inapplicable to the bounded run. No live emulator exception was exercised. |
| Ordinary classification, #444 | Both unprofiled builds labelled all 14 ordinary clone GETs `index`, including an asset, query URLs and missing resources. In profile mode original classified the ordinary preview `index` even though its web response was 404. STANNER logged `snapshot` and the `text-preview` action. | The broad upstream classification was reproduced. These are internal telemetry labels. Their presence does not establish an HTTP fingerprint. |
| Preview | Genuine and profiled STANNER returned 200 JSON with the text and edition; their JSON keys for the text differed. Original returned 404. | The reference implements equivalent behaviour. Original lacks the profiled function. |
| Separate visitors | Original issued distinct session cookies on the two initial visits. Genuine and STANNER returned edition 1 to the visitor who saved it and null to the independent visitor. | No cross-visitor state sharing observed in the tested sequence. The genuine app and STANNER start cookies lazily for this sequence. |
| Web process restart | Original home remained 200 and issued a replacement token. STANNER retained the saved selection and renewed the same token. The genuine fixture was observed again without a restart. | Restart continuity verified for the profiled route. Original has no matched reading-list function, so equivalent state persistence is inapplicable. |
| TANNER pause and recovery | Original home returned 504 during the pause and 200 after recovery. STANNER returned 200 both times, preserved its cookie and drained pending telemetry before collection. | Operational availability and telemetry result. The brief pause is a single comparison per site. It does not measure throughput or loss under load. |

The clone run matched 32/32 decoy requests to telemetry. The profiled run eventually matched 15/15 across both decoys, including the original request whose frontend had already timed out. These counts describe the selected requests and collection window. [SNARE #342](https://github.com/mushorg/snare/issues/342) · [TANNER #445](https://github.com/mushorg/tanner/issues/445) · [TANNER #444](https://github.com/mushorg/tanner/issues/444)

The existing timed outage study separately exercised two STANNER sessions through nginx. During the 80-second pause the active visitor kept its selection, the idle visitor's token expired under the 75-second policy, and the active state was retained after recovery. Pending telemetry fell from three to zero, all six requests correlated, and three repeated event IDs were observed with no extra distinct events. This study uses one request origin with independent tokens. The direct profile sequence above supplies the separate-origin evidence. An earlier setup attempt reached a stale image and returned 404 on both seed requests. The completed rerun used the verified profile in a dedicated project. [Timed outage summary](evidence/targeted/session-outage.json)

## HTTP parser signatures

The offline audit reinterpreted all 240 archived Nuclei slots from the 480-check A/B/C rerun, using unchanged request logs and JSONL output. The 40 published SNARE template checks were previously recorded as negative. Their logged requests used HTTP/1.1 instead of the template's intended version, so all 40 are now inconclusive. The other 200 Nuclei results retain their verdicts: 65 matches and 135 confirmed nonmatches. The audit accepts the pinned engine's leading-slash URL display format while still checking the reported origin and template. Raw output and historical results remain separate.

Honeydet 15 received 400s for direct SNARE, STANNER and genuine aiohttp in B, without the expected legacy wording. Direct Flask and OpenCanary had transport or execution failures in the applicable archival slots. Honeydet 431 was gated by its preceding header check on the three aiohttp-based B backends, so the archived 200 alone does not establish parser coverage there. In A, nginx returned 505 after that gate on eligible deployments. In C, 431 produced a second 400 on both decoys and genuine Apache, and a 505 on genuine nginx. Those status codes are shared and the expected parser text did not match. These checks are version-, frontend- and gate-dependent. The experiment replayed no parser probes during this audit. [Pinned Honeydet definitions](https://github.com/referefref/honeydet/blob/30f6936650ffd3fdfe499520dac94d3a8adaf046/signatures.yaml) · [Pinned Nuclei template](https://github.com/UnaPibaGeek/honeypots-detection/blob/b2a194f8fccd849733938f0ccc32990d3d93ca2a/templates/snare-honeypot-detection.yaml)

## Priorities for the next implementation stage

1. Resolve exact captured paths before applying trailing-slash aliases. This directly addresses the reproducible broken navigation with a small lookup change. Carry explicit redirect and status metadata in a backward-compatible capture manifest next, with tests for legacy captures.
2. Keep header replay selective. Recompute or omit validators when a representation changes, and cover cache policy and HTML serialization with exact fixture comparisons. Preserving arbitrary origin headers would increase correctness and maintenance risks.
3. Normalize telemetry by content type with bounded metadata for files. Keep byte content out of the default record and separate classification from ordinary request logging. Verify data retention and TANNER delivery independently of HTTP status.
4. Preserve the observed session and outage properties while changing replay. Use the existing performance and telemetry studies to check overhead. Retain the published parser template as a coverage diagnostic and leave the parser mechanism out of the detection score until an intended probe and independent genuine controls support it.

The research design follows published observations about low-interaction honeypot artifacts and version-sensitive fingerprints. Improvements should first reproduce the observed condition and quantify telemetry or performance effects. [Vetterl and Clayton](https://www.usenix.org/conference/woot18/presentation/vetterl) · [Morishita et al.](https://repository.tudelft.nl/record/uuid%3Aea508eff-23c2-4a9f-9af0-301ae18ded03) · [Srinivasa et al.](https://doi.org/10.1145/3584976)
