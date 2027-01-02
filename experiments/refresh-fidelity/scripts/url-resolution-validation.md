# STANNER URL resolution and resource lookup

## Base and scope

This branch starts at SNARE PR #2 head `92f73e302f0f5032796782504ffbf9ce5df1ec8f`. Lab PR #5 provides the generalised profile configuration, and PR #7 provides the observation tooling used here at `662ac40f7d85bb17c228d8330662b5a9a28f5e73a32ef63f2e6b5cf8edbae29b`. Both candidate and baseline use extended TANNER `232a6fa1e8fd7ad35317337e15bcf119624db4d5`. The unmodified original control uses SNARE `b17fdfe7c2ba3ac540548763d73fc475cfc185c4` and TANNER `3bc9ae2831db2d7e9c3aa3fb98b3b3a6fc73b18c`. [SNARE PR #2](https://github.com/sergioqueber/snare-extended/pull/2) · [Lab PR #5](https://github.com/sergioqueber/state-consistent-web-decoy/pull/5) · [Lab PR #7](https://github.com/sergioqueber/state-consistent-web-decoy/pull/7)

The lab's refresh PR `d73dafe` contains a Compose overlay, a refresh profile, an external re-clone job for stock SNARE and a measurement runner. It declares the generalisation PR as a prerequisite. The integrated profile describes a background worker's inputs and explicit path-to-resource mapping. The worker itself was not found on the three advertised SNARE branches or at the verified implementation head. The change leaves the explicit profile and snapshot contracts in place. Compatibility with the worker remains unverified. [Lab PR #6](https://github.com/sergioqueber/state-consistent-web-decoy/pull/6)

## Cause and implementation

Clone metadata already captured slash-terminated keys. The legacy handler collapsed consecutive slashes, stripped the final slash and decoded the target before looking it up. It missed a captured slash-only resource and could return the wrong representation when two resources shared a normalised spelling. The cloner's display-form keys also collapsed escaped separators such as an encoded slash. The old root alias could place the site root and an independently captured `/index.html` at the same key.

- New captures store the encoded request target that the cloner sends, including the path and query. Rewritten same-site links use the encoded spelling. The root has its own `/` key.
- Legacy replay first checks the exact target. On a miss it can use a narrowly decoded legacy display key, then the path without its query. It retains the configured index fallback at the root and a one-way slash-to-bare alias after the direct candidates. It never collapses repeated slashes, decodes a delimiter into path structure, or decodes twice.
- Profile routes retain their existing decoded-path dispatch and method checks. Only implicit clone fallback uses the raw path to distinguish captures. Hidden paths and reserved routes remain excluded. An older profile manifest can continue to name `/index.html` as its root asset when the capture only has `/`.
- Lookup returns 404 if the selected entry has no readable body because the file is absent. It does not substitute a different key in that case. Existing telemetry path representation and the separate emulation response types are preserved.

The metadata remains a mapping from target keys to the same body-file and header records. Request handling uses a few dictionary lookups and does not add a per-resource index. The cloner still follows redirects and only captures the target spelling produced by its URL library. Escaped query delimiters are not decoded as a legacy alias, and complex query spellings were outside this task. This work does not reproduce redirect statuses, invent missing query variants or make guarantees about URL transformations performed by proxies or the origin.

## Reproduction

Use the pinned sibling repositories and the lab image build procedure from PR #7. In separate work directories, build the baseline with SNARE at `92f73e3` and the candidate with this branch checked out. Keep the same base images, TANNER, original controls, profile, fixture and lab revision. The measured candidate image was created by copying only the branch's `snare/` package and `bin/snare` over the baseline extended SNARE image. No package installation was performed for that image layer.

Run the following from the lab root. Set `FINGERPRINT_SOURCE_PROJECT` to the appropriate image prefix for each checkout. The targeted clone experiment uses an identical old-format fixture generated with original SNARE in both runs. The loopback unit test independently verifies a fresh capture with the changed cloner.

```sh
python experiments/fingerprintability/run-targeted-investigation.py clone
python experiments/fingerprintability/run-targeted-investigation.py profile
python experiments/fingerprintability/run-observation-expansion.py http --configuration all
```

For SNARE regression tests, run `python -m unittest snare.tests.test_resource_lookup` and `python -m unittest discover -s snare/tests` with the lab SNARE dependencies. Tests that open HTTP connections use only a temporary loopback service.

## Critical review

This was a separate **self-review** after the functional implementation. It did not involve an independent reviewer.

- Reviewed delimiter decoding, repeated slashes, malformed escapes, dot segments, and double escapes at the metadata lookup boundary. Request targets select dictionary keys. Only the configured metadata supplies body filenames. The tests verify misses for malformed or ambiguous fallback candidates without normalising them to captured resources.
- Confirmed that the decoded profile path is still checked against hidden and reserved routes before looking at raw clone candidates. Added coverage for encoded separators in this boundary and for an encoded question mark that belongs to a path rather than a query.
- Found that a legacy index reference in an error-page declaration can resolve to the new literal root key. Both the reference and the stored key are now excluded from implicit fallback, so the error asset cannot surface as a successful root response.
- Found that the first encoded visit key distinguished an empty URL path from an explicit root slash even though both send `/`. The final visit key uses the origin and transmitted path/query for URLs with a scheme. Scheme-relative links keep their authority, and client-side fragments stay out of the crawl identity.
- Verified that an exact key whose body file is missing cannot yield an empty successful result or select the alias's body. Reviewed the existing client and server cleanup paths. No new persistent clients, sockets or Docker volumes were introduced.
- Full-suite validation exposed shared aiohttp mocks that leaked into later tests and had masked external requests in old cloner fixtures. The fixtures now restore their mocks and test cloner startup and moved-root handling locally. An existing telemetry assertion was updated to match the pinned aiohttp origin-form representation. Production telemetry code was left unchanged.

The report assesses URL fidelity only. Earlier signature findings are retained as a separate experiment. No detector-rate improvement can be inferred from these route results.

## Measured results

| Path | Genuine fixture | Original SNARE | STANNER baseline | STANNER candidate |
|---|---:|---:|---:|---:|
| `/only-slash/` | 200 | 404 | 404 | 200 |
| `/only-slash` | 308 | 404 | 404 | 404 |
| `/directory/` | 200 | 200 | 200 | 200 |
| `/directory` | 308 | 200 | 200 | 200 |

Both matched clone runs recorded 49/49 planned observations. The 33 genuine and original-control observations matched across runs on the compared status, location, media type and body fields. The 16 STANNER observations changed on the captured slash-only resource and matched on all other measured responses. The uncaptured slashless form still returns 404. The clone still serves captured redirect destinations with 200. Captured red and blue query variants remained distinct, and the uncaptured green variant still replayed the default. [Upstream SNARE #339](https://github.com/mushorg/snare/issues/339)

The profiled run recorded 22/22 observations. Preview still returned the supplied text. The independent reading list stayed empty, the returning visitor retained edition one through restart, and the brief TANNER outage left zero pending events at collection. The full A/B/C HTTP run recorded 480/480 observations. All 280 per-check outcome labels matched the archived baseline, including the four expected publication disagreements on the frozen original SNARE fixture. Attempts whose temporary suffix produced an invalid Docker image tag were retained as incomplete. The completed run restricted the generated suffix to lowercase letters and digits in the calling process. The lab runner and measurement plan are unchanged.

The three new SNARE tests and the relevant profile, handler and cloner modules passed in isolation. Full SNARE discovery ran 83 tests with 79 passed and four existing skips. The lab suites passed all 47 tests. Full TANNER discovery was also attempted on the unchanged image. It did not pass in the isolated unit-test container, where upstream tests expect Redis, a Docker socket, optional dependencies or network access. The paired laboratory runs exercised running TANNER on each deployment, including the existing profiled decision round trip and telemetry delivery. Generic vulnerability emulators retained the baseline settings.

The [processed evidence](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/url-resolution-evidence.json) records run identifiers, response digests, image identities, source and profile digests, and the archive comparisons. The [pinned archive](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/README.md) preserves the raw runs and their checksums. The candidate provenance was sampled before the commit, so its checkout records the base plus local changes. The running package digests matched the candidate checkout in the final runs.
