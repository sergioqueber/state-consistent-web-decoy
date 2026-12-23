# Web honeypot fingerprintability evaluation

This package complements the repository's publication experiment with signature checks and client-visible state observations. The five publication sites are genuine Flask, genuine aiohttp, original SNARE/TANNER, extended SNARE/TANNER, and OpenCanary. Each SNARE build has its own TANNER and Redis. Scans use the isolated Docker networks.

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

These are validated observations within the evaluated deployments. The redirect and default error footer are separate HTTP behaviors, and their independence across other skins is unmeasured. The OPTIONS template was discriminative in the lab and remains exploratory. The identical-404 rule matched genuine controls, and the cookie-replay candidate did not match. Honeydet 15 and 431 and the published Nuclei SNARE rule did not detect the lab deployments. The [signature report](fingerprint-configurations-report.md) explains the parser wording, proxy behavior, header gate, and fixture prerequisites.

## Behavioural observations

The Python runner recorded **3,408 response observations**, including genuine stable-cookie and rotating-cookie controls. It tested discovered bookmarks, homepage/notes consistency, publication timing, independent cookie jars and restart preservation. Both genuine controls and honeypots looked unchanged during the steady scenario. The delayed genuine aiohttp control looked stale on 24 of 48 reads against a shared deadline while satisfying its own expected schedule on 72 of 72 reads. Fresh jars shared visible cookie values for both SNARE builds under the recorded network arrangement. No independently validated behavioural detector or general detection rates were established.

The Nuclei behavioural template is a two-request edition diagnostic. It observed agreement on Flask, aiohttp and both SNARE sites. OpenCanary's redirect produced no usable paired Nuclei verdict, so the Python runner supplies those observations. Repeated reads share a deployment and lifecycle. They cannot be treated as independent deployments. See the [behavioural methods and metrics](behavioural-evaluation.md).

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
python summarize-fingerprint-configurations.py runs/AB_ARCHIVE runs/C_ARCHIVE

python run-behavioural-study.py ab
python run-behavioural-study.py c
python score-behavioural-study.py runs/BEHAVIOURAL_AB_ARCHIVE runs/BEHAVIOURAL_C_ARCHIVE
python run-behavioural-study.py nuclei
```

Replace uppercase placeholders with the archive directories printed by the runners. On hosts that use `python3` for Python 3, substitute it in those commands. The generated `runs/` directories contain HTTP logs and are ignored by Git. Each runner owns its Compose project and shuts it down on exit. Run each command to completion before launching another with the same project. The Docker host must allow read-only bind mounts from this checkout. Archived image IDs describe the measured build; mutable base image tags and dependency resolution can affect a fresh build.

## Sources and evidence

- **Nuclei 3.11.1** uses the pinned official image digest in the setup and runner. The published SNARE rule is fetched at [UnaPibaGeek/honeypots-detection b2a194f](https://github.com/UnaPibaGeek/honeypots-detection/tree/b2a194f8fccd849733938f0ccc32990d3d93ca2a), copyright Sheila A. Berta, MIT.
- **Honeydet 1.9.2** builds from [referefref/honeydet 30f6936](https://github.com/referefref/honeydet/tree/30f6936650ffd3fdfe499520dac94d3a8adaf046), GPL-3.0. At runtime the runner selects unchanged upstream IDs 15, 60, 430, 431, 437 and 438. The third-party tool source and signature files remain in their separate ignored checkouts.
- [Signature comparison matrix](published/fingerprint-config-c-20261223-144338/comparison-abc.md) and [processed observations](published/fingerprint-config-c-20261223-144338/comparison-abc.csv).
- [Behavioural comparison matrix](published/behavioural-ab-20261223-145552/behaviour-comparison.csv), [metric denominators](published/behavioural-ab-20261223-145552/behaviour-metrics.json), and [Nuclei snapshot validation](published/behavioural-nuclei-20261223-145900/nuclei-summary.json).
- [Published archives](published/) contain processed results and deployment metadata. The source archives with raw HTTP logs remain local. Historical path fields in the processed rows identify records in those local archives.
