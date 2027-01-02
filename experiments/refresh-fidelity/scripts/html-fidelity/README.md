# Task 3 — HTML content fidelity

## Implementation

Task 3 extends `d7534a4`. Task 2 had already recovered the status and first-hop location, but the cloner serialized every HTML document through BeautifulSoup. Unprofiled replay parsed those bytes again through `HtmlHandler`, even with dorks disabled. The profile already returned prepared bodies as bytes. The generic legacy 404 separately used a Jinja template loaded from the capture.

- **Capture.** A lightweight HTML scanner finds navigational attributes and their source spans. It keeps link discovery separate from rewriting and avoids serialization. It replaces only attribute values that need localization or canonicalization, including absolute references and relative links whose destination would change under the existing trailing-slash alias. It preserves comments, tag layout, attribute order, document framing, and untouched attribute bytes. Captured error HTML is eligible for discovery without modification.
- **Replay.** Captured bytes go directly into the response by default. Optional dorks can still generate HTML for a successful, complete HTML response. The handler returns the original representation if no links were inserted. When insertion occurs, it serializes its generated document once in the original encoding. Application-profile and explicit TANNER-generated responses retain their own handling.
- **Generic 404.** The stored artifact is served as literal bytes with its captured or legacy content type. A missing artifact gets a plain fallback. Explicit captured errors still bypass this middleware, and generated 500 templates retain their previous path.
- **Encoding and media.** Only an unambiguous `text/html` media type enters capture or ordinary replay transformation. Encoding uses the BOM, declared charset or in-document declaration when available, falling back to UTF-8. Editing requires a reversible encoding. XHTML, other text, opaque or binary input, and input that cannot be safely decoded retain their bytes. HTTP client decompression remains as in Task 2, so the comparisons are of decoded entity bytes rather than compressed wire transfers.

The scanner is intentionally narrower than a browser parser. Highly malformed markup may be preserved without discovery. It does not interpret JavaScript or add support for attributes the cloner previously ignored. An external or ambiguous HTML base is preserved, with eligible explicit same-origin targets still discoverable. Arbitrary profile aliases can give an unchanged relative link a different base. Opt-in dork injection and startup verification tags can still intentionally change the representation. These results cover the default replay and capture paths.

## Independent review

A separate reviewer checked the implementation after the first functional tests passed. The review found mismatches between captured and literal percent escapes, slash-alias navigation regressions, malformed raw-text and base handling, quadratic whitespace scanning in long tags, redundant encoding work, optional dork fetch failures, and generic 404 header and discovery problems. The follow-up fixes are covered by byte comparisons, long-attribute and deeply nested inputs, literal error-page checks, encoded and alias navigation cases, and the previous lookup and response regression suites. The reviewer performed a static defensive review.

The HTML encoding and attribute helpers are separate from HTTP retrieval. A refresh worker could use the same preparation rules and would need to retain original bytes and the associated content type through snapshot publication. The local refresh implementation was unavailable for inspection or testing. Compatibility remains unverified.

## Reproduction

Use the lab at `662ac40` and the same original SNARE/TANNER and extended TANNER image identities pinned in the Task 2 report. Build the candidate with the same dependencies as Task 2. Run the existing [matched-fixture driver](../response-fidelity/run-comparison.py) once with Task 2 and once with Task 3.

```sh
FINGERPRINT_SOURCE_PROJECT=PREFIX python docs/response-fidelity/run-comparison.py LAB RAW_OUTPUT
python -m unittest snare.tests.test_html_fidelity
python -m unittest discover -s snare/tests
```

In the lab, run `run-targeted-investigation.py profile` and `run-observation-expansion.py http --configuration all` with the Task 3 prefix. Run [benchmark.py](benchmark.py) inside each image without networking. The optional temporary suffix restriction described in Task 2 can be used to keep Compose image names valid.

The [summariser](summarize.py) checks plans and control rows and records image identities, provenance, resource storage, byte digests, execution coverage, and timing samples. Sergio's original STANNER and Task 1 remain separately evaluable through the pinned earlier archives. Original SNARE/TANNER and the genuine service are present in both matched runs.

## Measured results

| GET response | Task 2 compared with genuine | Task 3 compared with genuine |
|---|---|---|
| Captured `/missing-item` 404 | Different body digest and `<hr/>` | Identical body digest and `<hr>` |
| Captured `/form` 200 | Different body digest | Identical body digest |
| Homepage 200 | Identical body digest | Identical body digest |

Both matched runs collected all 49 planned observations. Original and genuine control rows stayed the same. The two form POSTs still replayed the captured HTML form, while genuine Flask returned application JSON. Their candidate byte changes reflect reuse of the improved captured form body. First-hop redirects retained the measured Task 2 statuses and destinations. Both captures had 14 entries and 2,311 metadata bytes. Stored body bytes changed from 774 to 769 in this fixture.

The targeted profile run recorded 22/22 observations, including visitor-state preservation across restart and a drained telemetry queue. The A/B/C run collected all 480 planned observations. All 280 per-check outcome labels matched Task 2. Full SNARE discovery passed 86 tests with four existing skips. The lab suites passed all 47 tests. New and relevant existing SNARE test modules also passed independently.

The [processed evidence](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/html-fidelity/evidence.json) identifies the raw runs and records the full response digests and deployment identities. Raw clone runs include the complete captured resource manifests. The body comparisons establish representation fidelity for the measured resources. Detector effectiveness was outside this evaluation.

## Processing benchmark

The benchmark used three synthetic documents with no links requiring edits and seven timed samples per size after warm-up. For the 268,817-byte document, median capture processing fell from 815 ms to 5.17 ms and no-dork replay processing fell from 649 ms to 0.013 ms. Measured capture CPU time was 815 ms versus 5.17 ms. Peak traced Python allocation during capture fell from approximately 14.15 MB to 0.27 MB. The measurements isolate HTML processing in the pinned images. They exclude HTTP, file I/O, Docker startup, operating-system memory, and documents that need rewrites. They do not measure end-to-end response latency.

For the original collector inputs, see the [archive reproduction guide](../refresh-integration/EVIDENCE.md#reproduce-the-published-results).
