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

- 2026-12-05, Stage 7 close: failed once on the **Windows host** in the full host run
  (`python3 -m pytest -q -p no:cacheprovider`, 2912 passed, this one failed). A GUI-tier
  container was running at the same time, loading the CPU. The run kept only its last three
  lines, so the assertion text is lost again. Alone, right after, it passed (with the Stage 7
  checks, 50 passed). This is the first failure on Windows, so "never fails on the Windows host"
  above no longer holds. Load from a second process remains the common factor (unverified).
  Next time: keep the full output (`-rA`, no `tail`).
- 2026-12-06, Stage 8 close: failed again on the **Windows host** in the full host run (3156
  passed, this one failed), while a `docker_build.sh` and a mutmut container loaded the machine.
  This time the text was kept: `run 9: ["thread 1: TimeoutError('Could not acquire lock
  …\job_run_9\.workflow_manifest.lock within 10.0s; a lock left by a crashed holder clears after
  30.0s')"]`. So it is lock starvation under load, as suspected, not a Revision assertion (no Q2
  defect seen). Alone right after, under the same mutmut load, the file passed 3 runs out of 3 (2 passed each, 91–96 s).
  Recommendation unchanged: make the waiters fair or give the test a longer lock timeout through
  `/amend-acceptance 6`.
- 2026-12-14: failed again on the Windows host, in a run of the ten amended stages' spec folders (2873 passed): `test_concurrent_writers_allocate_gapless_revisions_with_their_files`, thread 2 `TimeoutError` acquiring `.workflow_manifest.lock` within 10.0 s. Passed when re-run alone (2 of 2). Unrelated to fix-v3-harness, which did not touch the file.
- 2026-12-22, R9: failed once on the Windows host in a run of the state-manager unit suites with `tests/acceptance/6`, `characterization/6`, `acceptance/9` and `characterization/9` (522 passed), while R9's mutmut container loaded the machine; the assertion text was not kept (`tail`). Re-run alone 4 of 4 passed (71–126 s; the time grows with the load). R9's main reviewer also ran it 5 of 5 under the same load. The R9-19 change in that run (a manifest read inside `restore_revision`'s locked build) adds no lock.
- 2026-12-28, Stage 26 build: failed again on the Windows host in the full host run (9134 passed,
  this one failed, 32 min), right after a 32-minute `PLAYBOOK_RUN_ALL_SPECS=1` run of the same
  suite. The text was kept: `run 0: ["thread 3: TimeoutError('Could not acquire lock
  …\job_run_0\.workflow_manifest.lock within 10.0s; a lock left by a crashed holder clears after
  30.0s')"]` — the same lock starvation, this time in the **first** of the ten runs. Alone right
  after, the file passed 2 of 2 (78 s, 82 s). Stage 26 touches `nlp_orchestrator.py`,
  `services/llm_orchestrator/box_numbers.py` and a new config file only: nothing in the locking
  path. Sixth occurrence; the recommendation (fair waiters, or a longer lock timeout through
  `/amend-acceptance 6`) is unchanged and now overdue — it has cost a re-run at six closes.
