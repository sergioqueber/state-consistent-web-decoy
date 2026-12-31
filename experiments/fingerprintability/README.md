# Web honeypot fingerprintability evaluation

This package complements the repository's existing state-consistency experiment with a separate signature-based fingerprintability evaluation. It reuses the original lab and lifecycle endpoints without changing the state-consistency study. The five publication sites are genuine Flask, genuine aiohttp, original SNARE/TANNER, extended SNARE/TANNER, and OpenCanary. Each SNARE build has its own TANNER and Redis. Scans use the isolated Docker networks.

| Configuration | Request path and controls |
|---|---|
| A | Existing nginx proxies, publication fixtures, Flask and aiohttp controls |
| B | Direct connections to the same applications and fixtures as A |
| C | Direct connections, both SNARE builds sharing a stock nginx site clone, default OpenCanary HTTP skin, genuine nginx and Apache controls |

A and B were evaluated before publication, after publication, and after restarting each application process. C was evaluated initially and after restart. Its static site and default skin do not implement the publication scenario.

## What matched

The archive records **480 signature evaluations**: 180 in A, 180 in B and 120 in C. Eight Honeydet 15 requests timed out. Removing nginx alone uncovered no additional positive detections. Five mechanisms were observed on the intended honeypots and showed no matches on the genuine controls in the applicable configurations:

| Mechanism | Applicable published observations |
|---|---|
| SNARE session cookie | Honeydet 430 and the Nuclei UUID-cookie rule both matched original and extended SNARE in A, B and C. These are one mechanism. |
| OpenCanary homepage redirect | The Nuclei status, Location and meta refresh rule matched OpenCanary in A, B and C. |
| Reserialized stock error page | Honeydet 437 matched both SNARE builds in C. The stock cloned 404 contains the reserialized markup. |
| Cloned server header and response header order | Honeydet 438 matched both SNARE builds in C. The fixture retains the nginx banner and the direct backend emits Content-Length before Date. |
| Default OpenCanary error footer | Honeydet 60 matched the default skin in C. Genuine Apache's footer includes its host and port. |

These are validated observations within the evaluated deployments. The redirect and default error footer are separate HTTP behaviors, and their independence across other skins is unmeasured. The OPTIONS template was discriminative in the lab and remains exploratory. The identical-404 rule matched genuine controls, and the cookie-replay candidate did not match. In the cleanup rerun, the identical-404 result changed on genuine nginx in C. The original trace sent a Chrome User-Agent on one request and nginx padded that response; in the rerun the two response bodies were identical. The archived results are preserved, and this candidate stays exploratory. Honeydet 15 and 431 and the published Nuclei SNARE rule did not detect the lab deployments in the historical record. The later offline audit classifies the published Nuclei SNARE probe as inconclusive because the intended request was not exercised. The [signature report](fingerprint-configurations-report.md) explains the parser wording, proxy behavior, header gate, and fixture prerequisites.

## Targeted follow-up

The [targeted investigation](targeted-investigation.md) covers upstream clone fidelity, ordinary forms and telemetry, independent visitor origins, restart behaviour, outage recovery and an offline audit of Nuclei verdicts. Its processed evidence is separate from the published A/B/C results.

## Scope

The original state-consistency and performance experiments remain in the main lab. The additional Python behavioural pilot recorded 3,408 response observations and is preserved in the [behavioural archive branch](https://github.com/sergioqueber/state-consistent-web-decoy/tree/fingerprintability-behavioural-archive/experiments/fingerprintability). The pilot did not establish an independently validated behavioural detector. Its observations are outside the signature evaluation and scoring.

The [page-agreement template](behavioural-nuclei/lab-release-page-agreement.yaml) is an optional exploratory Nuclei diagnostic for comparing edition markers on two related pages. Run it explicitly with `nuclei -t behavioural-nuclei/lab-release-page-agreement.yaml -u <local-lab-url>` from an environment that can reach the isolated test site. It is excluded from automatic execution and scoring. Agreement and disagreement are application observations, and neither is a honeypot verdict. The pilot produced no usable OpenCanary verdict because of redirect handling and had no positive disagreement example.

## Reproduce

Use Python 3.10+, Git, and Docker with Linux containers, BuildKit and Docker Compose 2.17+. Run the initial build from the repository root. The source layout is defined by the main Compose file. Place the following Git checkouts beside this repository:

| Sibling directory | Archived source revision |
|---|---|
| `snare` | [mushorg/snare b17fdfe](https://github.com/mushorg/snare/tree/b17fdfe7c2ba3ac540548763d73fc475cfc185c4) |
| `tanner` | [mushorg/tanner 3bc9ae2](https://github.com/mushorg/tanner/tree/3bc9ae2831db2d7e9c3aa3fb98b3b3a6fc73b18c) |
| `snare-extended` | `b17fdfe7c2ba3ac540548763d73fc475cfc185c4` |
| `tanner-extended` | `3bc9ae2831db2d7e9c3aa3fb98b3b3a6fc73b18c` |
| `opencanary` | [thinkst/opencanary dedc8e3](https://github.com/thinkst/opencanary/tree/dedc8e37305d0bc412edbdd9e2bcbd79788a080f) |

The recorded extended checkouts were clean and at the same commits as their upstream counterparts. To reproduce that baseline without access to the extended forks, clone the pinned upstream repositories again into the extended directory names. Treat any later fork revisions as a new deployment and record them. The original lab revision was `b8df63fc0ba3422dee8512c3be65a27360a345fbd3b79264be772bfa2d910fe2`.

```sh
docker compose -p state-consistent-web-decoy --profile study build
cd experiments/fingerprintability
python setup-tools.py
python run-fingerprint-expansion.py --paired-routes
python run-fingerprint-config-c.py
python summarize-fingerprint-configurations.py runs/AB_ARCHIVE runs/C_ARCHIVE --output runs/COMPARISON
```

For a new-design comparison, build from the intended extended checkouts. A/B reads the publication profile and publishes edition two on the extended site and genuine controls. C uses the stock fixture with the profile inactive. Each runner writes provenance.json from the running deployment; archive it alongside metadata.json and observations.csv. A subsequent direct diagnostic has its own direct-provenance.json. Check the warnings for identical deployed code or stale images. Repository revisions alone describe the checkout and can differ from container contents.

The combined CSV labels published and lab-derived rules and assigns a common mechanism to the two session-cookie checks. `control-matches.csv` counts matches, confirmed negatives, inconclusive checks and failures per rule, configuration and phase. Only matches and confirmed negatives count as completed verdicts. A control match from an exploratory rule describes specificity. Repeated phases within one deployment are dependent observations.

## Verdicts and archived observations

Honeydet 1.9.2 writes its JSON result after verbose probe logs. A confirmed match needs an HTTP reply and an explicit `IsHoneypot: true` result. A confirmed negative needs an HTTP reply, a recorded nonmatching comparison, and an explicit `IsHoneypot: false` result. An empty, absent or unusable report is inconclusive, even if a response was captured. A nonzero exit, timeout or logged transport failure is failed. Honeydet can emit a fallback false result after a timeout, so that result alone is insufficient. The Nuclei runner similarly separates an ambiguous result from an explicit completed no-match.

Published observations retain their original labels. To audit older Honeydet evidence, pass `--reinterpret-honeydet` to the comparison command and supply the original A/B and C run directories containing stdout and stderr logs. The command writes to a new output directory, records its interpretation mode and input CSV hashes, and leaves original observations intact. The processed CSVs alone lack the evidence needed for reclassification.

## Validate the archived behavioural pilot

The behavioural runner remains on the archive branch. The optional offline scorer uses the archived protocol's fixed schedule, five application slots in A/B, five static sites in C, two Flask session controls, twelve visitor slots and the planned edition-one bookmark. It expects 3,288 observations in the A/B trace (including session controls) and 60 in each C snapshot. New protocols need their own declared plan.

```sh
python score-behavioural-study.py /path/to/behavioural-ab /path/to/behavioural-c --output runs/BEHAVIOURAL_REVIEW
python -m unittest discover -s tests
```

`completeness.json` lists missing, duplicate, unexpected and malformed rows per trace and records input hashes. If coverage is incomplete, the scorer exits nonzero and writes only the completeness report. A captured error response still occupies its slot and can count against correctness. If the observations are complete but cannot establish a consistent genuine reference, the report records the scoring error separately. Session rates remain conditional on eligible observations and describe the archived lab arrangement.

Replace uppercase placeholders with the archive directories printed by the runners. The A/B and C runners share detector execution, rule preparation and result archiving in `fingerprint_runner.py`. On hosts that use `python3` for Python 3, substitute it in those commands. The generated `runs/` directories contain HTTP logs and are ignored by Git. Each runner owns its Compose project and shuts it down on exit. Run each command to completion before launching another with the same project. The Docker host must allow read-only bind mounts from this checkout. Archived image IDs describe the measured build; mutable base image tags and dependency resolution can affect a fresh build.

## Technology and HTTP observations

The [observation method and test matrix](observation-method.md) explain the supporting literature, the prior signature evidence, and which behaviors the new tests measure. The new runners use independent local Docker projects. Their outputs remain separate from Honeydet and Nuclei scoring.

```sh
docker build -t fingerprint-technology:7.93-0.5.5 -f technology.Dockerfile .
python run-observation-expansion.py technology
python run-observation-expansion.py http
```

These commands run from this directory after building the lab images. Use `--before-only` for a bounded initial smoke run. A/B publication runs require compatible extended sources and a functioning publication profile. For the expansion validation, the extended checkouts were [SNARE 92f73e3](https://github.com/sergioqueber/snare-extended/tree/92f73e302f0f5032796782504ffbf9ce5df1ec8f) and [TANNER 232a6fa](https://github.com/sergioqueber/tanner-extended/tree/232a6fa1e8fd7ad35317337e15bcf119624db4d5). Use the archived revisions above for reproducing the earlier comparison.

The observation report checks planned identities, HTTP methods, paths and visitors, response field types, and tool-specific identification evidence. Received slots, valid observations and completed measurements are reported separately. Malformed or duplicate records invalidate coverage and stay outside success counts. Raw collector output remains in the run archive. The signature runners checkpoint each completed detector result. Both archive partial process output and classify a timeout as a failure. Unexpected collector errors are logged separately after the other submitted checks finish.

The refined HTTP report separates configured publication correctness from agreement with the genuine reference. The GET/HEAD check compares status and reports Content-Type and Content-Length; client-delivered bytes do not establish wire framing. Cookie attributes and response issuance are recorded separately from retained jar state, with hashed values. See the [refinement results](observation-method.md#refinement-validation) for the current signatures and the Nmap time-budget diagnostic.

## Sources and evidence

- **Nuclei 3.11.1** uses the pinned official image digest in the setup and runner. The published SNARE rule is fetched at [UnaPibaGeek/honeypots-detection b2a194f](https://github.com/UnaPibaGeek/honeypots-detection/tree/b2a194f8fccd849733938f0ccc32990d3d93ca2a), copyright Sheila A. Berta, MIT.
- **Honeydet 1.9.2** builds from [referefref/honeydet 30f6936](https://github.com/referefref/honeydet/tree/30f6936650ffd3fdfe499520dac94d3a8adaf046), GPL-3.0. At runtime the runner selects unchanged upstream IDs 15, 60, 430, 431, 437 and 438. The third-party tool source and signature files remain in their separate ignored checkouts.
- [Signature comparison matrix](published/fingerprint-config-c-20261223-144338/comparison-abc.md) and [processed observations](published/fingerprint-config-c-20261223-144338/comparison-abc.csv).
- [Published archives](published/) contain processed results and deployment metadata. The source archives with raw HTTP logs remain local. Historical path fields in the processed rows identify records in those local archives.
