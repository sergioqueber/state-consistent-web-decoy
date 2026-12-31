# Technology and HTTP observations

The expansion asks whether existing signatures distinguish the enrolled decoys (RQ1), what changes between SNARE and STANNER under the measured deployment (RQ2), and which costs deserve a paired benchmark (RQ3). The existing Honeydet/Nuclei runners and their published results remain the source of explicit verdicts. Technology labels and descriptive HTTP comparisons have separate reports and denominators. A repeated observation within one deployment is not an independent trial.

The [targeted follow-up](targeted-investigation.md) adds an actual upstream clone comparison, separate-origin cookie jars, ordinary form and preview telemetry, a bounded backend outage comparison and an offline parser coverage audit. These diagnostic observations are outside the signature score.

## Evidence and test matrix

Vetterl and Clayton motivate comparisons between the claimed stack and protocol behavior. Morishita et al. motivate checking default configuration clues and measuring false positives on genuine controls. Srinivasa et al. motivate combining evidence from different stages without treating one banner as conclusive. These papers studied other populations and often other protocols. Their reported accuracies do not apply to this lab. [Vetterl and Clayton, 2018](https://www.usenix.org/conference/woot18/presentation/vetterl) · [Morishita et al., 2019](https://repository.tudelft.nl/record/uuid%3Aea508eff-23c2-4a9f-9af0-301ae18ded03) · [Srinivasa et al., 2023](https://doi.org/10.1145/3584976)

The prior archive confirmed the cookie, redirect, stock error serialization, cloned header order and default OpenCanary footer in the applicable configurations. It also exposed real false positives for body equality. The upstream SNARE source uses a wildcard aiohttp route and passes ordinary requests to TANNER. The generalized STANNER source has distinct profiled routing, event recording and visitor-state paths. In the new profile, preview is a backend-dependent route and reading-list access may start a session. The confirmed labels below refer to the **prior** deployments. They are hypotheses of transfer to the currently deployed revisions until retested with the signature suite. [Prior matrix](published/fingerprint-config-c-20261223-144338/comparison-abc.md) · [Honeydet signatures](https://github.com/referefref/honeydet/blob/30f6936650ffd3fdfe499520dac94d3a8adaf046/signatures.yaml) · [Published Nuclei SNARE rule](https://github.com/UnaPibaGeek/honeypots-detection/blob/b2a194f8fccd849733938f0ccc32990d3d93ca2a/templates/snare-honeypot-detection.yaml)

| Signal and classification | Component and evidence | Configurations and procedure | Genuine expectation and limitations |
|---|---|---|---|
| Session cookie name and shape, confirmed in prior runs. Continuity and shared values, exploratory. | SNARE/TANNER cookie path, Honeydet 430, Nuclei cookie template and archived jar experiment. These share one mechanism. | A/B/C, initial homepage, repeat with the same jar and repeat with a separate jar. Record cookie names and hashed values. | Anonymous sites can issue none. Stable and rotating cookies are legitimate. Same network origin and a single pair per site/phase limit any inference about accidental sharing. |
| Error-page serialization, confirmed in stock fixture. Equal error bodies, rejected as a discriminator. | SNARE clone serializer, Honeydet 437, prior identical-404 false positives. | A/B/C, two ordinary missing URLs, compare status, body hashes and horizontal-rule markup. | Genuine sites may return identical pages; nginx can vary padding by User-Agent. Specific cloned markup is fixture-dependent. |
| Cloned server identity plus header ordering, confirmed in the prior stock fixture. | SNARE clones a banner while aiohttp serializes the final response; Honeydet 438. | A/B/C, archive ordered response headers and independent Nmap/WhatWeb labels. Contrast A against B and the stock nginx/Apache controls in C. | Proxies change response headers. A banner or technology guess alone has no honeypot significance. |
| Legacy parser response, unconfirmed for these versions. | Honeydet 15 and 431 and published SNARE Nuclei template. Prior reports show version-specific parser text and proxy interception. | The existing signature suite owns this comparison. The new HTTP sequences use normal request syntax. | Genuine aiohttp may expose the same parser behavior. A proxy rejection or an unanswered probe is not a detection. |
| HEAD, OPTIONS and unimplemented methods, candidate. | Original catch-all route, STANNER profile routing and the previous laboratory OPTIONS candidate. | A/B/C, send a HEAD and OPTIONS request for the homepage and one valid unimplemented method token. Archive status and Allow. | Different routers can legitimately reject a method or handle OPTIONS implicitly. The HTTP client observes delivered HEAD bytes and cannot attest to raw wire framing. |
| Query and clone routing, exploratory. | Cloned-page keying and STANNER profile route resolution. | A/B compare notes with and without a harmless unused query parameter. C compares homepage with and without it. | Equivalent results can be intentional. Differences need an application contract. |
| OpenCanary redirect and Apache-style default error footer, confirmed in prior runs. | Nuclei redirect rule and Honeydet 60. | A/B/C, first-hop HTTP observation, plus the existing signature suite for the exact markup. | Redirects and Apache branding are common, and the footer requires the default skin. The collector does not follow redirects. |
| Publication and restart state, correctness. | Existing study and lifecycle endpoints, STANNER publication profile. | A/B, compare current markers and edition-one history before publication, after publication and after restart. C is inapplicable. | A frozen fixture has a different schedule. Missing markers and redirects are inconclusive in this collector. Use the existing study for redirect-aware, persistent cross-phase visitor observations and telemetry. |
| Preview and visitor routes, exploratory. | Profile-dependent STANNER preview and reading-list routes. | A/B, one GET with ordinary plain preview text and one reading-list GET following the returning sequence. Capture status, media type, reflected plain text and saved edition if present. | Some controls do not implement these routes, so no equivalence claim or detector verdict follows. Standard C leaves this profile inactive. No emulator payloads are used. |

Cache validators are deferred because the stock static servers and publication applications have different caching contracts. First-hop redirects are included because the established OpenCanary rule uses the response before the redirect lands.

## Run and interpret

Build the lab images from the intended sibling revisions using the main README. To use a nondefault build prefix, set `FINGERPRINT_SOURCE_PROJECT` to the name used with `docker compose -p`. The two independent collectors do not run the signature suite as a side effect.

```sh
cd experiments/fingerprintability
docker build -t fingerprint-technology:7.93-0.5.5 -f technology.Dockerfile .
python run-observation-expansion.py technology
python run-observation-expansion.py http
```

Use `--configuration A`, `B`, or `C` to select one configuration, or `--before-only` for a bounded initial smoke run. Full runs plan 80 technology checks and 480 HTTP requests. Separate Compose projects are created for each mode and archive. Only exact lab hostnames and ports are used, Docker networks are checked to be internal, and no detector may be pointed at an arbitrary target. Nmap uses TCP connect and light service-version identification on one configured port without a script selection. WhatWeb uses aggression 1 and does not follow redirects. The scanner tools run without extra capabilities; network isolation is independent of tool flags. Docker package versions and the base image are pinned. The run records actual detector and deployment image IDs and source revisions.

The HTTP sequence keeps a returning cookie jar within one phase. Fresh and independent visits use different jars. No cookie jars are shared with the scanners or the original study. It records bounded body length and digest, not raw cookie values or response bodies. Cookie overlap describes the observed jars rather than the identity of a visitor. Durations are request-level diagnostic measurements. Use the existing `lab.performance` benchmark under matched load to quantify throughput and resource trade-offs, and `lab.run_study session-outage` for extended visitor state under an outage. Those experiments are independent of this collector.

Each run archives `plan.csv`, `observations.jsonl`, `completeness.json`, `settings.json`, a Markdown report, raw tool logs and per-deployment provenance. HTTP runs add `comparisons.json`. Every planned slot is checked for missing and duplicate observations before reporting comparisons. Failed requests can occupy a slot without contributing an HTTP comparison. An incomplete run exits nonzero and preserves its evidence. Technology identification distinguishes a supported report from insufficient evidence and execution failure. Labels are never honeypot matches. C has no middle phase and publication checks are inapplicable.

## Initial local observations

The full HTTP run recorded all 480 planned requests. Every GET/HEAD status/body check met its stated condition. In A/B, 24 publication comparisons were consistent. The six OpenCanary comparisons were inconclusive because the homepage redirects and the first-hop collector did not follow it. C's ten publication comparisons were inapplicable.

Original SNARE issued its session cookie on the first homepage visit in both routes. Profiled STANNER omitted it at the homepage and issued it on the subsequent reading-list GET. Both sent a homepage cookie in C with the profile inactive. Original SNARE returned the homepage to OPTIONS in A/B, while profiled STANNER returned 405. Genuine Flask also accepted OPTIONS with a different response body, and genuine aiohttp rejected it. The bounded preview request returned JSON from STANNER; the other applications did not expose a functionality-matched preview route. Profiled STANNER served edition two after publication and restart, while its edition-one bookmark still returned edition one.

The technology run recorded all 80 slots, with 77 completed identifications and three failures. Through nginx in A, Nmap identified nginx on all five HTTP endpoints. Direct B identification exposed aiohttp on both genuine aiohttp and the two SNARE builds. In C, Nmap labeled both SNARE builds as nginx through their cloned banner. It identified OpenCanary's HTTP response as Apache 2.2.22, illustrating that a successful technology identification can describe an advertised identity. The three direct Flask version scans reached the configured Nmap timeout, and WhatWeb still obtained technology observations from Flask. No new detection rates or performance trade-offs were estimated.

## Priorities for follow-up

1. Measure whether session identifiers need to be sent before an application route actually requires state. Compare cookie policy and isolation with independently sourced clients and functionality-matched reference services.
2. Measure stock-fixture serialization and header differences with fixed user agents and separate nginx/Apache fixtures before deciding which metadata should be preserved. Confirm changes with the signature suite under both direct and proxied access.
3. Keep method and preview behavior tied to a documented application contract. Add a genuine preview/reading-list reference before estimating its discrimination. Evaluate any future changes with the existing paired benchmark and visitor-state tests.

## Refinement validation

The archival probe budget and detector signatures are unchanged. The collector validates HTTP method, path and visitor from the original plan, plus status, exit code, response measurements and tool evidence. The report lists malformed rows separately and excludes invalid or duplicate records from completed measurements. A partial HTTP sequence with a failed collector exit produces no successful measurements. Signature checks are persisted after each completed future. Detector process timeouts preserve available stdout and stderr, record exit 124 and a reason, and let independent checks finish. Unexpected exceptions retain completed rows and have a separate error log.

Publication schedule correctness evaluates the intended schedule for each deployment. Reference agreement uses genuine Flask in the same configuration and phase and compares edition markers and normalized paragraphs for the same three paths. A missing marker or a first-hop redirect makes the comparison inconclusive. An unsuccessful request or missing observation is reported separately. This check is inapplicable to C and an edition disagreement is not a detection.

GET/HEAD checks compare response status, and report Content-Type, Content-Length and client-delivered HEAD bytes separately. The client can suppress HEAD response bytes; this measurement says nothing about wire framing. Cookie records capture response issuance attributes and the jar transition around each request. Value changes, expiration changes, removal and retention are separated; reissuing a cookie may leave the jar unchanged. Same-origin cookie jars do not establish isolation across independent network clients. The selected-response report includes banner and ordered-header evidence, redirects, error markup, and the read-only preview and reading-list results. The latter remain descriptive because genuine controls lack equivalent routes.

### Nmap time-budget diagnostic

The baseline retains the uniform 20-second host budget and the same light service probes. The direct Flask scan in B hits that budget. A separate initial-phase run on **all five B endpoints**, with the same probe flags and a uniform 45-second budget, let Flask's scan finish in 32.48 seconds. The XML shows an open TCP port and Waitress HTTP replies, but the service entry is a port-table guess rather than a probed identification. The short budget explains the timeout outcome and extending it did not confer successful service identification. The longer run is stored as a separate diagnostic and does not replace baseline outcomes.

```sh
python run-observation-expansion.py technology --configuration B --before-only --nmap-host-timeout 45
```

### Current signature evidence

The corrected HTTP run validated all 480 planned requests. In A/B, original SNARE met its frozen schedule but disagreed with genuine Flask after publication and restart in both routes. STANNER agreed with Flask on all six comparable configuration/phase slots, and retained the edition-one bookmark. OpenCanary's six first-hop comparisons were inconclusive. The ten C checks were inapplicable. The baseline technology run recorded all 80 slots, with 77 completed identifications and the three direct Flask Nmap timeouts. WhatWeb described the original homepage cookie and did not report it on the initial profiled STANNER homepage in either route. This corroborates the same cookie mechanism. The HTTP trace shows profiled STANNER issuing `sess_uuid` with `HttpOnly`, `Path=/` and `Max-Age=75` on the reading-list response. Cookie continuity across independently sourced visitors remains untested.

The 480-check rerun used extended SNARE `92f73e3` and extended TANNER `232a6fa` with the generalized profile in A/B and the profile inactive in C. There were 81 matched rule checks, 391 confirmed nonmatches, eight failed Honeydet 15 probes and zero inconclusive checks in the historical run. An [offline audit](targeted-investigation.md#http-parser-signatures) subsequently reclassified 40 of those nonmatches as inconclusive because the published SNARE template did not exercise its intended request. Failures occurred on direct Flask and direct OpenCanary. Matched rule checks are not independent fingerprinting mechanisms.

| Mechanism | Current A/B | Current C |
|---|---|---|
| Homepage session cookie, Honeydet 430 and Nuclei | Both rules match original SNARE in every phase. Neither matches profiled STANNER's homepage. | Nuclei matches both; Honeydet matches original SNARE only. STANNER's Set-Cookie includes attributes, while the Honeydet pattern expects a bare value. |
| OpenCanary redirect | Matches in every phase. | Matches in both phases. |
| Reserialized stock error, Honeydet 437 | No matches. | Matches both SNARE builds. |
| Cloned banner and header order, Honeydet 438 | No matches. | Matches original SNARE only. STANNER inserts Set-Cookie between Content-Length and Date in the archived response, which does not satisfy the adjacent-header pattern. |
| Default OpenCanary footer, Honeydet 60 | No matches. | Matches OpenCanary in both phases. |

None of these five mechanisms matched a genuine control. The exploratory identical-404 check matched genuine Flask and aiohttp, genuine Apache and one genuine nginx observation. The exploratory OPTIONS check matched original SNARE in A/B and both builds in C. The stock STANNER cookie and cloned error remain observable, and profiled visitor routes can still issue the cookie. The results describe these deployments and do not estimate discrimination on independent services. No performance rerun or larger independent-client experiment was added.
