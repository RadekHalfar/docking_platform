# Stage 6's atomic-write temp-file check failed once in a full host run, and not again

Status: open (needs a reproduction)
Found in: Stage 8 build, 2026-12-05, in a full host-tier run (`python3 -m pytest -q -x`) on the
Windows host.
Severity: unknown. It may be a flaky test or a real defect. No failure text was captured: the
run's output was cut to its last lines.

## Evidence
- `tests/acceptance/6/test_stage6_atomic_write.py::test_the_temp_file_is_unique_per_call_and_beside_the_target`
  failed once, after 309 other tests passed. The working tree held Stage 8's slices 1–6 and the
  uncommitted slices 7–8.
- It then passed:
  - in isolation on that tree
  - in isolation on the tree with slices 7–8 stashed
  - in a run of all of `tests/acceptance` (923 passed). That run failed elsewhere, on
    Stage 6's box-prompt check, for a known reason (it scripts the default centre that Stage 8
    removes).
- The test patches `os.replace` process-wide and asserts exactly three calls. A thread left
  running by an earlier test that writes JSON through `atomic_write_json` in that window would
  add a fourth call. That is the leading suspect (unverified), and it would make this a test
  isolation problem rather than a writer defect.

## Recommendation
Rerun the full host tier in a loop with `-rA` and the full output kept, until it fails or
20 runs pass. If the extra `os.replace` comes from another thread, have the test count only calls
whose destination is its own target (needs `/amend-acceptance 6`). This is the same family as
`.scratch/r2-findings/issues/01-locked-section-test-failed-once-on-linux.md`.

## Comments
- 2026-12-06, Stage 8 close: did not fail in the close's full host run (3156 passed; the one
  failure was the locked-section check, `.scratch/r2-findings/issues/01`). Still open.
- 2026-12-14: CI run 49260094050 failed it on the Windows runner with a `PermissionError`
  (a different failure from the extra `os.replace` call above; unverified cause: Windows refusing to replace a file
  that another handle holds open). Still open.
- 2026-12-14, Stage 13 full host run (6101 passed): failed again with 4 `os.replace` calls
  instead of 3; passed three times alone right after. Still open.
