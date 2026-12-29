# Development log (unplanned fixes)

Fixes made outside a planned stage, newest first. Each entry comes from /log-fix; fixes
between stages are opened by the owner with /approve-fix and accepted with /accept-stage.

<!--
### YYYY-MM-DD — fix-<slug>: <title>
- Status: AWAITING ACCEPTANCE / Accepted YYYY-MM-DD
- Trigger: <what was observed, where, how>
- Root cause and fix: <cause; the fix; why this fix>
- Files: <paths>
- Regression test: <test name, or why none is possible>
- Verified by: <command and result>
- Commits: <short SHAs>
-->

### 2026-12-29 — fix-ci-ratchet-noqa: `count` reports every counter `check` compares
- Status: Accepted 2026-12-29
- Trigger: the push that accepted batch 26 27 28 turned the `ci` workflow's `ratchet` job red (run 52480382941): `noqa grew from 216 to 221`, naming `tests/acceptance/27/stage27_support.py` (BLE001), both stage-28 acceptance files that import `stage28_support` (E402) and two further E402 imports in `tools/redocking_run.py`. Reproduced on the host with `python3 tools/ratchet.py check --base stage-26-start` (exit 1, `noqa: 219 -> 221`).
- Root cause and fix: `check` compares thirteen suppression kinds; `cmd_count` printed two of them by design ("the two numbers the baseline started with"), so `noqa` had no reading that needs no base ref, and a stage running the documented `count` could not see the counter CI enforces. `count` now prints every kind for the working tree, `ruff_baseline` and `importlinter_ignores` first and adjacent (Stage 25's EC3 reads them that way and allows new keys to follow). A new `suppressions_now()` mirrors `suppressions_at(ref)` over the working tree — `git grep` without a ref reads the tree, so an uncommitted `# noqa` counts — and the dead `COUNTS`/`_counts_at` pair went. The five suppressions themselves stay: `tools/redocking_run.py` is launched as `python -I …`, and `-I` implies `-E`, so `PYTHONPATH` is ignored and the cwd is off `sys.path` (`python3 -I -m tools.redocking_run` → `No module named 'tools'`); the `sys.path.insert` and the `E402` block it forces are the file's correct pattern, and three of the five are in frozen spec files.
- Files: `tools/ratchet.py`, `CLAUDE.md`; tests in `tests/test_ratchet.py`
- Regression test: `test_count_reports_every_kind_check_compares` and `test_count_sees_an_inline_suppression_of_the_working_tree` (both red before the fix); `test_count_prints_both` now reads the first two keys rather than the whole line.
- Verified by: the host tier at `ff53c47` → 9300 passed, 191 skipped, 267 deselected in 1437.00s, exit 0, no guard section; the frozen ratchet checks (`tests/acceptance/25/test_stage25_ratchet.py`, `tests/acceptance/1/test_stage1_ratchet_and_lint.py`, `tests/acceptance/20/test_stage20_source.py`) → 51 passed; `tools/ratchet.py check --base 3413af6` → exit 0, `noqa: 221 -> 221`; `count` on this repository → every counter, `noqa=221` among them; gitleaks over `3413af6..HEAD` → no leaks; `tools/ci_guard.py` → exit 0; `tools/check_contracts.py` → all valid; pre-commit (ruff, import-linter, mypy, gitleaks) → passed. No behaviour of the platform changed, so there is no real-data check: the tool is development tooling outside every image.
- Commits: `ff53c47`
- Resolves: the acceptance finding of batch 26 27 28 (`docs/stages/R14/stage.md`, "Acceptance findings (2026-12-29)")
- Left unfixed: the five suppressions the job named, as one Future Work row (the launcher's `E402` block is required by `python -I`; the three in frozen spec files would need `/amend-acceptance 27 28`); `.scratch/r13-findings/issues/06-the-ratchet-does-not-read-every-lint-configuration.md` stays open, untouched by this fix — `count` now reports every kind `check` knows, not every place a rule can be switched off.

### 2026-12-27 — fix-huge-number-bounds-check: a whole number with hundreds of digits is refused, not a crash
- Status: Accepted 2026-12-27
- Trigger: found in `fix-llm-number-as-text`: `load_bounds().issue("exhaustiveness", 10**400)` raises `OverflowError: int too large to convert to float`, and so does `WorkflowParser.validate_workflow` for an LLM reply that holds such a number.
- Root cause and fix: Python's `math.isfinite` and `float` raise for a whole number beyond a float's range (309 digits or more) instead of answering. The same check stood in four places: `DockingBounds.issue` (LLM replies, the CLI, the GUI form's Exhaustiveness field), `DockingBounds.clamp` (`ph`, `energy_range`; the docking runner), the Docking box rule (`center`, `box_size`) and the `applied` numbers a saved bundle records. All ask one `is_finite_number` (`common/utils.py`) now, and `clamp` compares before it converts. The messages name the bounds or say "a number is too large" without repeating the digits.
- Files: `common/utils.py`, `common/docking_bounds.py`, `common/docking_box.py`, `services/llm_orchestrator/interactive_session.py`; tests in `tests/test_docking_bounds.py`, `tests/test_docking_box.py`, `tests/test_llm_replies.py`, `tests/test_saved_bundle_applied.py`, `tests/test_ui_core_form.py`
- Regression test: `test_a_whole_number_too_large_for_a_float_is_refused_or_clamped_like_any_other`, `test_a_whole_number_too_large_for_a_float_is_refused_in_a_box`, `test_a_number_with_hundreds_of_digits_is_asked_for_again`, `test_a_whole_number_too_large_for_a_float_is_not_recorded`, `test_exhaustiveness_with_hundreds_of_digits_names_the_field_and_its_bounds` (21 cases, all red before). No existing test changed.
- Verified by: at `aa7cdb5`, the host suite on Windows, in five parts → 9017 passed, 184 skipped, 263 deselected; on Linux (the command in `docs/DOCKER_DEPLOYMENT.md`, in two parts) → 9064 passed, 137 skipped, 263 deselected; the real dock in `mcp-ligand-preparer-test:s25` → 2 passed; the GUI chat and setup tests in `mcp-docking-ui-test:s25` → 70 passed; gitleaks over `stage-fix-llm-number-as-text-done..HEAD` → no leaks; ratchet `noqa` 216 → 216; contracts valid.
- Commits: `aa7cdb5`
- Resolves: `.scratch/r13-findings/issues/10-a-huge-whole-number-crashes-the-bounds-check.md`
- Left unfixed: none.

### 2026-12-27 — fix-llm-number-as-text: a number the LLM writes as text is taken as that number
- Status: Accepted 2026-12-27
- Trigger: review R13, finding R13-8: when the LLM's reply gives `"exhaustiveness": "16"` or `"ph": "6.5"`, the platform answers "exhaustiveness must be a number between 1 and 64" and asks for a value the user already gave.
- Root cause and fix: the reply readers accept a number written as text and return it as text, while `DockingBounds.issue` takes numbers only. `read_text_numbers` (`common/docking_bounds.py`) turns the text of a bounded Parameter (`ph`, `exhaustiveness`, `population`, `num_modes`, `energy_range`) into its number. `WorkflowParser.validate_workflow` calls it, which covers requests, answers and the GUI chat, and so does `read_change`, whose result the CLI saves without `WorkflowParser`. Text with no finite value ("nan", "1e999") stays text and is still asked for. A first version (`eaf6a83`) converted inside the readers; Stage 12's frozen check A4 requires them to return `"7"` as given, so the conversion moved (`92672c6`) and the check is unchanged.
- Files: `common/docking_bounds.py`, `services/llm_orchestrator/workflow_parser.py`, `services/llm_orchestrator/workflow_llm_parser.py`, `tests/test_docking_bounds.py`, `tests/test_llm_replies.py`, `docs/DOCKER_DEPLOYMENT.md`
- Regression test: in `tests/test_llm_replies.py`, `test_a_request_and_an_answer_take_a_bounded_number_written_as_text_as_that_number` and `test_a_session_change_takes_a_bounded_number_written_as_text_as_that_number`; in `tests/test_docking_bounds.py`, `test_a_bounded_number_written_as_text_is_read_as_that_number` (all red before). No existing test's expectation changed.
- Verified by: at `92672c6`, the host suite on Windows, in five parts → 8996 passed, 184 skipped, 263 deselected; on Linux (`python:3.12`, hashed locks, a user who is not root) → 9043 passed, 137 skipped, 263 deselected (at `69c80bf`); the GUI chat and setup tests in `mcp-docking-ui-test:s25` → 70 passed; gitleaks over `stage-fix-ci-after-r13-done..HEAD` → no leaks; ratchet `noqa` 216 → 216; contracts valid. A first Linux run failed two installer tests: the command in `docs/DOCKER_DEPLOYMENT.md` left out the `umask 022` that CI's runner has, and now sets it.
- Commits: `eaf6a83`, `92672c6`
- Resolves: R13-8; `.scratch/r13-findings/issues/03-a-number-the-llm-gives-as-text-is-refused-as-not-a-number.md`
- Left unfixed: a JSON whole number of 309 digits or more makes `DockingBounds.issue` raise `OverflowError` instead of refusing it; it was there before this fix (`.scratch/r13-findings/issues/10-a-huge-whole-number-crashes-the-bounds-check.md`, low).

### 2026-12-27 — fix-ci-after-r13: the host tier and the real dock pass on Linux again
- Status: Accepted 2026-12-27
- Trigger: CI run 52082990683 (push of the batch 23 24 25 with R13, `8c1c1f5`) failed in two jobs of `Tests`. `test (ubuntu-latest)`: three EC5 checks of `tests/acceptance/19/test_stage19_installer.py` (`0o40755`) and both rows of Stage 23's A13 (`Permission denied: '/app'`). `real-docking`: both algorithms (`BoxMissesReceptorError`).
- Root cause and fix: test support, no product code. (1) `World.make_temp_dir` made its folder with a plain `mkdir`, while the real host uses `mkdtemp`; it now asks for 0700. (2) The orchestrator takes its working folder as the workspace and maps paths under it to `/app`; A13's other process starts in the test's temp folder, so its fake Tool services wrote to `/app` (on Windows: `C:\app\out`, unnoticed). `harness.orchestrator` now names the repository as the workspace, wherever the process starts. (3) `tests/test_real_docking.py` docked in a 20 Å box at the centre of a four-atom protein whose atoms all lie outside it, which Stage 24's box check rightly refuses; the box is 40 Å.
- Files: `tests/installer_fakes.py`, `tests/harness/__init__.py`, `tests/test_real_docking.py`, `tests/test_installer_fakes.py`, `tests/test_harness_orchestrator.py`, `CLAUDE.md`, `docs/DOCKER_DEPLOYMENT.md`
- Regression test: `test_a_job_keeps_its_paths_when_the_process_starts_in_the_tests_folder` (red before on Windows and Linux) and `test_a_temp_folder_is_fresh_and_private_like_the_real_hosts` (POSIX only; red before). The real dock is its own check.
- Verified by: at `9ed8a03`, the host suite on Linux (`python:3.12`, hashed locks, a user who is not root) → 9025 passed, 137 skipped, exit 0; on Windows, in three parts → 8977 passed, 184 skipped and **1 failed**, the known flaky check below, which passes when its file is run again; `C:\app` is not recreated; real dock in `mcp-ligand-preparer-test:s25` → 2 passed; gitleaks over `stage-R13-done..HEAD` → no leaks; ratchet `noqa` 216 → 216.
- Commits: `9ed8a03`
- Resolves: the acceptance finding on R13's push; `.scratch/r13-findings/issues/09-ci-red-on-linux-after-the-batch.md`
- Left unfixed: `tests/acceptance/6/test_stage6_atomic_write.py::test_the_temp_file_is_unique_per_call_and_beside_the_target` counts a retried replace as a fourth write, so it fails now and then on Windows (`.scratch/r11-findings/issues/09-the-atomic-write-uniqueness-spec-test-counts-retries.md`; frozen, needs `/amend-acceptance 6`).

### 2026-12-23 — fix-atomic-write-retry-budget: a busy target gets a retry window that outlasts it
- Status: Accepted 2026-12-23
- Trigger: CI run 51324889650 (push of `fix-docker-stub-append-race`, `faf9e48`) failed in the `test (windows-latest)` job only: `tests/acceptance/6/test_stage6_atomic_write.py::test_eight_threads_writing_one_path_leave_one_whole_payload` → 4 of 400 writes raised `PermissionError(13, 'Access is denied')`. The same family as `.scratch/stage9-findings/issues/01`, closed with "reopen if it recurs", at a different call site.
- Root cause and fix: `atomic_write_bytes` retries a replace Windows refuses while the target is busy, but the window was `_WINDOWS_RETRY_SECONDS = 0.2` and every wait was a flat 10 ms, so eight writers on one path retried in lockstep and kept refusing each other. Instrumenting the retry loop inside the real test on this host showed 22% of calls contended, waits reaching 0.156 s and up to 9 attempts — just under the window, which is why it failed intermittently rather than always, and why a loaded runner crosses it. The window is now 2.0 s, the value `services/moldina_runner` had already chosen for the same reason, and each wait is half again as long as the one before up to a 40 ms cap, jittered by ±50%, so colliding writers spread out instead of retrying together.
- Files: `common/file_io.py`, `tests/test_common_file_and_path_utils.py`
- Regression test: `test_the_default_retry_window_outlasts_a_target_held_for_a_while` — a replace refused 25 times in a row must still land when the caller names no window (red before: the old window gave out after about 20). With it, `test_each_retry_waits_longer_than_the_last_up_to_a_cap` holds the growing, jittered wait.
- Verified by: both tests red before the fix and green after; `python3 -m pytest tests/test_common_file_and_path_utils.py tests/acceptance/6 tests/test_save_bundle.py` → 260 passed, 5 skipped; full host suite `python3 -m pytest -q -p no:cacheprovider` → 8264 passed, 172 skipped, 244 deselected, exit 0; ruff and mypy on both files → Passed; gitleaks over `stage-fix-docker-stub-append-race-done..HEAD` → 2 commits, no leaks. The slowest stage-6 test was timed against the previous loop as well (68 s before, 73 s after — the same within noise), so the longer window does not drag the suite.
- Commits: `bba1abc`
- Resolves: the acceptance finding on the push of `fix-docker-stub-append-race`; reopens nothing — `.scratch/stage9-findings/issues/01` stays closed, with this fix noted as the same family
- Left unfixed: `services/moldina_runner`'s own `_PROGRESS_REPLACE_RETRY_SECONDS = 2.0` now duplicates the default (Future Work row). The flake itself could not be forced again on an idle host: 25 runs of the file and 4,800-call contention probes at 24 threads all passed on both the old and the new loop, so the fix rests on the instrumented measurements and the deterministic regression test, and the Windows runner staying green across pushes is its field proof.

### 2026-12-23 — fix-docker-stub-append-race: the docker stub's log keeps every concurrent call
- Status: Accepted 2026-12-23
- Trigger: CI run 51311448691 (push of `fix-results-view-nofollow`, `c347bb0`) failed in the `test (windows-latest)` job only: `tests/acceptance/19/test_stage19_build_scripts.py::test_parallel_jobs_build_from_the_scripts_folder` → `assert 5 == 6`. The stub's log held five of the six service builds, `ui` missing, while `docker_build.ps1 -Parallel` printed `Successfully built ui`, `Successful: 6` and exited 0. The same test passed on the same runner in the run before it.
- Root cause and fix: the harness, not the build script. `tests/docker_stub.py` appends each invocation's line with one `os.write` to a descriptor opened `O_WRONLY | O_APPEND`, which its docstring took to keep concurrent invocations from interleaving. That holds on POSIX, where the append is atomic, and not on Windows, whose C runtime seeks to the end and then writes: two processes can take the same offset and one line overwrites the other, losing a whole line rather than corrupting it. Driving the stub's logger from twelve processes with their writes aligned on a start time lost 126 of 180 lines on this Windows host and none in `python:3.12-slim`; six unaligned writers lost one line in ninety rounds, the order of a failure that appears on one push and not the next. The append now runs behind an `O_CREAT | O_EXCL` lock file (retry on any `OSError`, since Windows reports a delete-pending lock as `PermissionError`, not `FileExistsError`); after a 60-second deadline the line is written anyway, so a stale lock cannot fail the script under test. `docker_build.ps1 -Parallel` is cleared: a job counts as successful only when its last emitted value is `0`, which only the stub emits, so the `ui` build did run.
- Files: `tests/docker_stub.py`, `tests/test_docker_stub.py`
- Regression test: `test_every_call_of_concurrent_writers_reaches_the_log` — twelve processes call the stub twenty-five times each and every one of the 300 calls must be in the log. It went red at 297 of 300 before the fix. On POSIX it passes either way, which the test says.
- Verified by: the regression test red before the fix (297 of 300) and green after, five runs in a row; `python3 -m pytest tests/acceptance/19 tests/test_docker_build_sh_args.py tests/test_docker_stub.py` → 65 passed, 3 deselected, three runs in a row, the formerly flaky stage-19 test among them; full host suite `python3 -m pytest -q -p no:cacheprovider` → 8262 passed, 172 skipped, 244 deselected, exit 0; `pre-commit run ruff-check` on both files → Passed; gitleaks over `stage-fix-results-view-nofollow-done..HEAD` → 2 commits, no leaks.
- Commits: `cf310c6`
- Resolves: the acceptance finding on the push of `fix-results-view-nofollow`; `.scratch/ci-hygiene/issues/02-windows-parallel-build-test-misses-one-service-build.md`
- Left unfixed: none. The Windows half is only proven on the runner, where the test is cheap to repeat; the fix's own effect on the flake can only be shown by the job staying green over several pushes.

### 2026-12-23 — fix-results-view-nofollow: a download is refused when the path is not the file that was opened
- Status: Accepted 2026-12-23
- Trigger: CI run 51290487194 (push of R10's acceptance, `7977672`) failed in the `test (windows-latest)` job only: `tests/test_ui_core_results_view.py::test_open_job_file_refuses_a_file_swapped_for_a_symlink_after_the_check` → `assert 11 is None`. The test skips where symlinks cannot be created, which is this Windows host, and passes on Linux, so only the Windows runner ran it to its end.
- Root cause and fix: `open_job_file` rested its refusal on `O_NOFOLLOW`, read as `getattr(os, "O_NOFOLLOW", 0)`. Windows has no such flag, so the term was `0` and the open followed a link swapped in between the confinement check and the open, returning a descriptor for a file outside the job folder. The open now also compares the descriptor with the path it came from: a link (`S_ISLNK` on the `lstat`) or any other file (a different device and inode than the `fstat`) is refused. Checking the descriptor rather than adding a second `islink` test before the open is what closes the race itself: the comparison happens after the file is already open, so nothing can change underneath it.
- Files: `ui/core/results_view.py`, `tests/test_ui_core_results_view.py`
- Regression test: `test_open_job_file_refuses_the_swap_where_o_nofollow_is_missing` — it deletes `os.O_NOFOLLOW`, which is the Windows condition, so the same path can be run and watched on Linux
- Verified by: the new test reproduced the CI failure before the fix in `mcp-docking-ui-test:r10` (`assert 11 is None`, the assertion CI reported) and passes after it; `tests/test_ui_core_results_view.py` in that image: 51 passed, no skips; host tier `tests/test_ui_core_results_view.py tests/test_ui_results_rendering.py tests/acceptance/16 tests/acceptance/12b`: 421 passed, 8 skipped; full host suite `python3 -m pytest -q -p no:cacheprovider`: 8261 passed, 172 skipped, 244 deselected, exit 0; `gitleaks detect --log-opts="stage-R10-done..HEAD"`: 3 commits, no leaks. The three symlink tests still skip on this Windows host, which cannot create symlinks; the Windows runner is where that half is proven, so CI on this fix is its check.
- Commits: `f3615a5`
- Resolves: R10's acceptance finding (the red `test (windows-latest)` job named in the plan's Next step)
- Left unfixed: none from this fix. R10-45 (the box picker reads the prepared receptor by path, following symlinks) is the same threat on the picker's read path and stays deferred in `.scratch/r6-findings/issues/05`, with its trigger comment on `_read_text` in `ui_nice/box_picker_panel.py`.
- CI after the acceptance push (`c347bb0`, run 51311448691): the `test (windows-latest)` run of `tests/test_ui_core_results_view.py` passed, so the fix is proven on Windows. The same job failed on an unrelated test, `tests/acceptance/19/test_stage19_build_scripts.py::test_parallel_jobs_build_from_the_scripts_folder` (`assert 5 == 6`): `.scratch/ci-hygiene/issues/02-windows-parallel-build-test-misses-one-service-build.md`.

### 2026-12-22 — fix-r9-chemistry-local-protein: the contract test's local protein sits under the output base
- Status: Accepted 2026-12-22
- Trigger: CI run 51143897579 (push of R9's acceptance, `0f844f5`) failed in the `chemistry` job only: `tests/test_mcp_contract.py::test_a_local_protein_sends_no_protein_id_to_the_downloader` got `Local input file …/local.pdb is outside the allowed roots` instead of no errors. Reproduced in `mcp-ligand-preparer-test:r9` (1 failed, 29 passed).
- Root cause and fix: R9-1 (`f31799a`) confines local `protein_file`/`ligand_files` to the allowed roots (the output base by default). The test wrote its protein to `tmp_path/local.pdb`, beside the orchestrator's output base `tmp_path/output`. It runs only in the chemistry image, so the host suite after R9-1 skipped it and the fix pass missed it. The test now writes the file to `tmp_path/output/uploads/`, where uploads land; its assertions are unchanged. Fixing the test, not the code: the refusal is the intended R9-1 behaviour.
- Files: `tests/test_mcp_contract.py`
- Regression test: the failing test itself, now green in the chemistry image
- Verified by: the CI `chemistry` file list in `mcp-ligand-preparer-test:r9` (`--fail-on-skip`): 240 passed; full host suite `python3 -m pytest -q -p no:cacheprovider`: 8234 passed, 170 skipped, exit 0; gitleaks over `3642ceb..HEAD`: no leaks
- Commits: `d9559b2`
- Resolves: the red `chemistry` job named in the plan's Next step
- Left unfixed: none

### 2026-12-14 — fix-v3-harness: done stages' spec tests build through tests/harness/
- Status: Accepted 2026-12-14
- Trigger: Stage 13's design (batch 13 14) changes the orchestrator, GUI bridge and server constructors and removes `call_mcp_tool`; the spec tests of done stages 4, 6, 6b, 7, 8, 9, 10, 11, 12 and 12b built or patched exactly those, so Stage 13 would break them (list in `docs/stages/13/stage.md`).
- Root cause and fix: the spec tests constructed the system themselves. Moving that into the harness rewrote frozen test lines, which is not a rewire (P-1.10), so the owner amended each stage (`/amend-acceptance`, acceptance-author; A10 of Stage 12 dropped its JSON-RPC envelope assertions by owner decision) and this fix built the harness the amended tests name: port-shaped Tool fake and HTTP adapter, the orchestrator, the CLI's tool services, the GUI bridge, tool and probe servers, auth headers, the service environment and throwaway-stack calls, written against today's code. Eight code lines are marked `# harness-ok:`: seven `until Stage 13` (the orchestrator's tool-call and health wiring and its dispatch, the CLI's two class-level patches, the two server-settings lines), which Stage 13 removes when it injects the port and passes `ServerSettings` in, and `cli_tools`' `monkeypatch` parameter, which stays (after Stage 13 it patches the composition root's adapter construction). Why: Stage 13 then changes only the harness, not ten stages' frozen tests.
- Files: `tests/harness/__init__.py`; amended spec files under `tests/acceptance/{4,6,6b,7,8,9,11,12,12b}/`, `tests/characterization/{6b,8,9,11}/` and each stage's `acceptance.md` and `stage.md`; constraints for Stage 13 in `docs/stages/13/stage.md` ("Harness for the migration").
- Regression test: the amended spec tests themselves (they failed with `AttributeError` on the empty harness and pass with it).
- Verified by: the ten stages' host spec folders, `python3 -m pytest tests/acceptance/{4,6,6b,7,8,9,10,11,12,12b} tests/characterization/{4,6,6b,7,8,9,10,11,12,12b}` (existing folders): 2873 passed, 8 skipped, 1 failed (`test_stage6_one_locked_section`, the known lock-timeout flake, `.scratch/r2-findings/issues/01`; passed 2/2 re-run alone); GUI tier in `mcp-docking-ui:latest`: 246 passed; chemistry tier: 231 passed; receptor tier: 108 passed; full host suite: 5867 passed, 518 skipped, 1 failed (`test_no_test_in_the_suite_is_assertion_free` on Stage 13's unapproved spec test, pre-existing since `c1ed938`, `.scratch/stage13-findings/issues/01`). Docker-tier checks (`test_stage12b_docker`) compile but were not run (they need a throwaway stack). No behaviour changed, so no real-data check. Secrets: gitleaks over `ef89a95..HEAD`, no leaks.
- Commits: 7dbbd29, 6dd04ee, 0213310, 01dfcf6, e18d1d7, eff72c3, d5afb9b, c27b3e7, 325fdf8, 4e3b05e, 154a07c, 3007e06, de8395d, f5cd762, d9bcb22, cff5acb, 09978fa, 49a7b3c, 9e9d722, b286af1, c2ca6ca, b427533, aaa5336

### 2026-12-07 — fix-llm-error-detail: the chat shows why the LLM provider refused a request
- Status: Accepted 2026-12-07
- Trigger: the owner's chat answered only "Failed to generate response: 400 Client Error: Bad Request
  for url: https://api.openai.com/v1/chat/completions". The GUI settings held a display name
  ("GPT-6 Luna") as the model; nothing on screen said so.
- Root cause and fix: `requests`' `HTTPError` text holds only the status and URL, and every adapter's
  `generate` raised that without reading the response body. `_failure_text` now adds the provider's
  own message, on one line of at most 300 characters, with the API key blanked out if it is quoted.
  Kept as the same `RuntimeError`, because typed LLM errors are Stage 11's.
- Files: `services/llm_orchestrator/llm_adapters.py`, `tests/test_llm_adapters.py`, `docs/GUI_GUIDE.md`
- Regression test: `tests/test_llm_adapters.py::TestRefusedRequest` (five adapters; 35 of its cases
  failed before the fix)
- Verified by: full host tier `3544 passed, 126 skipped, 103 deselected in 666.85s (0:11:06)`; `ui.core.chat.parse_message` in the UI image
  against a local stub that refuses like OpenAI → "… 400 Client Error: Bad Request for url: … — invalid
  model ID"; gitleaks over the fix commit: no leaks. Live, at the owner's request:
  the GUI chat with the wrong model ended in "— invalid model ID", and one paid `gpt-4o-mini` call parsed
  "dock ATP into 6lu7".
- Commits: 5e93203

### 2026-12-06 — fix-harness-llm-override: no throwaway service takes an LLM provider or key from `.env`
- Status: Accepted 2026-12-06
- Trigger: at the Stage 6b close (2026-12-05), CLI runs in a throwaway stack's `script-runner`
  parsed their requests through the paid OpenAI provider named in the repository's `.env`,
  unapproved, and the key was printed into the session. Issue:
  `.scratch/stage6b-findings/issues/01-harness-script-runner-uses-the-paid-llm.md`.
- Root cause and fix: `docker/compose.harness.yml` reset `LLM_PROVIDER` and `LLM_API_KEY` for `ui`
  only; `docker-compose.yml` gives `script-runner` `${LLM_PROVIDER:-none}` and `${LLM_API_KEY:-}`,
  which Compose fills from `.env`. `script-runner` and `chem-runner` now get the same reset as `ui`
  (`LLM_PROVIDER: none`, empty key). A literal override in the harness file rather than a change
  to `docker-compose.yml`, because the owner's stack must keep reading `.env`; a run that needs an
  LLM passes the local Ollama with `-e`, which still wins over the override.
- Files: `docker/compose.harness.yml`, `tests/test_stack_harness.py`, `docs/architecture.md`
- Regression test: `tests/test_stack_harness.py::test_no_throwaway_service_inherits_an_llm_provider_or_key_from_the_env_file`
  (`docker` tier): `docker compose config` with an env file naming `openai` and a dummy key gives
  no service a key or a provider other than `none`. Failed on `script-runner` before the fix.
- Verified by: `python3 -m pytest -q -p no:cacheprovider -m docker tests/test_stack_harness.py -k inherits`
  → 1 passed (failed before the fix); with the real `.env`, a one-off `script-runner` in a
  throwaway project printed `default: provider=none key_set=no` and, with
  `-e LLM_PROVIDER=ollama -e LLM_ENDPOINT=… -e LLM_MODEL=gemma3:4b`,
  `with -e: provider=ollama model=gemma3:4b key_set=no`; full host tier `3165 passed, 126 skipped`;
  gitleaks over the fix commit: no leaks.
- Commits: b40598a

### 2026-12-04 — fix-run-docking-tuples: `run_docking` hands the runner tuples again
- Status: Accepted 2026-12-04
- Trigger: the CI `chemistry` job after the Stage 6 push (`Tests` run 47346745343).
  `tests/test_mcp_contract.py::test_full_workflow_reaches_every_service_method_with_the_workflow_parameters`
  failed with `assert [10.0, 20.0, 30.0] == (10.0, 20.0, 30.0)`, reproduced locally in the
  ligand-preparer image. Issue: `.scratch/stage6-findings/issues/02-run-docking-handler-passes-lists.md`.
- Root cause and fix: Stage 6 (`2e94b26`) dropped the MCP handler's `tuple(center)` /
  `tuple(box_size)`. The aim was for a non-list value to reach `require_docking_box` and be
  refused naming the field, rather than `tuple()` raising `TypeError`. That also changed what
  `run_moldina_docking` receives, and its signature and the contract test say tuples. The
  handler now converts a list to a tuple and passes any other value through unchanged, which
  keeps both properties. The test was right, so the code changed, not the test (G2). The Stage 6
  close missed it because it did not run the chemistry tier.
- Files: `services/moldina_runner/server.py`, `tests/test_docking_box.py`
- Regression test: `tests/test_docking_box.py::test_the_run_docking_tool_hands_the_runner_tuples`
  (host tier, so the default run catches this from now on) and
  `::test_the_run_docking_tool_lets_the_runner_name_a_non_list_box`.
- Verified by: the chemistry tier command from `CLAUDE.md` in `mcp-ligand-preparer:stage5` →
  `225 passed` (`mcp-ligand-preparer:latest` on this host dates from 2026-11-02 and predates the
  chemistry stages, so it fails 61 unrelated tests); `python3 -m pytest -q -p no:cacheprovider` →
  `2415 passed, 122 skipped, 100 deselected`; `tests/acceptance/6/test_stage6_docking_box.py` green.
- Commits: `ff85e74`

### 2026-12-03 — fix-status-page: commit the status-page builder and ignore its output
- Status: Accepted 2026-12-03
- Trigger: `/plan-stage 4` stopped on a dirty working tree: the owner's uncommitted status-page work (`tools/build_status_page.py`, a `.gitignore` line for the built `status.html`). The docs part went in as `079e80c`; the playbook hook counts the script and `.gitignore` as code, so they needed this fix.
- Root cause and fix: the status-page builder and its ignore rule were never committed, and nothing said to commit status updates. Committed both with tests; `CLAUDE.md` and `docs/status/README.md` (in `079e80c`) now say to commit every status update straight away.
- Files: `tools/build_status_page.py`, `.gitignore`, `tests/test_build_status_page.py`
- Regression test: `tests/test_build_status_page.py::test_the_built_page_is_ignored_by_git` (fails without the `.gitignore` line); the other five pin the builder's behaviour (inlining, `</script>` escape, malformed data, missing anchor, the checked-in page and data).
- Verified by: `python3 -m pytest -q -p no:cacheprovider` → 1853 passed, 116 skipped; `pre-commit run` on the files → passed; `python3 tools/build_status_page.py` → wrote `docs/status/status.html` (39 stages), and `git status` stays clean.
- Commits: 9ccfd50

### 2026-12-03 — fix-ci-tag-trigger: the test and check workflows run on branch pushes only
- Status: Accepted 2026-12-03
- Trigger: the `/accept-stage 3` CI check. `git push --follow-tags` produced six runs, not two,
  and one was red: `Tests` 47081640046 on `stage-3-start`, failing `test (ubuntu-latest)` and
  `test (windows-latest)`. `main` and `stage-3-done` were green on both workflows.
- Root cause and fix: `tests.yml` and `ci.yml` triggered on an unfiltered `on: push:`, which
  includes tag pushes, so each of the three refs a `--follow-tags` push sends started a run of
  each workflow. The run for `stage-<id>-start` is red by design: that tag points at the commit
  where the frozen acceptance checks are committed and none of the stage's code is built, and the
  host tier auto-collects `tests/acceptance/<id>/`. Every accepted stage therefore left a
  permanently failing entry in the Actions list, at a commit nobody will ever fix. The fix
  restricts both workflows to `branches: ['**']`. Nothing is lost: the commit a stage tag points
  at is always also on the branch, where both workflows have already run it. The alternative,
  documenting the noise, was rejected because the one thing CI must do is answer "is this green?"
  unambiguously. `build-installer.yml` keeps its `v*` tag trigger, which releases the installer
  executables, and ci.yml's accepted-push backstop was already gated to the default branch's ref,
  so neither changes.
- Files: `.github/workflows/tests.yml`, `.github/workflows/ci.yml`,
  `tests/test_workflow_triggers.py`,
  `.scratch/ci-hygiene/issues/01-stage-start-tag-push-is-always-red.md`
- Regression test: `tests/test_workflow_triggers.py`. Before the change it failed on exactly the
  two unfiltered triggers (`test_the_push_trigger_names_branches[tests.yml]` and `[ci.yml]`) while
  its pull-request and installer-tag checks already passed; all 7 pass after it.
- Verified by: `python3 -m pytest -q -p no:cacheprovider` — 1809 passed, 111 skipped, 52
  deselected. `python3 tools/ci_guard.py` — clean. pre-commit's gitleaks, ruff and import-linter
  passed on the commit. No behaviour of the platform changed, so there is no real-data check; the
  trigger change itself is observable at the next `/accept-stage`, which should produce two runs
  rather than six.
- Commits: 838082a (fix and regression test), 9396180 (devlog, issue file), e1655ba (the trigger
  description in `docs/DOCKER_DEPLOYMENT.md`)

### 2026-12-02 — fix-moldina-exec-bit: the Moldina binary runs from a checkout
- Status: Accepted 2026-12-02
- Trigger: CI `Tests` run 46837939886 on `82f1599`, the push of fix-ci-after-stage1. Only the
  real-docking job failed: both cases raised `PermissionError: [Errno 13] Permission denied:
  '/workspace/Moldina/moldina'`.
- Root cause and fix: `Moldina/moldina` was committed as 100644 from Windows. The live stack
  never hit this, because the moldina image installs its own copy of the binary. The real-docking
  job, though, runs the binary from the checked-out repo. The fix commits it as 100755.
  fix-ci-after-stage1's mode test covered only `*.sh`, so a new test checks every committed ELF
  binary. Two other files have a shebang but stay 100644, because nothing executes them in place:
  `.playbook/pre-push` is a template the playbook copies into `.git/hooks/`, and
  `docker_build.ps1` runs through PowerShell.
- Files: `Moldina/moldina` (mode only), `tests/test_repo_layout.py`
- Regression test: `tests/test_repo_layout.py::test_committed_binaries_are_executable`. It failed
  before the fix with `{'Moldina/moldina': '100644'}`.
- Verified by:
  - The CI scenario run locally: `git archive <ref>` extracted in `mcp-ligand-preparer:stage1`,
    then `pytest tests/test_real_docking.py -m image`. Before the fix: `-rw-r--r--`, 2 failed.
    After it: `-rwxr-xr-x`, 2 passed.
  - A fresh clone: `python3 -m pytest -q` gave `1594 passed, 95 skipped, 37 deselected`.
  - `pre-commit run --all-files`: every hook passed. gitleaks over the fix's commits: no leaks.
- Commits: `82bebdd`

### 2026-12-02 — fix-ci-after-stage1: CI green on the first push of Stage 1
- Status: Accepted 2026-12-02
- Trigger: `/accept-stage 1` pushed `993e97c`. In `ci` run 46827343168 the ratchet failed
  (`ruff_baseline grew from 0 to 106`). In `Tests` run 46827343075 the host tier failed on
  ubuntu and windows (`new file left in the repo: orchestrator_output`), and gui-tier,
  chemistry and real-docking failed on `./docker_build.sh: Permission denied` (exit 126).
- Root cause and fix: Stage 1 changed the workflows and the guards, but the push waited for
  acceptance, so CI had never run them.
  - (1) The ratchet compared against `98cdbb0`, which has no `ruff.toml`. A missing file counted
    as 0. Now a count whose file is absent at the base is reported and not compared, because
    there is no baseline there to grow.
  - (2) A frozen acceptance test writes a probe job under `./orchestrator_output` and cleans up
    to that folder, assuming it exists. Locally it did; on a fresh checkout it did not. Both
    compose bind-mount folders are now tracked with a `.gitkeep`. That also stops Docker creating
    them root-owned. The frozen test is unchanged.
  - (3) The `.sh` scripts were committed 100644 from Windows. They are now 100755.
- Files: `tools/ratchet.py`, `tests/test_ratchet.py`, `.gitignore`, `orchestrator_output/.gitkeep`,
  `demo_output/.gitkeep`, `tests/test_repo_layout.py`, `docker_build.sh`, `installer/build.sh`,
  `tools/lock_requirements.sh`, `tools/mutate.sh` (mode only)
- Regression test: `tests/test_ratchet.py::TestCheck::test_a_base_without_the_file_has_no_baseline_to_grow`,
  `tests/test_repo_layout.py::test_compose_output_folders_exist_in_a_fresh_checkout`,
  `tests/test_repo_layout.py::test_shell_scripts_are_committed_executable`. Each was red before
  its fix.
- Verified by:
  - A fresh clone of the fix's HEAD with a probe plugin. Before the fix, the folder appeared after
    the `new-job-folder-in-orchestrator_output` acceptance case. After it, `python3 -m pytest -q`
    gave `1593 passed, 95 skipped, 37 deselected` and no guard report.
  - `python3 tools/ratchet.py check --base 98cdbb0` exits 0
    (`ruff_baseline: no ruff.toml at the base -> 106`).
  - `pre-commit run --all-files`: every hook passed. gitleaks over the fix's commits: no leaks.
  - The image jobs (gui-tier, chemistry, real-docking) can only be shown green by CI after the push.
- Commits: `8f5c27b`, `92f186b`, `fbccd4c`
