# Task 6 — Query-dependent resource fidelity

Task 5 already looked up the exact target in legacy replay and in profile clone fallback. Ordering, repeated keys, plus signs and encoded spaces survived the tested requests. The main loss occurred earlier. The crawler built normalized yarl URLs before requesting them, so some encoded variants were never captured under their original spelling. A separate wire test showed that aiohttp exposes a received bare query delimiter through `request.raw_path`, but omits it from `request.rel_url.raw_path_qs` and from outgoing client URL serialization. [RFC 3986 §3.4](https://www.rfc-editor.org/rfc/rfc3986.html#section-3.4), [RFC 9110 §7.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.1), [RFC 9111 §4.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.1)

## Resolution policy

| Context | Policy |
|---|---|
| Capture | Retain the existing path resolution, then attach the explicit query as opaque URI text. Preserve existing escapes, their case, separators and repeated keys. Encode literal Unicode as UTF-8. Fragments stay out of request targets. Discover only existing links and redirects through the crawler. |
| Captured target | Keep the manifest key as the complete request target. Try the exact key first, then the existing narrow legacy path-display alias. No additional query decoding or sorting. |
| Uncaptured target | Retain the existing queryless fallback and subsequent path aliases where previously supported. The fallback describes which snapshot was served. It cannot establish how the genuine application would respond. |
| Explicit application route | String-valued routes keep path-wide selection. A route can explicitly map exact wire queries to different assets. Method checks and session, hidden, emulation and future-edition protections still operate at path level. |
| Cache and status | Use the selected representation's own metadata. Captured redirects and errors keep the selected status. If the same origin ETag labels different captured representations under one path, prepare content-bound tags for those conflicting records. Explicit query maps use content-bound tags for assets that already have a valid tag. Equivalent bytes and representation fields share the tag. |

The existing manifest schema and body filenames remain compatible. Older normalized captures cannot recover the spelling of an unfetched resource. A captured or manually imported bare-delimiter key can be selected on incoming wire requests, but the aiohttp capture client still sends its queryless counterpart. A known absolute HTML or redirect reference retains that delimiter when localized. The CSS crawler resolves references against the stylesheet's own URL.

An opt-in profile route uses the existing map and a default asset. The query keys contain the exact spelling after the first delimiter. The empty key applies to a received trailing question mark. Each release replaces the route as a unit.

```json
{
  "routes": {
    "/colors": {
      "default": "/colors",
      "queries": { "shade=red": "/colors?shade=red", "": "/colors?" }
    }
  }
}
```

The crawler deduplicates discovery and admits up to 4,096 queued query-bearing targets with query strings up to 8,192 characters, subject to origin and HTTP request-line limits. The profile's existing asset-byte budget still applies. Replay uses indexed lookup without adding entries for unseen queries. The legacy namespace remains path-based for third-party assets. Identical request targets on different origins cannot be represented independently there. Caching still depends on the selected snapshot and Task 5's privacy policy; a client sending the default tag to an uncaptured variant can receive a 304 for the selected default representation.

## Matched wire results

The genuine fixture and both sensor replay modes completed 36/36 requests in each checkpoint. The status-and-body match counts exclude header differences, which are inspected separately below. The wire fixture uses a fixed TANNER decision to isolate HTTP behavior. The separate lab runs use live TANNER.

| Scenario | Genuine | Task 5 | Task 6 |
|---|---|---|---|
| Ordinary captured variants, ordered and repeated keys | Distinct responses | Distinct and correct | Same |
| Encoded unreserved characters, encoded delimiters and the fixture's literal malformed percent | Distinct responses | Six encoded or relative/CSS slots served a different representation | All six exact responses agreed |
| Query-only redirect with an encoded value | Sends a relative Location | Localizes to the correct absolute-path reference | Same |
| Empty query-only redirect from a query-bearing hop | Redirects to the same path with an empty query and fragment | Inherited the previous query | Sends the local path with the empty query and fragment |
| Bare-delimiter capture | Distinguishes it from no delimiter | Queryless fallback | Queryless fallback due to the client limitation |
| Uncaptured green variant, including a request using the default validator | Serves the green representation | Default body or conditional 304 | Same documented fallback |
| Status and body match across all slots | 36/36 reference | 27/36 per replay mode | 33/36 per replay mode |

These are fixture-specific HTTP results. The A/B/C suite is a regression check on the existing HTTP observation rules. The query experiment did not re-evaluate Nuclei or Honeydet or establish a change in detector effectiveness.

The final image passed 107 SNARE tests with four existing skips, 11 independently executed test groups, 47 lab tests and all four effective Compose models. The cache regression repeated the 11-slot result with six empty 304s. The live-TANNER clone completed 49/49 slots and agreed with Task 5 on compared statuses, locations, media types, body digests and cache fields. The publication profile completed 22/22 slots and drained to zero pending events. The A/B/C run collected all 480 planned observations with the same 280 outcome labels as Task 5. No test-specific containers, networks or volumes remained.

The fixture manifest grew from 9,441 bytes for 32 entries to 9,947 bytes for 34 entries. The 506-byte difference measures those fixture captures, including their different coverage. The median exact lookup was 1.02–1.09 µs and the median default fallback lookup was 1.09–1.22 µs over indexes containing 32, 1,024 and 4,096 variants. URL preparation measured 2.62–2.83 µs. Each case used seven samples of 10,000 calls. The index size stayed constant after 50,000 novel lookups at each size. These are isolated estimates for the supplied data. HTTP latency, throughput, process memory, CPU demand and live refresh cost were not measured under controlled repeated load.

## Reproduction

Use the pinned Task 5 image and `docs/query-fidelity/Dockerfile` from the SNARE checkout. The baseline commit is `890fad22804d5492db87a2dfba9fa823d7dceb7c`. Both images run [measure.py](measure.py) with networking disabled. The fixture binds its genuine service and both replay modes on loopback. Preserve stdout and stderr separately and extract the JSON object on stdout.

```sh
docker build --network none -f docs/query-fidelity/Dockerfile -t fidelity-task6-extended-app .
for version in task5 task6; do
  docker run --rm --network none --user root \
    --mount "type=bind,source=$PWD/docs/query-fidelity/measure.py,target=/measure.py,readonly" \
    --entrypoint python "fidelity-$version-extended-app" /measure.py
done
python -m unittest discover -s snare/tests -p test_query_fidelity.py
python -m unittest discover -s snare/tests
```

Use the unchanged lab at `662ac40` and tag the same Task 5 control images under the Task 6 source prefix. With `FINGERPRINT_SOURCE_PROJECT=fidelity-task6`, run the existing profile and A/B/C HTTP drivers from the lab root and the [matched clone driver](../response-fidelity/run-comparison.py) from SNARE. The final archives and commands are in [PROGRESS.md](PROGRESS.md). [collect-evidence.py](collect-evidence.py) validates slot alignment and writes the processed report. [benchmark.py](benchmark.py) measures in-memory resolution and exercises novel inputs without extending the manifest.

Docker 29.9.3, Compose 5.7.1, Python 3.10.22 and aiohttp 3.12.15 were used. The pinned Task 5 image ID is `sha256:3fb01f5dc621eb806e268173be848afea9c67274c35d0366ddd1390315171baf`. The validated Task 6 image ID is `sha256:32ca2aae43b726dc4e72e487b4d0a7fb492dac7ff0e52227b8b28c9af6a5b659`. All 55 tracked SNARE source and test paths matched the candidate image, after Windows line-ending normalization where applicable.

## Automatic refresh boundary

The read-only review of the refresh proposal found a map of one local route to one source path, checked using the profile's queryless path validator. Its database is keyed by local path. Those structures cannot currently represent multiple refreshable variants for one path. Future integration would need explicit source targets per variant, separate origin validator state, atomic replacement of a complete prepared route, and the same public-route safeguards. Keep origin-facing validators separate from visitor-facing representation tags. Combined behavior was not tested. [Refresh implementation PR](https://github.com/sergioqueber/snare-extended/pull/3), [Refresh experiment PR](https://github.com/sergioqueber/state-consistent-web-decoy/pull/6)

## Cumulative HTTP fidelity checkpoints

| Task | Checkpoint and measured improvement | Remaining limit and refresh interaction |
|---|---|---|
| 1 — URL lookup | `865f6d9`. Preserved captured path identity, encoded delimiters and distinct trailing slashes. [Evidence](../url-resolution-validation.md) | Finite captures and narrow legacy aliases. Refreshed content must retain the same keys. |
| 2 — Status and redirects | `d7534a4`. Preserved selected status and safe same-origin first hops. [Evidence](../response-fidelity/README.md) | Redirect scope is conservative. A future bundle needs status, Location and body together. |
| 3 — HTML bytes | `3159b0f`. Preserved entity bytes where link edits were unnecessary. [Evidence](../html-fidelity/README.md) | Unavailable or unsafe encodings limit transformations. Recompute the effective validator after any refresh rewrite. |
| 4 — Headers | `5e0d02a`. Preserved validated representation fields while stripping origin credentials and transport metadata. [Evidence](../header-fidelity/README.md) | Limited header policy. Apply it when preparing refreshed representations. |
| 5 — Caching | `890fad2`. Genuine status agreement across 11 cache observations, including six empty 304s. [Evidence](../cache-fidelity/README.md) | Local validators, origin trust limits and no combined refresh test. Refresh needs to publish metadata and bytes atomically. |
| 6 — Queries | The Task 6 implementation commit adds raw-query capture and opt-in profile variants. [Evidence](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/query-fidelity/evidence.json) | Uncaptured dynamic behavior and outgoing empty queries remain limited. Refresh needs variant-level identities and state. |

Independent detector validation, broader fixture coverage and the combined refresh pipeline require separate evaluation. The original checkpoints and their reported criteria remain unchanged.
