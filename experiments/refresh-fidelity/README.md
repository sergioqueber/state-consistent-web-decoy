# STANNER HTTP fidelity and refresh evidence

This archive supports [SNARE integration PR #4](https://github.com/sergioqueber/snare-extended/pull/4) at [SNARE commit 2794c66](https://github.com/sergioqueber/snare-extended/tree/2794c66f00c62858c1b0a25ea5a0392559d1f5e5). Production code, tests, protocol, and interpretation remain in SNARE. The lab archive preserves the inputs and results of the cross-system experiments.

- [Manifest](manifest.json) records the source revisions, artifact sizes, bundle SHA-256 hashes, and the checksum of the raw manifest.
- [Raw-file manifest](raw-files.jsonl) records the relative path, bundle, byte count, and SHA-256 of every archived raw file. Bundles preserve the original bytes and layout, including configurations, declared plans, provenance, observations, events, performance samples, benchmark data, and successful and rejected attempts.
- [Processed evidence and figures](processed/docs) contains 15 artifacts copied from the exact SNARE Git blobs. The copy of the full Task 4 provenance remains available here alongside the originals of its result and figures.

The archive covers 7,421 raw files and 35 run IDs referenced by the SNARE reports. The compressed bundles contain original experiment logs, including historic host paths and synthetic test telemetry. Review the intended access and distribution before publishing the bundles. Retain the byte-identical originals if a separate distribution copy needs redaction.

## Verification

Use Python 3.12 and Matplotlib 3.9.2 for figure regeneration. From this directory, pass a SNARE checkout at the pinned commit to the verifier.

```sh
python verify.py --snare /path/to/snare-extended
```

The verifier extracts the checksum-verified bundles into a temporary directory, exports the pinned collector code with canonical Git line endings, and recomputes the outputs without running the deployed services. It checks JSON values, SVG contents, the independent historical comparison, the seven-slot offline audit, and the private Date benchmark table. Omit `--snare` for artifact and raw-file checksum verification alone.

The verified reconstruction reproduced the Task 4 results and all three figures, the Task 1–3 integration evidence, the URL-resolution and response/HTML/header/cache/query fidelity comparisons, and the private Date benchmark table. The original Task 4 and optimization checkpoints and their reported numerical results remain the references.
