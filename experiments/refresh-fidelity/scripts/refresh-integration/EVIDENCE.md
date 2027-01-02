# HTTP fidelity and refresh evidence

The cross-system archive in `state-consistent-web-decoy` preserves the raw results, experimental configurations, run plans, processed comparisons and figures for this integration. The [archive guide](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/README.md) describes the scope at the [published archive commit](https://github.com/sergioqueber/state-consistent-web-decoy/commit/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b).

- The [archive manifest](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/manifest.json) records source revisions, artifact sizes and SHA-256 digests. The [raw-file manifest](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/raw-files.jsonl) records the path and SHA-256 digest of every raw file.
- The [integration runs bundle](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/raw/integration-runs.tar.gz) and [HTTP fidelity runs bundle](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/raw/http-fidelity-runs.tar.gz) contain the original run directories. Use the raw-file manifest to locate the run IDs cited in the reports.
- The [processed comparisons and figures](https://github.com/sergioqueber/state-consistent-web-decoy/tree/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs) preserve the published outputs. [Task 4 provenance](task4/provenance.json) also remains in this repository.

## Reproduce the published results

From `experiments/refresh-fidelity` in a checkout of the archive commit, use Python 3.12 and Matplotlib 3.9.2. Pass the verifier a local SNARE checkout at [commit `2794c66`](https://github.com/sergioqueber/snare-extended/tree/2794c66f00c62858c1b0a25ea5a0392559d1f5e5).

```sh
python verify.py --snare /path/to/snare-extended
```

The [verifier](https://github.com/sergioqueber/state-consistent-web-decoy/blob/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/verify.py) checks artifact and raw-file digests, then reconstructs the comparisons, figures, offline audit and private Date benchmark from the saved evidence. Omit `--snare` to verify digests alone.

The HTML and header fidelity summarizers read `docs/response-fidelity/evidence.json` from the SNARE checkout. If running either summarizer separately on the cleaned branch, use a disposable checkout, save the [archived response-fidelity comparison](https://raw.githubusercontent.com/sergioqueber/state-consistent-web-decoy/90c62d102da56695e2960feb4eee1394636f842e7a59cf3c3d2e0fa2eecd3b9b/experiments/refresh-fidelity/processed/docs/response-fidelity/evidence.json) to that path, and verify its SHA-256 digest against the archive manifest before running the summarizer.
