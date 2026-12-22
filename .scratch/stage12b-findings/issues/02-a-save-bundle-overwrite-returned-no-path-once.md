# A save-bundle overwrite returned no bundle path once

Status: closed (R9, `40d7f17`: both bundle renames retry while Windows reports the folder busy)
Severity: medium (it reddened every full host run on Windows on 2026-12-14: three of three)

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

Later in the same session `tests/test_ui_core_save_results.py::test_chat_save_needs_a_name_and_defaults_to_all`
failed the same way on a first save (no overwrite): `Save failed: Could not write bundle:
[WinError 5] ...saved_results\\run1`. It passed on rerun (18 tests). The machine was busy (a
mutation run in Docker). So the rename can fail on any save, not only an overwrite, and any test
that saves a bundle can redden a full host run on Windows.

A third full host run the same day failed
`tests/test_save_bundle.py::test_save_bundle_whose_swap_fails_keeps_the_old_bundle[False]`: the
test's first, unmocked save hit the same `[WinError 5]` on `.trial_a.partial -> trial_a`
(`job.log`), so `saved_results` was empty. That file passes on rerun (57 passed). Three full host
runs, three failures in three different save tests: a green full run on this machine is now luck.
