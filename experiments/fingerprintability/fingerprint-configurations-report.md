# Fingerprintability across three deployment configurations

## Design and reproduction

| Configuration | Request path | Fixtures and controls | Phases |
|---|---|---|---|
| A | nginx proxies | Existing publication fixtures, genuine Flask and aiohttp controls | Before, published, restarted |
| B | Direct application backends | Same running applications, image IDs, fixtures and controls as A | Before, published, restarted |
| C | Direct application endpoints | Both SNARE builds share one upstream clone of a genuine stock nginx site. OpenCanary uses its default `basicLogin` HTTP skin and default banner. Stock nginx and Apache serve the genuine controls. | Initial and restarted. The static fixture and default skin do not support publication. |

C serves a small local static site from unmodified nginx error handling. The original upstream SNARE cloner captures the homepage and stock 404. Both SNARE builds mount the result read-only and use separate TANNER/Redis instances. Apache is a genuine control for the default OpenCanary skin’s Apache-style response, with its normal error handling and server signature enabled. No SNARE, TANNER, or OpenCanary source edits were required. C changes the fixture, skin, and controls together, so its contrast with B establishes applicability under these conditions. It does not isolate a software-version effect.

All scans target the local Compose services on internal networks. Honeydet uses only IDs 15, 60, 430, 431, 437 and 438 from its pinned catalog. The published Nuclei SNARE rule and the five existing custom templates are evaluated as archived. The request budget is fixed per template or signature. Honeydet 431 conditionally issues a second probe when the first response passes its gate. Nuclei templates use independent processes and fresh cookie state. TANNER emulator probes are outside this HTTP fingerprint set.

With the earlier study and pilot images already built, run from the evaluation workspace:

```powershell
python run-fingerprint-expansion.py --paired-routes
docker pull httpd:2.4-alpine
python run-fingerprint-config-c.py
python summarize-fingerprint-configurations.py <A-B-archive> <C-archive> --output runs/COMPARISON
```

The two archives contain each rule’s hash, pinned detector revisions, image IDs, request/response logs, execution status and processed results. A/B metadata also records the source revisions and working-tree status of the lab and sibling checkouts. C reuses the SNARE, TANNER and OpenCanary images from A/B. The scanner settings and rule sources are described in [the earlier methodology](fingerprint-expansion-method.md).

## What changed signature applicability

| Signature | Evidence and interpretation |
|---|---|
| Honeydet 15 | nginx returned its own parser response in A. In B and C, direct SNARE's aiohttp 3.12.15 returned a 400 with different wording from the legacy substring. The aiohttp reference in B exposed the same parser behavior. Treat unanswered probes as transport failures. |
| Honeydet 60 | A and B served the custom publication error fixture. C's default OpenCanary skin returned the Apache-style footer required by the rule. The genuine Apache control included its host and port in the footer and did not match. This contrast supports a skin dependency. |
| Honeydet 430 | Both SNARE builds exposed the same UUIDv4 cookie in every configuration. The custom Nuclei cookie check corroborates this behavior. Count them as a single mechanism. |
| Honeydet 431 | In A, nginx supplied the initial server banner and returned its own 505 to the second request. Direct SNARE in B lacked the required cloned product banner, so its second step was gated. In C the clone supplied the banner and triggered the second step, but aiohttp 3.12.15 still returned different parser text. The template needs both stages. |
| Honeydet 437 | The required reserialized stock 404 was absent in A and B. The C cloner archive records `<hr/>`, which the two SNARE builds replayed, while the actual nginx control emitted `<hr>`. |
| Honeydet 438 | A's nginx ordered Date before Content-Length. B's direct SNARE ordered them the other way but advertised aiohttp, so the full matcher was absent. C's direct clone preserved the nginx Server header and appended Content-Length before Date, meeting both conditions. |
| Published Nuclei SNARE | The unmodified Nuclei 3.11.1 execution normalizes the request line to HTTP/1.1. Its no-match observations give no coverage of the intended invalid-version parser probe. |

Use the cookie as the primary SNARE fingerprint in this suite. Keep 437 and 438 as conditional checks for deployments with stock cloned error pages and cloned server headers respectively. Use Honeydet 60 as a default-skin OpenCanary check. The custom redirect rule also matched the default skin and remains the only tested positive OpenCanary rule for the publication fixture. Treat OPTIONS as an additional candidate whose success depends on the fixture and whose specificity still needs independent validation. Keep identical-404 and returning-cookie behavior as diagnostic checks, and report the two legacy parser signatures with their coverage limitations.

## Verified outcomes

A reproduced all 180 signature outcomes from the prior proxied run. B preserved every positive detection, with six Honeydet 15 timeouts across direct Flask and OpenCanary. C yielded 118 completed observations and two Honeydet 15 timeouts on OpenCanary. In C, 60, 437 and 438 all still matched their respective honeypots after restart and matched neither genuine control. OPTIONS matched both SNARE builds and no genuine control in all three configurations. The equal-404 test matched both genuine controls in A/B and Apache in C. The session replay candidate produced no matches.

The original and extended SNARE and TANNER image IDs, as well as the OpenCanary image ID, were equal across configurations. Direct C responses exposed nginx 1.28.3, genuine Apache 2.4.72 and aiohttp 3.12.15. The OpenCanary response banner claims Apache 2.2.22, which is an emulated banner. Each configuration is one deployment; lifecycle observations share that deployment.

[Three-configuration matrix](published/fingerprint-config-c-20261223-144338/comparison-abc.md) · [A/B archive](published/fingerprint-config-ab-20261223-144136) · [C archive](published/fingerprint-config-c-20261223-144338)
