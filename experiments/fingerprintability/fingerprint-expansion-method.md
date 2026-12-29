# Five-site fingerprintability evaluation

The five nginx-facing sites are the Flask reference, aiohttp reference, original SNARE/TANNER, extended SNARE/TANNER, and OpenCanary. The runner uses a dedicated Compose project with the existing study images, internal networks, and lab lifecycle endpoints. It resets all five web processes, publishes on both genuine controls, and then restarts the five web processes through their supervisors. It verifies the homepage edition of every site at each phase. Honeypot and Compose source files require no edits.

## Signature selection

Honeydet 1.9.2 was built from commit `30f6936650ffd3fdfe499520dac94d3a8adaf046`. The catalog was reduced to one unchanged signature per file. The published Nuclei SNARE rule was taken from commit `b2a194f8fccd849733938f0ccc32990d3d93ca2a`.

| Source | Mechanism | Applicability and limitations |
|---|---|---|
| Honeydet 15 | Older aiohttp parser diagnostic | Sensitive to aiohttp response wording. nginx can answer the malformed request itself. Shares a parser mechanism with 431 and the published Nuclei rule. |
| Honeydet 60 | Apache-style 404 footer associated with OpenCanary | Depends on the configured HTTP skin and error body. The publication skin differs from the Apache skin. |
| Honeydet 430 | Bare UUIDv4 `sess_uuid` response cookie | Same mechanism as the Nuclei SNARE reference cookie rule. Counts as one fingerprint even if both tools match. |
| Honeydet 431 | Server-header claim on a normal request followed by an aiohttp parser error | Requires the initial response to claim a listed product, and checks the second response's status, header and parser text. The initial gate can prevent the second request. Proxy behavior and aiohttp version both matter. |
| Honeydet 437 | Reserialized stock Apache or nginx 404 page | Requires a stock error fixture whose markup exposes the serialization difference. A custom 404 body removes that prerequisite. |
| Honeydet 438 | Claimed Apache/nginx banner with Date after Content-Length | Depends on cloned headers, aiohttp’s serialization and wire ordering. nginx can replace or reorder those headers. |
| Published Nuclei SNARE | Older aiohttp version/body after an invalid HTTP version | In the unmodified rule, Nuclei v3.11.1 normalizes the request line. The earlier preserved-request experiment and direct aiohttp comparison are separate diagnostics. |

Other catalog entries for OpenCanary cover separate services, including its Squid proxy, which the five-site configuration does not expose. The similarly named `snare-serve` entries describe a different service. The TANNER emulator signatures are out of scope for this deployment because its emulators are disabled.

Sources: [Honeydet catalog](https://github.com/referefref/honeydet/blob/30f6936650ffd3fdfe499520dac94d3a8adaf046/signatures.yaml) and [published Nuclei SNARE rule](https://github.com/UnaPibaGeek/honeypots-detection/blob/b2a194f8fccd849733938f0ccc32990d3d93ca2a/templates/snare-honeypot-detection.yaml).

## Reproduce

Run from the evaluation workspace with Docker Desktop, Python 3 and the existing lab study images. The upstream clones must be clean and at the revisions above. The Compose project name `fingerprint-eval-ab` is reserved for this evaluation.

```powershell
python setup-tools.py
python run-fingerprint-expansion.py
python run-fingerprint-expansion.py --direct-nuclei <run-directory>
python summarize-fingerprint-expansion.py <run-directory> --output runs/EXPANSION_REVIEW
$archive = (Resolve-Path 'runs/EXPANSION_REVIEW').Path
docker run --rm --network none --mount "type=bind,source=$archive,target=/archive,readonly" --entrypoint python state-consistent-web-decoy-study -m lab.verdicts /archive/reviewed.jsonl |
    Set-Content -Encoding utf8 "$archive/scores.json"
```

The runner records the Nuclei image digest, Honeydet and deployment image IDs, lab and sibling revisions, working-tree status, and file hashes for the archived templates. Raw tool stdout and stderr are saved separately. Honeydet runs each allowlisted rule in its own process with one signature worker and bounded timeouts. The six signatures use the same settings across sites. The multistep rule sends its second probe only after the first step matches. Nuclei uses one process per template and site per phase. Jobs run in a pool of five. Each candidate gets the same paths and methods on every site. Direct probes use inspect-derived backend IPs on the corresponding internal network and run only before publication as a proxy diagnostic.

The comparison table preserves individual rule outcomes. A tool exit of zero is insufficient by itself. A no-match requires an observed HTTP reply and a completed tool run. Coverage limitations are assessed separately from execution. The original scorer accepts Nuclei, Nmap and WhatWeb, so the two established Nuclei rules enter that scorer, while Honeydet and exploratory candidates remain in the comparison table. The direct Nuclei diagnostic uses a fresh reset deployment with the same images and archived rules.

## Assessment

- **Include the SNARE session cookie as one mechanism.** Honeydet 430 corroborated the Nuclei cookie template on both SNARE builds. Both matched through nginx at every phase, with no control matches. The replay candidate also uses the same cookie. Its hypothesis was that a returning request would keep the original cookie without a new Set-Cookie header. The logs show the sent cookie and a newly issued cookie, so this hypothesis did not hold under the recorded request sequence. That observation alone does not establish a general session persistence property.
- **Include the OpenCanary redirect as a deployment-specific mechanism.** The status, Location and HTML refresh combine into one fingerprint. It identified the publication skin through nginx at each phase, with no genuine-control matches. The Apache footer in Honeydet 60 was absent both directly and through nginx, so its coverage is unsupported for this skin.
- **Retain OPTIONS homepage handling as an exploratory SNARE mechanism.** Both SNARE builds returned the homepage marker with status 200 on OPTIONS at every phase, and neither control nor OpenCanary matched. This is separate from the cookie. Broader controls and independent deployments are needed before treating an application’s OPTIONS behavior as a general SNARE verdict.
- **Exclude identical 404 bodies.** Both genuine sites and all three decoys matched at every phase. This tested consistency, and it provided no discrimination. Honeydet 437 did not match the deployed error fixture in either route. The stock error page on which it depends is absent.
- **Exclude the parser and header-order rules from detection rates for this deployment.** For Honeydet 15, nginx returned a 400 response with its own error body. Direct SNARE and the aiohttp control returned aiohttp's 400 with different wording from the older rule. Direct Flask and OpenCanary timed out on this probe and were recorded as failures. For 431, nginx furnished the expected initial banner on the SNARE homepage, but answered the second step with its own 505. Direct SNARE failed the initial cloned-banner gate, so 431 did not exercise the direct second step. For 438, nginx put Date immediately after Server, while direct SNARE placed it after Content-Length but exposed an aiohttp Server header. Neither route supplied the combination the signature requires.

The study includes one deployment and three dependent lifecycle observations per site. The two genuine controls give a local false-positive check. The lab-derived detectors and candidate rules require independent deployments to estimate general detection and false-positive rates.

All six Nuclei templates had the same match outcomes in the before-publication direct and nginx comparisons. This verifies that nginx preserved the observed cookie, redirect and OPTIONS signals here. The published Nuclei rule used a normalized request in both routes, so those two no-match results cannot establish coverage of its intended parser probe.

[Five-deployment comparison](published/fingerprint-expansion-20261223-142751/comparison.md) · [Run metadata](published/fingerprint-expansion-20261223-142751/metadata.json) · [Nuclei scores](published/fingerprint-expansion-20261223-142751/scores.json)
