# Stage 6 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 6`.

Spec-test folders: `tests/acceptance/6/` (150 host checks and 1 GUI-tier check) and
`tests/characterization/6/` (37 checks over `common/file_io` and `workflow_state_manager`, which
pass on today's code). No port contract suite (no port is added or changed) and no eval set (no
prompt, ranking or agent behaviour changes).

Run them:

```sh
python3 -m pytest tests/acceptance/6 tests/characterization/6 -p no:cacheprovider     # host tier
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest -c ui_nice/pytest.ini \
  tests/acceptance/6/test_stage6_gui_load.py -p no:cacheprovider --fail-on-skip           # GUI tier
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  -e PYTHONPATH=/workspace mcp-docking-ui:<tag> python -m pytest \
  tests/acceptance/6 tests/characterization/6 -p no:cacheprovider                        # the same host set on Linux (POSIX mode bits)
```

The POSIX permission check (A22) skips on the Windows host, so close runs the host set once on
Linux too (the last command, or the CI host-tier job).

## What the checks assume about the interface

1. **Faults are injected at the standard library, not inside the code under test**: `open` is
   denied through both `builtins.open` and `io.open` (what `Path.open` calls); the temp file is
   observed at `os.replace`; lock removal is refused at `os.rename`/`os.replace`/`os.unlink`/
   `os.remove`; open attempts are counted at `os.open` (only calls on the lock path with
   `O_EXCL`); a waiter "observes" a stale lock when `os.stat`, `os.fstat` or `os.lstat` returns
   the stale lock's old mtime. An implementation that bypasses these (e.g. `ctypes`) would make
   the checks vacuous.
2. **"Names the manifest path"** is read as: the error's `.path` equals the manifest path and its
   message contains `workflow_manifest.json`; for the CLI line, the line contains
   `workflow_manifest.json` and the Job id.
3. **N in "exactly 1..N"** is the number of operations the four threads performed (100): every
   operation records exactly one Revision.
4. **"No open descriptor"** is checked by the temp file being gone (on Windows an open
   descriptor makes it undeletable) and, where `/proc/self/fd` exists, by the descriptor count.

## Checklist

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | Corrupt manifest — constructing on each of five corruptions raises `CorruptJsonError` naming the manifest path; nothing changes | `tests/acceptance/6/test_stage6_manifest_refusal.py::test_constructing_on_a_corrupt_manifest_raises_and_writes_nothing` (×5) | raises; Job-folder snapshot identical |
| A2 | Corrupt manifest — an instance built before: the three writers raise it too, with the same preservation | `…::test_an_instance_built_before_the_corruption_refuses_to_write` (5 corruptions × 3 writers) | raises; snapshot identical (manifest, `checkpoints/`, no new file, no `job.log` line) |
| A3 | Unreadable manifest — a directory at the manifest path | `…::test_constructing_on_a_directory_at_the_manifest_path_raises_unreadable`, `…::test_writers_refuse_on_a_directory_at_the_manifest_path` (×3) | `UnreadableJsonError` naming the manifest; snapshot identical |
| A4 | Unreadable manifest — a `PermissionError` injected on open | `…::test_constructing_with_a_permission_error_on_the_manifest_raises_unreadable`, `…::test_writers_refuse_with_a_permission_error_on_the_manifest` (×3) | `UnreadableJsonError`; snapshot identical |
| A5 | Missing manifest, no checkpoints → a fresh one (as today) | `…::test_a_missing_manifest_without_checkpoints_starts_a_fresh_one` | `{"current_revision": 0, "events": []}`; first save is Revision 1 |
| A6 | Missing manifest beside `checkpoints/rev_*` → `ManifestMissingError`, writes nothing | `…::test_a_missing_manifest_beside_checkpoints_raises_and_writes_nothing` (one state checkpoint; all) | raises a `ValueError` with `.job_dir`; no manifest created; snapshot identical |
| A7 | `load_json_dict` — missing → `None` | `tests/acceptance/6/test_stage6_load_json_dict.py::test_a_missing_file_returns_none` | `None` (also for a missing folder) |
| A8 | `load_json_dict` — corrupt (invalid JSON, non-UTF-8, non-object) → `CorruptJsonError` with `.path` and `__cause__` | `…::test_a_corrupt_file_raises_corrupt_json_error_with_path_and_cause` (×7) | raises; `.path` = file; `__cause__` is the `JSONDecodeError`/`UnicodeDecodeError` |
| A9 | `load_json_dict` — unreadable (directory, injected `PermissionError`) → `UnreadableJsonError` | `…::test_a_directory_raises_unreadable_json_error_with_path_and_cause`, `…::test_an_injected_permission_error_raises_unreadable_json_error` | raises; `__cause__` is the `OSError`/`PermissionError` |
| A10 | Both errors are `JsonFileError`s; `CorruptJsonError` is a `ValueError`, `UnreadableJsonError` an `OSError` | `…::test_the_error_types_form_the_promised_hierarchy` | subclass checks hold |
| A11 | `load_json_dict_or_none` (public interface) | `…::test_the_tolerant_variant_returns_none_and_warns_only_for_a_bad_file` | `None`; one warning naming the file for corrupt/unreadable, none for missing |
| A12 | Corrupt checkpoint — `load_checkpoint` and `restore_revision` raise `CorruptJsonError`; a refused restore writes nothing | `tests/acceptance/6/test_stage6_manifest_refusal.py::test_a_corrupt_checkpoint_is_refused_by_load_and_restore` (params and state × truncated and list) | raises naming the checkpoint; snapshot identical |
| A13 | FileLock — un-removable stale lock: `TimeoutError` within `timeout` + 0.5 s, at most `timeout / 0.05 + 5` open attempts | `tests/acceptance/6/test_stage6_file_lock.py::test_a_stale_lock_that_cannot_be_removed_times_out_without_a_busy_loop` | timeout 1.0 s: raises in ≤ 1.5 s with ≤ 25 attempts |
| A14 | FileLock — two waiters that both observe one stale lock are never inside together (×50) | `…::test_two_waiters_that_both_see_one_stale_lock_are_never_inside_together` | at most one holder in every attempt; no error; lock gone; both waiters observed it in ≥ 45 of 50 |
| A15 | FileLock — the lock file holds its holder's token | `…::test_the_lock_file_holds_its_holders_token` | 32 hex characters, new per acquisition |
| A16 | FileLock — `release()` leaves a lock file holding another token | `…::test_release_leaves_a_lock_file_that_holds_another_token` | file still there with the other token |
| A17 | FileLock — a crashed holder's lock is still broken and acquired | `…::test_a_crashed_holders_lock_is_still_broken_and_acquired` (token lock; empty lock left by the old version) | acquired in < 3 s; new token; no guard or stale file left |
| A18 | atomic_write_json — temp file unique per call, in the target's folder | `tests/acceptance/6/test_stage6_atomic_write.py::test_the_temp_file_is_unique_per_call_and_beside_the_target` | each of three writes publishes through one `*.tmp` file of its own beside the target, onto the target; the second write's first replace is refused once and retried with the same temp file; the target holds each payload in turn; no `*.tmp` left (amended 2026-12-27: `os.replace` sources are compared per write instead of counted, because Windows may refuse a replace and the write retries it) |
| A19 | atomic_write_json — failed dump: target identical, no `*.tmp`, no open descriptor | `…::test_a_failed_dump_leaves_the_target_and_no_temp_file` | `TypeError`; folder holds only the target |
| A20 | atomic_write_json — failed `os.replace`: same | `…::test_a_failed_replace_leaves_the_target_and_no_temp_file` | `OSError`; folder holds only the target |
| A21 | atomic_write_json — 8 threads × 50 writes to one path | `…::test_eight_threads_writing_one_path_leave_one_whole_payload` | no exception; a whole payload; no `*.tmp` (see Gaps) |
| A22 | atomic_write_json — `mode` behaviour unchanged | `…::test_mode_is_applied_and_the_default_follows_the_umask` (POSIX), `…::test_mode_is_accepted_and_the_content_is_written`; also `tests/characterization/6/test_file_io_unchanged.py::test_atomic_write_json_mode_and_umask` | 0o600 with `mode`; 0o644 under umask 022; 0o666 under umask 0 |
| A23 | One locked section — 4 threads × 25 ops × 10 runs | `tests/acceptance/6/test_stage6_one_locked_section.py::test_concurrent_writers_allocate_gapless_revisions_with_their_files` | Revisions exactly 1..100; every event has its checkpoint(s) (a restore has the source's); latest files = highest Revision's checkpoint; no `*.tmp` |
| A24 | One locked section — a failed checkpoint write leaves the manifest unchanged | `…::test_a_failed_checkpoint_write_leaves_the_manifest_unchanged` | `OSError`; manifest bytes identical; Revisions still 1-3 |
| A25 | Docking box — parser marks `center` invalid (NaN, ±inf, bool, string, 2 and 4 elements) | `tests/acceptance/6/test_stage6_docking_box.py::test_the_parser_marks_a_bad_center_invalid` (×7) | issue `"invalid"`, listed in `missing_required`; `validate_coordinates` False |
| A26 | Docking box — parser marks `box_size` invalid for the same plus a zero or negative element | `…::test_the_parser_marks_a_bad_box_size_invalid` (×10) | issue `"invalid"`; `validate_box_size` False |
| A27 | Docking box — `[-5, 0, 1]` stays a valid `center` | `…::test_the_parser_keeps_a_negative_center_and_a_good_box_valid` | no issue |
| A28 | Docking box — `run_moldina_docking` raises `ValueError` naming the field, before `output_dir` exists | `…::test_the_runner_refuses_a_bad_box_before_creating_output_dir` (17 cases) | `ValueError` containing `center`/`box_size`; `output_dir` absent |
| A29 | Docking box — `run_docking` answers `-32000` | `…::test_the_run_docking_tool_answers_a_bad_box_with_a_tool_error` (17 cases; server from `harness.tool_server` on the work folder `<tmp_path>/job`, request with `harness.auth_headers()`; the receptor, the ligand and `output_dir` all under that one work folder, amended 2026-12-16 so the call passes Stage 17's path confinement and reaches the box check) | error code -32000, message names the field; `output_dir` absent |
| A30 | Docking box — the CLI's box-size prompt refuses `[-5, 0, 1]` | `…::test_the_cli_box_size_prompt_refuses_a_non_positive_size` | asked again; `[25.0, 30.0, 35.0]` taken |
| A31 | `common/docking_box` (public interface) | `…::test_the_shared_rule_*` (18) | `None` for valid, a reason otherwise; `ValueError("center…"/"box_size…")`; float triples |
| A32 | Front ends — `resume_session` on a corrupt manifest raises and keeps GUI state | `tests/acceptance/6/test_stage6_front_ends.py::test_loading_a_job_with_a_corrupt_manifest_raises_and_keeps_the_gui_state` (×2) | `CorruptJsonError`; viewed Job, active Session, form and params unchanged; Job folder unchanged |
| A33 | Front ends — the refusal is one the Sessions tab already catches | `…::test_the_load_error_is_one_the_sessions_tab_already_catches` | unreadable → `OSError`/`ValueError`; missing → `ManifestMissingError` |
| A34 | Front ends — the Sessions tab shows "Could not load <job id>: …" and stays on the previous Session | GUI tier: `tests/acceptance/6/test_stage6_gui_load.py::test_loading_a_session_with_a_truncated_manifest_reports_it_and_stays` | `sessions-error` reads `Could not load <JOB_B>: …workflow_manifest.json…`; still on JOB_A; `checkpoints/` unchanged |
| A35 | Front ends — CLI `show history` on a corrupt manifest | `tests/acceptance/6/test_stage6_front_ends.py::test_show_history_on_a_corrupt_manifest_prints_one_error_line` (×2) | one line, starts `❌`, names the manifest; nothing written |
| A36 | Front ends — CLI `undo` on a corrupt manifest | `…::test_undo_on_a_corrupt_manifest_prints_one_error_line_and_writes_nothing` (×2) | returns False; one `❌` line; nothing written; nothing marked pending |
| A37 | Front ends — CLI reports a missing manifest beside checkpoints (design) | `…::test_show_history_and_undo_report_a_missing_manifest_beside_checkpoints` | `❌ Cannot read the revision history…` once each |
| A38 | Five tolerant readers behave as before on a corrupt file, now with a warning | `tests/acceptance/6/test_stage6_tolerant_readers.py` (5 tests: results merge (orchestrator from `harness.orchestrator` on `harness.fake_tools`), `load_workflow_results`, `read_docking_progress`, the session listing, `load_settings`) | `None`/defaults as before; the listing keeps the good Session as the only completed one and either leaves the corrupt one out or lists it among the failed marked `damaged: True` (amended 2026-12-05 for Stage 6b EC7); a warning naming the file |
| A39 | Characterisation tests over `file_io` and `workflow_state_manager` stay green | `python3 -m pytest tests/characterization/6 -p no:cacheprovider` | 37 pass (1 skips on Windows) |
| A40 | Q2 State integrity — "A corrupt, concurrent or interrupted write never loses Revision history" | A1–A6, A12 (corrupt), A13–A24 (concurrent, interrupted) | as above |
| A41 | Q6 Suite trustworthiness — the default run opens no socket and writes no repo state | every check above runs on `tmp_path`; the MCP server is built by the harness and driven through Flask's test client; `python3 -m pytest -q -p no:cacheprovider` (whole host suite) | the suite plugin's socket, docker and repo-write guards stay green |

## Harness needed

Added by `/amend-acceptance 6` (2026-12-11): construction moved into `tests/harness/` so these
checks survive Stage 13 with only the harness changed. They use the functions of
`docs/stages/13/stage.md` ("Harness functions" and "Harness for the migration") as written, the
same way Stage 4's amended checks do, and import nothing Stage 13 adds or removes (no
`call_mcp_tool`, no `orchestrator.services`, no `MoldinaRunnerServer` or `WorkflowOrchestrator`
constructor, no port class). Used, and the behaviour the checks rely on:

- `harness.TEST_SECRET: str` and `harness.auth_headers(secret: str = TEST_SECRET) -> dict[str, str]`:
  every `/mcp` request (A29) carries `auth_headers()`; before Stage 13 the server ignores it.
- `harness.tool_server(service: str, root: Path, **settings) -> MCPServer`: called as
  `tool_server("moldina_runner", <tmp_path>/job)` with no settings (A29; amended 2026-12-16:
  the folder is the call's one work folder, and every path the call sends lies below it). The checks rely
  on: `root` is an existing, otherwise empty directory the server may use for its cache; the
  Tools are not yet registered (the check sets `server.runner` to its own `MoldinaRunner`, then
  calls `setup_tools()`, so the `run_docking` handler uses that runner); the result is the real
  `MoldinaRunnerServer` with an `app` (Flask) attribute; the default `ServerSettings` apply.
- `harness.fake_tools(handlers: Mapping[str, Callable[[dict], dict]] | None = None, *,
  healthy: bool = True)`: with `{"download_structures": handler}` (A38's results merge). The
  check relies on: the handler receives the call's arguments and its return value is the
  Tool's result.
- `harness.orchestrator(root: Path, tools: ToolServices, **kwargs) -> WorkflowOrchestrator`:
  `root` (`tmp_path`) is the orchestrator's `output_base`, so `execute_workflow(..., job_id=J)`
  merges into `<root>/J/workflow_results.json` (A38); the `get_input_files` Step's
  `download_structures` call reaches `tools.call("rcsb_downloader", "download_structures",
  arguments, timeout=...)`.

No function beyond the design's list is needed.

The old A38 check replaced `call_mcp_tool` with a `Mock` that answered every Tool; the fake
answers only `download_structures`, the one Tool the one-Step Workflow calls, so the check's
meaning is unchanged. A29's server cache moves from `<tmp_path>/server-cache` to the harness's
place under `<tmp_path>/server`; the checked `output_dir` (`<tmp_path>/docking_results`) is
outside it, as before.

## Real-data run (performed by the owner)
```
# 1. GUI: on a Job made in the GUI with three Revisions (Sessions tab → its revision history shows 3)
cp <OUTPUT_BASE>/<job id>/workflow_manifest.json /tmp/manifest.bak
sha256sum <OUTPUT_BASE>/<job id>/checkpoints/* > /tmp/checkpoints.sha
truncate -s 40 <OUTPUT_BASE>/<job id>/workflow_manifest.json
#    Sessions tab → Load on <job id>
# 2. CLI: python3 nlp_orchestrator.py — run a docking so a Job is active, then truncate its manifest:
truncate -s 40 <OUTPUT_BASE>/<active job id>/workflow_manifest.json
#    type:  show history     then:  undo 1
# 3. Put the GUI Job's manifest back and Load it again:
cp /tmp/manifest.bak <OUTPUT_BASE>/<job id>/workflow_manifest.json
sha256sum -c /tmp/checkpoints.sha
```
Expected: step 1 — the Sessions tab shows "Could not load <job id>: … workflow_manifest.json …"
and the GUI stays on the Session it showed before; step 2 — each command prints one line
`❌ Cannot read the revision history: … workflow_manifest.json …` and nothing else; step 3 —
`sha256sum -c` reports every checkpoint `OK`, and Load lists all three Revisions.

## Negative and edge cases
- `current_revision: true` (a `bool` is an `int` in Python) → `CorruptJsonError` (design rule).
- A missing manifest beside a single state checkpoint → `ManifestMissingError`.
- A corrupt checkpoint of Revision 1 does not block restoring Revision 2.
- An empty or non-UTF-8 file, JSON `null`, a number or a string → `CorruptJsonError`.
- An empty lock file left by the pre-stage version, older than `stale_after` → still broken.
- A live lock (younger than `stale_after`) is never broken: `TimeoutError` after ~`timeout`.
- A box size with one zero or one negative element (`[20, 0, 20]`, `[20, 20, -1]`) → invalid.
- A tuple or a negative `center` → valid; `require_docking_box` returns float triples.
- NaN and ±inf reach `run_docking` as JSON `NaN`/`Infinity` (Python's json accepts them).

## Not covered
- **Two processes or two containers** contending for one lock: the checks use threads in one
  process (the filesystem calls are the same); behaviour on the Docker Desktop shared volume
  across the Windows host and a container is unverified.
- **Disk full, power loss, `fsync`**: no check simulates them (design Risks).
- **Multi-uid permissions on the shared volume**: A22 checks the mode bits on Linux; reading the
  file as another uid is left to the existing permission tests.
- **A holder that overstays `stale_after`** (the residual race the design accepts): A16 checks
  only that its `release()` leaves the newer holder's file.
- **The NiceGUI rendering on the host**: A34 runs only in the UI image.
- **Constructing several `WorkflowStateManager`s at once on a folder with no manifest**: A23
  creates the manifest before the threads start; that race is outside the criteria.
