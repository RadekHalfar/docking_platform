# A save-bundle overwrite returned no bundle path once

Status: open
Severity: low

## Evidence
In one full host run during Stage 12's amendment,
`tests/test_save_bundle.py::test_save_bundle_overwrite_with_narrower_scope_drops_stale_artifacts`
failed: `save_results_bundle(..., overwrite=True)` returned no bundle path. It passed in that file
alone (57 tests), in a mixed run (278) and in the whole non-spec suite (2677). Not reproduced.

## Recommendation
It reads like a Windows directory-replace flake in the overwrite path. When it recurs, capture the
exception that the overwrite swallowed before changing anything; compare
`.scratch/stage8-findings/issues/01` and `.scratch/stage9-findings/issues/01`.
