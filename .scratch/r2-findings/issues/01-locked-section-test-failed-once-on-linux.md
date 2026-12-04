# Stage 6's one-locked-section acceptance test failed once on Linux, and did not fail again

Status: open (needs a reproduction)
Found in: R2, 2026-12-04, while fixing R2-8 (one atomic writer, fsync before replace).
Severity: unknown. It may be a flaky test or a rare interleaving; no failure text was captured.

## Evidence
- `tests/acceptance/6/test_stage6_one_locked_section.py::test_concurrent_writers_allocate_gapless_revisions_with_their_files`
  failed once in `mcp-docking-base:r2`. It was a run of nine test files together, on the working
  tree with R2-1, R2-2, R2-8 and R2-13 applied. The run's output was cut to its last lines, so
  the assertion text is lost.
- The same file then passed:
  - 6 runs in isolation
  - 8 runs beside a second container loading the CPU
  - 3 more runs of the same nine-file command, with full output saved
- Before R2's fixes it passed in R2's mechanical run on Linux (187/187). On the Windows host it
  has never failed.
- The test runs four threads × 25 operations, 10 times, with every `os.replace` delayed 0–2 ms.
  A worker that cannot take `FileLock` within its 10 s `timeout` fails the run. R2-8 added an
  `fsync` to every write inside the locked section, which lengthens it, so lock starvation under
  load is the leading suspect (unverified).

## Recommendation
Rerun the test in a loop on Linux with `-rA` and full output kept, until it fails or 50 runs
pass. If it fails on a lock `TimeoutError`, make the waiters fair or raise the test's lock
timeout through the design (`/amend-acceptance 6` if the spec changes). If it fails on an
assertion about Revisions, treat it as a Q2 defect.

## Comments
