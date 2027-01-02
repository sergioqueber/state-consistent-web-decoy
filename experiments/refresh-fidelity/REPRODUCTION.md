# Experimental infrastructure and final performance evidence

This directory supplements the existing STANNER HTTP fidelity
and automatic refresh evidence archive.

## Implementation checkpoint

Repository: sergioqueber/snare-extended

Branch: refresh-fidelity-integration

Validated commit:
6878e83c20f52bba2dfce7983d7b3ef83b43a177

## Archived material

- scripts/: Original experimental scripts, Docker configurations,
  fixtures, intermediate reports and measurement documentation.
- final-performance/: Final performance re-evaluation, including
  processed results, conditions, the exact modified runner and
  compressed raw observations.
- additional-files-manifest.json: SHA256 checksums and file sizes
  for the additional archived material.

Existing historical evidence and manifests remain unchanged.

## Reproduction

The scripts directory preserves the original structure relative
to the SNARE docs/ directory.

Some scripts derive repository paths from their own locations.
For historical reproduction, use a separate SNARE checkout at
the validated implementation checkpoint, preserving the original
directory layout and the required sibling repositories.

Restore the archived scripts under docs/ in that checkout when
necessary. Follow the individual experimental reports for pinned
source revisions, Docker images and reproduction commands.

The scripts are preserved without changing their experimental
workloads or measurement procedures.

## Final performance re-evaluation

The final comparison used four implementation conditions,
five independent deployments per condition, and request rates
of 12 and 60 requests per second.

A total of 7,200 timed HTTP requests were issued.

Automatic refresh was disabled for the direct comparison.

The raw observations can be extracted from:

final-performance/task4-final-runs.tar.gz

The exact adapted runner, processed results and conditions
are also preserved separately.

## Verification

Before publication:

- 75 copied experimental files matched their local originals.
- All 79 additional manifest entries passed SHA256 verification.
- All 858 extracted performance files matched their originals.
- Processed results, conditions and the final runner matched
  their original files.

This relocation does not change the production implementation,
application tests or previously recorded experimental results.

File integrity has been verified. A complete experimental
campaign has not been rerun as part of this relocation.

## Committed archive verification

Of the 75 originally copied experimental files, 15 were
generated Python bytecode caches and were intentionally excluded.

The archive contains 60 experimental files and four additional
performance evidence files covered by the corrected manifest.

Of these 64 files, 45 were byte-identical to their local originals
and 19 differed only in line endings.

The manifest records SHA256 checksums and sizes of committed Git
blob contents, rather than platform-specific checkout contents.

All 59 tracked SNARE relocation candidates are present in the archive.
