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

## Recurrence, 2026-12-14 (Stage 14 close, full host run)
`tests/test_save_bundle.py::test_save_bundle_overwrite_allowed` failed once (`success` False) and
passed in that file alone (57 tests). The Job's `job.log` kept the exception the overwrite reports:

    save_results_bundle 'replaceable' failed: Could not write bundle: [WinError 5] Access is denied:
    '...\\saved_results\\.replaceable.partial' -> '...\\saved_results\\replaceable'

So it is the second rename (`staging_dir.rename(bundle_dir)`), about 60 ms after the staging
folder was written and the old bundle moved aside. Windows refuses a directory rename while another
process holds a handle in it; which process held it is unverified (the search indexer or the
virus scanner are the usual ones). Likely fix: retry that rename a few times with a short back-off
on `PermissionError` on Windows, which needs an `/approve-fix`.
