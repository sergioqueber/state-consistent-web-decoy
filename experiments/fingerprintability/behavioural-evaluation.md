# State-based behavioural evaluation

## What the existing study covered

The study runner already read the homepage, current release notes and a fixed edition-one URL before publication, after publication and after process restart. It compared status, edition and paragraph text with a genuine reference. The original trace includes visitor and request IDs. Its TANNER event reconciliation measured whether recorded session IDs stayed stable or appeared under multiple visitors. Those event IDs are internal. They cannot serve as detector inputs. The earlier Nuclei/Honeydet verdict scorer consumes explicit detection labels, so this experiment keeps its correctness measurements and exploratory signals separate from that scorer.

The new client reuses the study parser, visitor count, lifecycle endpoints and reference sites. It discovers the edition link from the initial notes response, follows redirects, preserves independent cookie jars, and retains visible response facts and one-way hashes of cookie values. It executes three schedules: no publication, simultaneous publication, and staggered publication where Flask advances at the middle phase and aiohttp advances just before restart. The two genuine Flask session controls use the real site with a test-only cookie policy, one stable per client and one deliberately rotating. They run in a separate loopback fixture and provide session observations only.

A uses the existing nginx proxies. B reaches the same backend processes on internal Docker networks. C reuses the standard/default deployment and tests homepage preservation and fresh-cookie overlap. The C sites do not share the publication protocol or historical resources, and C uses fresh jars in both snapshots. Publication metrics and returning-session continuity are therefore N/A in C. The stock nginx and Apache sites act as C controls. The original and extended SNARE services use the same request budgets and phase boundaries.

## Metrics

| Metric | Numerator | Denominator and scope |
|---|---|---|
| Current-content correctness | HTTP 200 current reads whose edition and normalized paragraphs match the applicable expected version | All homepage/current-notes reads in A/B. The correctness oracle uses the planned site schedule. Frozen sites are expected to stay at edition 1 in this deployment. |
| Content staleness under a shared schedule | Successful edition-marked current reads that still show edition 1 | Successful edition-marked current reads after the first planned publication, in simultaneous or staggered runs. This deliberately applies a common deadline and is separate from site-specific correctness. |
| Cross-page disagreement | Paired homepage/notes reads with different observable edition markers | Pairs where both pages returned HTTP 200 with a usable marker. Pair coverage is reported separately. A second metric checks whether the notes preserve the homepage’s shared paragraph text as a prefix, a property of the lab template. |
| Historical preservation | Successful later reads of the originally linked edition that retain its edition-one text | Later reads of the discovered initial bookmark. With no discovered and successful baseline there is no preservation denominator. |
| Session consistency | Eligible consecutive responses where every previously visible cookie name retains its value in the jar | Consecutive HTTP 200 observations within an independent jar where the first jar has a visible cookie. Returning-jar and phase-boundary subsets are separate columns. A rotating cookie can be intentional. |
| Fresh-client cookie overlap | Pairs of independent fresh jars whose first homepage response leaves at least one identical cookie name/value pair | Same-phase pairs with a visible cookie in both jars. No-cookie sites are N/A. Clients share a runner network origin, so the result does not establish server-side access to another visitor’s state. |
| Restart representation preservation | Paired resources whose status and response-body SHA-256 are identical | Returning-visitor pairs surrounding the restart in A/B. Staggered aiohttp is excluded because publication intervenes. C compares six fixed homepage observation slots per site with fresh jars. This measures exact external representation, including any dynamic HTML. |
| Behavioural detection and false positives | No validated class verdict was established | The experiment reports candidate observations and genuine counterexamples. Detector rates remain N/A. The repeated visits within each deployment are dependent. |

The exploratory frozen-site heuristic sees only whether all compared current pages remain at edition 1. It flags both genuine sites in the steady control. A partial look after the first publication would also flag the deliberately delayed genuine aiohttp site. The scorer’s correctness schedule and any internal TANNER events are excluded from that heuristic.

## Verified Python results

In A and B, all five sites met the configured current-content expectations in each schedule. In the simultaneous publication scenario, both genuine sites advanced while all three frozen sites stayed at edition 1. In the staggered scenario, the genuine aiohttp site was stale on 24/48 successful post-first-publication reads under the shared deadline, while it met its own schedule on 72/72 current reads. Across A/B, every group had zero cross-page edition and shared-text disagreements out of 36 pairs, and preserved the discovered bookmark on 24/24 later reads.

| Site in A and B, simultaneous publication | Shared-schedule staleness | Cross-page disagreement | Bookmark preserved | Post-restart representation | Fresh cookie overlap |
|---|---:|---:|---:|---:|---:|
| Flask | 0/48 | 0/36 | 24/24 | 18/18 | N/A |
| aiohttp | 0/48 | 0/36 | 24/24 | 18/18 | N/A |
| Original SNARE | 48/48 | 0/36 | 24/24 | 18/18 | 45/45 |
| Extended SNARE | 48/48 | 0/36 | 24/24 | 18/18 | 45/45 |
| OpenCanary | 48/48 | 0/36 | 24/24 | 18/18 | N/A |

For each SNARE build in the simultaneous publication scenario, visible cookies remained stable on 24/84 eligible transitions but on 12/12 returning phase-boundary transitions. The narrower boundary metric can miss changes within a visit. Both builds showed fresh-jar overlap in A, B and C. In C each SNARE build showed 30/30 same-phase fresh pairs sharing a cookie value. Each of C's five sites preserved its homepage on 6/6 restart comparisons. The rotating Flask session control showed 0/6 stable transitions and the stable control 6/6. Both had zero shared values across 30 same-phase fresh pairs. This falsifies cookie churn by itself as a discriminator. Cookie overlap remains exploratory and may depend on the shared IP and request pattern.

## Reproduce

The scripts use the existing study and detector images and the earlier C Compose configuration. No honeypot implementation edits are required. The C override only adds a client service with access to the two internal networks.

```powershell
python run-behavioural-study.py ab
python run-behavioural-study.py c
python score-behavioural-study.py <ab-archive> <c-archive>
python run-behavioural-study.py nuclei
```

The Python runner owns lifecycle sequencing, bookmark discovery, cookie-jar isolation, and cross-phase comparisons. The Nuclei candidate issues a two-read homepage/notes comparison and reports agreement or disagreement of observable edition markers. It has no publication, TANNER, or restart inputs. Use it as a bounded diagnostic for compatible sites, and use Python as the primary measurement for time, individual visitors, redirects, and persistence. [Nuclei template structure](https://docs.projectdiscovery.io/templates/structure)

In the snapshot validation, Nuclei reported agreement on both routes for Flask, aiohttp and both SNARE builds. Neither raw requests nor the revised URL-list template yielded a usable OpenCanary verdict. Nuclei logged a redirect execution issue through nginx. In direct mode the trace included the redirect and both successful representations, but the paired matcher gave no result. The Python client's redirect-aware observation did yield comparable OpenCanary pages. The disagreement branch was exercised on these deployments without a positive disagreement example, so its sensitivity is unmeasured.

The final Python archives contain 3,408 response observations, including the legitimate session controls, with zero transport failures. The Nuclei validation is kept separately from that count.

Retain the lifecycle correctness metrics as the main behavioural suite. Keep shared-cookie overlap as a hypothesis to test with independent client origins, other legitimate session services, and independently repeated deployments. The three schedules establish why a missing update alone cannot be a honeypot verdict.
