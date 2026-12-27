# Stage 6 — B1: file I/O and Revision allocation

Status: DONE (2026-12-04)
Acceptance amended 2026-12-16: the docking-box tool call puts every path in one work folder, for Stage 17's path confinement (`/amend-acceptance 1 6 6b 12b 13`)
Acceptance re-frozen 2026-12-16 (`/approve-stage 1 6 6b 12b 13`)

Design approved 2026-12-04 (owner, no changes requested). Accepted 2026-12-04 (owner).
Acceptance amended 2026-12-05: the Sessions listing check (A38) accepts a corrupt results file listed among the failed, marked `damaged`, as Stage 6b's EC7 requires (owner decision during Stage 6b's build).
Re-approved 2026-12-05 (by /approve-stage; no owner notes). No Stage 6 code changes: the amended check passes on the code Stage 6b delivers, so the stage stays DONE.
Acceptance amended 2026-12-06: the CLI box-size prompt check (A30) types a centre (`1,2,3`) instead of accepting the `[10, 20, 30]` default centre, which Stage 8 removes (R0-48, owner decision 2026-12-05); what it checks (a non-positive box size is refused and asked again) is unchanged.
Acceptance amended 2026-12-11: the docking-box server check (A29) and the results-merge check build the `moldina-runner` server, the orchestrator and its Tool fake through `tests/harness/` ("Harness needed" in acceptance.md), so Stage 13's constructor changes touch only the harness; no check changed meaning (owner, /amend-acceptance 6).
Acceptance re-frozen 2026-12-14 (owner, /approve-stage 6).
Acceptance amended 2026-12-27: the temp-file check (A18) compares the `os.replace` sources per write instead of counting three calls, because Windows may refuse a replace and the write retries it; one replace is refused on purpose, so the retry with the same temp file is now required (owner, `/amend-acceptance 6`; `.scratch/r11-findings/issues/09`)
Acceptance re-frozen 2026-12-27 (owner, `/approve-stage 6`)
Re-approved 2026-12-06 (by /approve-stage; no owner notes). No Stage 6 code changes: the amended check passes on the code Stage 8 delivers, so the stage stays DONE.

Kind: **defect** · Module: M2 (plus the `moldina-runner` input check, M1) · Closes: R0-4, R0-11,
R0-12, R0-15, R0-19 (`.scratch/r0-baseline/issues/03-stage-b-session-and-state-integrity.md`)

## Goal
A corrupt, concurrent or interrupted write must never lose Revision history: tell "missing" apart
from "corrupt", make the lock and the atomic write actually safe, and allocate a Revision and write
its files in one locked section.

## Scope
- In: `common/file_io` — `load_json_dict`'s three cases (missing → `None`, unreadable and corrupt →
  typed error), `FileLock`'s stale-lock busy loop, its ownership token and guarded break by rename,
  `atomic_write_json`'s fixed temp name and leaked descriptor;
  `services/llm_orchestrator/workflow_state_manager` — refusing to overwrite an unreadable,
  corrupt or missing-beside-checkpoints manifest, refusing to restore a corrupt checkpoint, and one
  locked section covering the diff, the manifest update and every write; the GUI's Load and the
  CLI's `show history`/`undo` reporting such a manifest; Docking box validation at both ends
  (parser and moldina runner).
- Out: the orchestrator's input copying, config bounds and tolerant readers (Stage 6b); GUI guards
  (Stage 7); CLI gates (Stage 8); the Job run record (Stage 9); the merge of
  `workflow_results.json` (Stage 15); rebuilding a manifest from its checkpoints (Future Work);
  R1-23's two receptor writes (not JSON, so `atomic_write_json` does not reach them; its Future
  Work trigger is updated); upper bounds on box size (Stage 17).

## Exit criteria
- **Corrupt manifest.** For each of: a 0-byte file, JSON truncated mid-object, a JSON list,
  `current_revision` not an integer, `events` not a list — constructing a `WorkflowStateManager` on
  the folder raises `CorruptJsonError` naming the manifest path, and on an instance built before
  the corruption, `save_parameters_checkpoint`, `save_execution_state_checkpoint` and
  `restore_revision` raise it too. After each attempt, `workflow_manifest.json` and every file in
  `checkpoints/` are byte-identical to before and no other file in the Job folder has appeared or
  changed.
- **Unreadable manifest** (a directory at the manifest path; a `PermissionError` injected on open)
  raises `UnreadableJsonError`, with the same preservation.
- **Missing manifest.** With no checkpoint files a missing manifest starts a fresh one (as today);
  beside one or more `checkpoints/rev_*` files it raises `ManifestMissingError` and writes nothing.
- **`load_json_dict`, three separate tests**: a missing file returns `None`; a corrupt one (invalid
  JSON, bytes that are not UTF-8, valid JSON that is not an object) raises `CorruptJsonError`; an
  unreadable one (a directory, an injected `PermissionError`) raises `UnreadableJsonError`. Both
  errors are `JsonFileError`s carrying `.path`, with the original exception as `__cause__`;
  `CorruptJsonError` is a `ValueError` and `UnreadableJsonError` an `OSError`.
- **Corrupt checkpoint.** `load_checkpoint` and `restore_revision` raise `CorruptJsonError` for a
  corrupt checkpoint file of that Revision instead of reporting "no parameters at that Revision",
  and a refused restore writes nothing.
- **FileLock.** When removing a stale lock keeps failing (rename and unlink raise
  `PermissionError`), `acquire()` raises `TimeoutError` within `timeout` + 0.5 s and makes at most
  `timeout / 0.05 + 5` open attempts. Two waiters that both observe one stale lock are never inside
  the lock at the same time (a test that makes both observe it before either breaks it, repeated
  50 times). The lock file holds its holder's token, and `release()` leaves a lock file that holds
  another token in place. A crashed holder's lock (older than `stale_after`) is still broken and
  acquired, as today.
- **atomic_write_json.** Its temp file is unique per call and in the target's folder. A failed
  dump (a non-serializable value) or a failed `os.replace` leaves the target byte-identical, no
  `*.tmp` file in the folder, and no open descriptor (the temp file is deletable on Windows). Eight
  threads writing one path 50 times each raise nothing and leave a valid JSON object equal to one
  of the payloads and no `*.tmp` file. The `mode` behaviour is unchanged.
- **One locked section.** Four threads, each with its own `WorkflowStateManager` on one real temp
  Job folder, interleave parameter checkpoints, state checkpoints and restores (25 operations each,
  the whole run repeated 10 times). Afterwards: the manifest's event Revisions are exactly
  1..N with no gap or duplicate; every event has its checkpoint file(s); `workflow_parameters.json`
  carries the highest Revision that wrote parameters and equals that checkpoint's content, and
  `workflow_state.json` likewise for state; no `*.tmp` file is left. A failure while writing a
  checkpoint leaves the manifest unchanged.
- **Docking box.** The parser marks `center` invalid for NaN, ±inf, a bool element, a string
  element, a 2- and a 4-element list; `box_size` the same plus any zero or negative element
  (`[-5, 0, 1]`), while `[-5, 0, 1]` stays a valid `center`. `MoldinaRunner.run_moldina_docking`
  raises `ValueError` naming the field for each of those, before `output_dir` exists, and the
  `run_docking` tool answers with a JSON-RPC error (`-32000`). The CLI's box-size prompt refuses
  `[-5, 0, 1]`.
- **Front ends.** `ui.core.sessions.resume_session` on a Job with a corrupt manifest raises
  `CorruptJsonError` and leaves the GUI state unchanged (viewed Job, active Session, form
  Parameters); the Sessions tab shows "Could not load <job id>: …" through its existing handler.
  The CLI's `show history` and `undo` on an active Job whose manifest is corrupt print one line
  starting `❌` that names the manifest path, and write nothing.
- The five tolerant readers (`orchestrator` results merge, `ui/core/sessions.load_workflow_results`,
  `ui/core/results_view`, `ui/job_history`, `ui/settings`) behave as before on a corrupt file
  (`None`, or for the Sessions listing a failed entry marked `damaged`, never completed; now with
  a logged warning).
- Characterisation tests over `file_io` and `workflow_state_manager` stay green.

## Real-data example
On a real Job folder with three Revisions made in the GUI: truncate `workflow_manifest.json`, then
Load the Session in the GUI — it reports "Could not load <job id>: … workflow_manifest.json …" and
stays on the previous Session; in a CLI Session, truncate the active Job's manifest and type
`show history` and `undo 1` — each prints the `❌` line. Nothing is overwritten
(`checkpoints/` unchanged), and after the file is restored a Load lists all three Revisions.
(The CLI never opens an existing Job, so its report is on the active one.)

## Design
### Approach
Five changes, each test-first, in this order (each a slice and a commit):

1. **`load_json_dict` tells the three cases apart.** It opens the file directly (no `exists()`
   check, so no race): `FileNotFoundError` → `None`; any other `OSError` (`IsADirectoryError`,
   `PermissionError`) → `UnreadableJsonError`; `UnicodeDecodeError`, `json.JSONDecodeError` or a
   top-level value that is not an object → `CorruptJsonError`. Callers that were tolerant on
   purpose switch to `load_json_dict_or_none`, which catches `JsonFileError`, logs one warning with
   the path and reason, and returns `None` — their behaviour is unchanged (Stage 6b revisits them).
2. **`atomic_write_json` gets a unique temp file and a `finally`.** The temp file is
   `.<name>.<uuid4 hex>.tmp` beside the target, created with `os.open(O_WRONLY | O_CREAT |
   O_EXCL, mode or 0o666)` — the umask still applies, so the default permissions match today's,
   and `mode` needs no `chmod` because the file is always new. The descriptor goes into
   `os.fdopen` at once (closed by `os.close` if `fdopen` itself fails); any exception before
   `os.replace` completes unlinks the temp file and re-raises. On Windows, `os.replace` onto a
   target that another writer is replacing at that moment raises `PermissionError` (measured on
   the owner's host: 58–89 of 400 replaces from 8 threads), so the replace retries a
   `PermissionError` up to 20 times, 10 ms apart, before giving up, as `moldina-runner`'s progress
   write already does. On Linux the first attempt succeeds. Rejected: `tempfile.mkstemp`, which
   creates files `0o600` and would make every shared file unreadable to the other uid (the services and the GUI run as
   uid 1000, some writers as root).
3. **`FileLock` gets a token, a guarded break, and no busy loop.**
   - `acquire()` creates the lock file with `O_EXCL` and writes a fresh `uuid4().hex` token into
     it; `self._token` keeps it.
   - On Windows, opening a lock file that is being deleted, or removing one that another thread
     holds open to read its token, raises `PermissionError`; on the lock path (and on the guard
     path) that counts as "busy", like `FileExistsError`, and falls through to the deadline.
   - On `FileExistsError` it reads the existing token and the file's age. When the age exceeds
     `stale_after`, it tries to create the guard file `<lock>.break-<seen token>` with `O_EXCL`.
     Only the waiter that creates the guard may break: it re-reads the lock's token, and only if
     it is still the one judged stale it renames the lock to `<lock>.stale-<uuid>` and unlinks
     that; then it removes the guard. A waiter that loses the guard race does nothing. A guard
     itself older than `stale_after` (a breaker that crashed between two syscalls) is unlinked.
   - Every path through the loop — a failed break, a lock that vanished, a live lock — ends at the
     deadline check and the 0.05 s sleep, so `timeout` always holds (R0-11's busy loop came from a
     `continue` that skipped both). The one exception is a successful break, which retries the
     create once at once.
   - `release()` closes the descriptor, then unlinks the lock only if the file still holds its own
     token; otherwise it logs a warning (the lock was broken because it was held past
     `stale_after`) and leaves the file.
   - Why a guard file and not a bare rename: a bare rename moves whatever is at the path, so a
     second waiter that judged the *old* lock stale would rename the *new* holder's lock away. The
     guard makes "break the lock holding token T" happen at most once, and the re-read under the
     guard sees that T is still there. The residual case is a holder that outlives `stale_after`
     and releases inside the breaker's re-read-to-rename window; holding past `stale_after` is
     already outside the lock's contract (Risks).
   - Rejected: kernel locks (`fcntl.flock` / `msvcrt.locking`). They drop staleness altogether, but
     whether they hold across containers on the Docker Desktop shared volume and between the
     Windows host and a container is unverified, and the lock file would need to be openable for
     writing by both uids. The plan's exit criterion names the rename-and-token approach.
4. **`WorkflowStateManager`: refuse, then one locked section.**
   - `_read_manifest` uses the strict `load_json_dict` and also checks the shape
     (`current_revision` an `int` that is not a `bool`, `events` a `list`), raising
     `CorruptJsonError` for a bad shape. A missing manifest is fresh only when `checkpoints/` holds
     no `rev_*_*.json` file; otherwise `ManifestMissingError`.
   - `__init__` reads the manifest once (after creating a fresh one when allowed), so opening a Job
     with a bad manifest fails before any caller acts on it.
   - The three writers share one private method, `_commit_revision(event_type, details,
     build_files, log_message)`, which inside `FileLock(manifest_lock_file)`: reads the manifest
     (strict), computes the next Revision, calls `build_files(revision)` to get the
     `{path: payload}` writes and the log line (the parameters diff now reads the latest parameters
     *inside* the lock, R0-15), writes the checkpoint file(s), then the manifest, then the "latest"
     file(s), then the `job.log` line. Checkpoints first: a failure there leaves the manifest
     untouched, so a Revision listed in the manifest always has its checkpoint. A checkpoint
     orphaned by a crash before the manifest write carries a Revision the manifest never listed,
     and the next commit overwrites it.
   - `restore_revision` loads the checkpoint inside the lock; `load_checkpoint` reads checkpoint
     files strictly (a corrupt checkpoint raises), while the "latest" and draft files keep the
     tolerant read — they are derived copies, and today's warning-and-`None` stays.
5. **Docking box validation at both ends.** A new `common/docking_box.py` (precedent:
   `common/docking_algorithm.py`, shared by the parser and the runner) holds the one rule: a list
   or tuple of exactly three finite `int`/`float` values, no `bool`; a box size additionally > 0.
   The parser's `validate_coordinates` uses it for `center`, a new `validate_box_size` for
   `box_size`, and the CLI's box-size prompt calls `validate_box_size`.
   `MoldinaRunner.run_moldina_docking` validates both before `_claim_output_dir` (beside the
   algorithm and run-id checks); the server handler passes `center`/`box_size` through instead of
   calling `tuple()` on them first.

Front ends: `resume_session` constructs the `WorkflowStateManager` before it touches any state, so
a refused Load changes nothing; `CorruptJsonError` is a `ValueError` and `UnreadableJsonError` an
`OSError`, so the Sessions tab's existing `except (OSError, ValueError)` reports it.
`_handle_show_history` and `_handle_undo_revision` in `nlp_orchestrator.py` catch `JsonFileError`
and `ManifestMissingError` and print `❌ Cannot read the revision history: <error>`.

### Public interface (used by the acceptance checks)
`common/file_io.py`:
```python
class JsonFileError(Exception):           # .path: Path; str() names the path and the reason
class CorruptJsonError(JsonFileError, ValueError)
class UnreadableJsonError(JsonFileError, OSError)

def load_json_dict(path: str | Path) -> Optional[Dict[str, Any]]
    # None if missing; CorruptJsonError / UnreadableJsonError otherwise; cause chained
def load_json_dict_or_none(path: str | Path) -> Optional[Dict[str, Any]]
    # None for missing, corrupt or unreadable; logs a warning for the last two
def atomic_write_json(path, payload, indent=2, mode=None) -> None   # signature unchanged
class FileLock:                            # signature unchanged: (lock_path, timeout=10.0, stale_after=30.0)
    def acquire(self) -> None              # TimeoutError after `timeout`
    def release(self) -> None
    # lock file content: the holder's token (32 hex chars); guard file <lock>.break-<token>
```
`services/llm_orchestrator/workflow_state_manager.py`:
```python
class ManifestMissingError(ValueError)    # .job_dir; manifest absent but checkpoints/ has rev_* files
WorkflowStateManager(job_dir)            # raises CorruptJsonError / UnreadableJsonError / ManifestMissingError
# save_parameters_checkpoint, save_execution_state_checkpoint, restore_revision, load_checkpoint,
# list_revisions, get_current_revision, parameters_ran: unchanged signatures; raise the same errors
```
`common/docking_box.py` (new):
```python
def center_issue(value: Any) -> Optional[str]     # None if valid, else a short reason
def box_size_issue(value: Any) -> Optional[str]
def require_docking_box(center: Any, box_size: Any) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]
    # ValueError("center: …" / "box_size: …")
```
`services/llm_orchestrator/workflow_parser.py`: `WorkflowParser.validate_coordinates(coords) ->
bool` (tightened), `WorkflowParser.validate_box_size(sizes) -> bool` (new); parameter issues for
`center`/`box_size` stay `"missing"`/`"invalid"`.
`services/moldina_runner/__init__.py`: `MoldinaRunner.run_moldina_docking(...)` raises `ValueError`
for an invalid `center`/`box_size` before any file or folder is created; MCP `run_docking` answers
`-32000`.
CLI: `show history` / `undo <n>` print `❌ Cannot read the revision history: <error naming the
manifest path>`.

### Slices, ports and adapters touched (A4 category for each dependency)
No port is added or changed. Dependencies touched: the filesystem (local stand-in, used directly
— tests run on real temp folders); the shared output volume across containers (local stand-in;
its multi-uid permissions are kept by creating temp files with `0o666` under the umask). The
`moldina-runner` MCP tool is remote but owned; only its input validation changes.

### Level check (does this stage fire an A0 trigger?)
No. No new deployable, port, adapter or second implementation of anything. `common/docking_box.py`
is shared policy for two parts, like `common/docking_algorithm.py`; `services` → `common` is an
allowed import, and no `.importlinter` line changes.

### Data shapes and contract changes
- Job folder contract (`docs/contracts/job-folder.md`, assembled in Stage 14): file names and
  shapes unchanged. New transient files, all dot-prefixed: `.<name>.<hex>.tmp` (was
  `<name>.tmp`), `<lock>.break-<token>` and `<lock>.stale-<hex>` while a stale lock is broken;
  lock files now contain a token. No reader globs for any of them (checked: the only other `.tmp`
  user is `moldina-runner`'s own progress write).
- `moldina-runner` contract (`docs/contracts/moldina-runner.md`): `run_docking`'s failure list
  gains "an invalid `center` or `box_size`". No shape or code change; these inputs never produced a
  valid dock (a 2-element list crashed after creating `output_dir`, a negative size reached the
  binary). Recorded in the doc; no separate compatibility review, because the only producer, the
  orchestrator's parser, applies the same rule from this stage, and X1 reviews both sides.

### Files
- `common/file_io.py` — errors, `load_json_dict`, `load_json_dict_or_none`, `atomic_write_json`,
  `FileLock`
- `common/docking_box.py` — new
- `services/llm_orchestrator/workflow_state_manager.py` — strict manifest, `ManifestMissingError`,
  `_commit_revision`
- `services/llm_orchestrator/workflow_parser.py`, `services/llm_orchestrator/orchestrator.py`
  (results merge → `load_json_dict_or_none`)
- `services/moldina_runner/__init__.py`, `services/moldina_runner/server.py`
- `nlp_orchestrator.py` — box-size prompt, `show history`/`undo` reporting
- `ui/core/sessions.py`, `ui/core/results_view.py`, `ui/job_history.py`, `ui/settings.py`
- Unit tests: `tests/test_common_file_and_path_utils.py`, `tests/test_workflow_state_manager.py`,
  `tests/test_llm_orchestrator.py`, `tests/test_moldina_runner.py`, `tests/test_ui_core_sessions.py`,
  `tests/test_nlp_orchestrator.py`, new `tests/test_docking_box.py`.
  `test_load_json_dict_returns_none_for_non_object_json` pins R0-4's defect and is rewritten to
  expect `CorruptJsonError` (approving this design approves that change, G2).
- CI and commands: `tests/acceptance/6/test_stage6_gui_load.py` joins the CI `gui-tier` job's
  file list and the GUI-tier command in `CLAUDE.md` (it needs NiceGUI, so the host skips it).
  The POSIX-only mode check runs in CI's Linux `test` job.
- Docs: `docs/contracts/moldina-runner.md`, `docs/architecture.md` (the new `common` module),
  `GLOSSARY.md` if a user-facing term is needed (none planned: messages say "revision history"),
  `docs/plan.md` (R1-23's Future Work trigger, and a Future Work row for rebuilding a manifest from
  its checkpoints), `CHANGELOG.md`.

### Test seams (unit, contract/integration, live, evals)
All host tier; no opt-in tier is needed.

| Seam | Catches | Misses |
|---|---|---|
| `load_json_dict` / `atomic_write_json` on real files in `tmp_path`; faults injected by monkeypatching `os.replace`, `json.dump`, `builtins.open` in `common.file_io` | the three read cases, temp-file cleanup, leaked descriptor (Windows refuses to delete an open file), concurrent writers | a real disk-full or power loss (no `fsync`, Risks) |
| `FileLock` on real lock files with threads; staleness made by `os.utime`; both waiters forced to see the stale lock by a barrier in a monkeypatched read; failures injected into `os.rename`/`os.unlink` | busy loop (open attempts counted), double holders, token check in `release()` | two *processes* or two containers (threads share one process; the filesystem calls are the same) |
| `WorkflowStateManager` on a real temp Job folder, several instances across threads | refusal and byte-preservation, allocation and latest/manifest agreement, write order on a failed checkpoint | cross-container uids (kept by the existing permission test) |
| `WorkflowParser` and `common.docking_box` in-process | every bad vector at the parser | — |
| `MoldinaRunner.run_moldina_docking` with the repo's runner fixture (no binary call: validation precedes it) and the MCP server's test client | refusal before `output_dir` exists; `-32000` | — |
| `ui.core.sessions.resume_session` with a plain state object (as `tests/test_ui_core_sessions.py` does); `nlp_orchestrator` handlers with `capsys` | state unchanged on a refused Load; the CLI's printed line | the NiceGUI rendering of the error (the handler is unchanged; checked by hand in the real-data example) |

Mutation testing at close (Full profile): `tools/mutate.sh` on `common/file_io.py`,
`common/docking_box.py`, `services/llm_orchestrator/workflow_state_manager.py`.

### Dependencies added (with reasons)
None (`uuid`, `math`, `os` are standard library).

### Risks and open questions
- **Holder past `stale_after`.** A holder still alive after 30 s can have its lock broken; its
  `release()` then leaves the newer holder's file alone, but for that moment two writers are in.
  Today's longest locked section is a few small JSON writes; the default stays 30 s. Recorded, not
  fixed (it is inherent to any staleness rule without kernel locks).
- **No `fsync`.** A power loss can still leave a zero-length file after `os.replace` on some
  filesystems; Stage 6 then reports it as corrupt instead of overwriting history, which is the
  goal. Adding `fsync` costs every write on the Docker Desktop volume; Future Work if a truncated
  file is ever seen after a crash.
- **More work under the lock.** The locked section now includes up to four small writes and the
  log line; the 10 s timeout leaves a wide margin.
- **A corrupt manifest blocks the Job** until someone repairs the file; nothing rebuilds it from
  the checkpoints. A Future Work row records that, with the trigger "a corrupt manifest is seen
  on real data".
- **Windows `os.replace` onto an open file** can raise `PermissionError` when a reader holds the
  target open on a Windows host; unchanged by this stage (existing Future Work row for the
  pointer file covers the same pattern).
- Open questions: none.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/6/`
- Characterisation: needed — `tests/characterization/6/` over `common/file_io` and
  `workflow_state_manager`, excluding the named defects (R0-4's `None` for corrupt and
  unreadable files, R0-11, R0-12, R0-15) and the corrupt-checkpoint restore
- Port contract suite: not needed (no port added or changed)
- Eval set: not needed (no prompt, ranking or agent behaviour changes)

## Close report
### Close report (2026-12-04)

**Delivered:** see "Delivered" below. Six test-first slices (one commit each), one docs commit
and three test commits written from the mutation results.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `2413 passed, 122 skipped, 100 deselected in 520.65s` · spec tests:
`python3 -m pytest tests/acceptance/6 tests/characterization/6` → `185 passed, 3 skipped` on the Windows host
(skips: the POSIX mode check, and the GUI Load check, which needs NiceGUI); in Linux
(`mcp-docking-ui:latest`) all host-tier spec tests pass; the GUI tier with the CI file list →
`232 passed in 187.27s` (includes A34) · lint and architecture: `pre-commit run --all-files`
all Passed (ruff, import-linter, gitleaks) · types (reporting only): 70 mypy errors at
`stage-6-start` and at HEAD, identical per file, so the stage adds none; the pyproject baseline
of 69 was already one below (issue `.scratch/stage6-findings/issues/01`).
Spec files unchanged since approval: `git diff stage-6-start..HEAD -- tests/acceptance/6
tests/characterization/6 docs/stages/6/acceptance.md` is empty.

**Mutation testing:** `tools/mutate.sh --tag stage5 common/file_io.py common/docking_box.py
services/llm_orchestrator/workflow_state_manager.py` (`mcp-docking-base:latest` does not exist
on this host; the stage adds no dependency, so `stage5` has the same environment). The other
changed files (`workflow_parser.py`, the moldina runner, `nlp_orchestrator.py`, `ui/core/*`,
`ui/*`) changed by a few lines each and were not mutated.
- First run: 616/774 killed (79.6%), 155 survived, 3 no tests.
- Tests added from the survivors (`9a6dfb3`, `c8a5441`): second run **685/774 killed (88.5%)**,
  89 survived.
- `be3d7f4` then kills 3 more, verified by applying each mutant by hand and running the file in
  Linux: the replace retry's `- 1` → `+ 1` (a lasting `PermissionError` on replace was swallowed)
  and two `return False` → `return True` (a live lock, and a guard Windows refuses to create,
  were retried at once instead of polled). The verified total is **688/774 (88.9%)**.
- Race mutants that `mutate.sh` cannot see, because it does not run `tests/acceptance`, checked
  by hand against `tests/acceptance/6/test_stage6_file_lock.py` in Linux: `_break_if_stale`'s first
  check `or` → `and` is killed by A14. The guard's `O_EXCL | O_WRONLY` → `&` survived A14 and is
  killed by the unit test `test_a_live_guard_on_a_stale_lock_makes_waiters_wait_not_spin`.
- The 86 remaining survivors, each group with why no test can tell it apart:
  - Equivalent in the mutation environment (12): `encoding="utf-8"` → `None`/omitted/`"UTF-8"`,
    `"r"` omitted, `"ascii"` → `"ASCII"` in `atomic_write_json`, `load_json_dict`,
    `FileLock._try_create` and `_read_token`. Linux's default encoding is UTF-8 and the token is
    hex. On a Windows host the default is cp1250, and `test_mode_is_accepted_and_the_content_is_written`
    (an `é` round trip) catches the write side there.
  - Equivalent (10): `missing_ok=True` → `False`/`None` (the temp file and the just-created lock
    always exist in those branches); the lock and guard file modes `0o666` → default/`0o667`
    (nothing reads those bits); the lock file name in `WorkflowStateManager.__init__` (2).
  - Equivalent (5): `JsonFileError`'s `super().__init__(None)` (`__str__` is overridden);
    `FileLock._token = ""` and `release()`'s `_fd = ""` (both lead to the same branch or are
    never read); `_break_if_stale`'s guard suffix always `"unknown"` (guards still serialize
    breakers per lock); the re-check under the guard `or` → `and` (it differs only when the token
    changed *and* the new lock is also stale, and breaking a stale lock is then still correct).
  - Timing boundaries (5): `>=`/`>` at the deadline, at `stale_after`, and on a guard's age;
    retry counts `- 1` → `- 2` (one fewer retry) in `_replace_with_retry` and `release()`.
  - One extra immediate retry or one poll of delay (2): `_break_if_stale` returning `True` when
    someone else broke the lock first, and `False` after its own successful break.
  - Log text only (24): the wording, arguments or level of `logger.warning`/`logger.info`
    calls in `FileLock` and `WorkflowStateManager`, and `_default_log_message`'s `'unknown'`
    default (4).
  - Pre-existing code the stage did not change (27): defaults in `list_revisions` (16),
    `parameters_ran` (6), `get_current_revision` (3; equivalent now, since `_load_manifest`
    fills the keys), `load_draft_parameters` (1), `_format_parameters_diff`'s separator (1)
  - Killed only by acceptance A14 (1): `_break_if_stale`'s first check `or` → `and` (above).
  (12 + 10 + 5 + 5 + 2 + 24 + 27 + 1 = 86.)

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| The mypy baseline (69) is one below the real count (70) at `stage-6-start` already | `pyproject.toml` `[tool.stage-baselines]` | mypy 2.4.1 in a container on both trees | Read the CI `types` job's count, then correct the baseline | `.scratch/stage6-findings/issues/01-mypy-baseline-off-by-one.md` |
| The CLI crashes printing `❌` to a cp1250 pipe | `nlp_orchestrator.py` | the real-data run below, without `PYTHONIOENCODING` | Already R0-89 (Stage B group); no new entry | `.scratch/r0-baseline/issues/03-…md` (comment added) |
| The design listed `CHANGELOG.md` among the files, but the repo has none | design "Files" | `ls` | Leave: the commits and this report hold the history; adding a changelog is a separate decision | this report |
| A corrupt `workflow_results.json` is still overwritten by the next results merge (now with a warning) | `services/llm_orchestrator/orchestrator.py` results merge | by design (tolerant reader kept) | Stage 15 owns the merge | Plan, Stage 15 |
| The mutation tool does not run `tests/acceptance`, so some survivors are killed only by spec tests | `tools/mutate.sh` | the hand checks above | Existing Future Work row (Stage 4's 576 survivors) | Future Work |

Future Work rows added: rebuilding a manifest from its checkpoints; `fsync` before the replace.
R1-23's trigger was updated, because Stage 6's atomic write does not reach the receptor files.

**3. Docs updated:** `docs/STATE_PERSISTENCE_STRATEGY.md` (atomic writes, strict reads, the
locked commit, the lock token), `docs/contracts/moldina-runner.md` (the new failure case),
`docs/architecture.md` (`common/` gains the Docking box rule), `README.md` (`common/` tree),
`CLAUDE.md` (GUI-tier command), `docs/plan.md`. Pre-existing drift fixed: the README `common/`
tree was missing `job_log`, `param_diff`, `docking_algorithm`, `docking_stop` and
`pdb_geometry`; the `CLAUDE.md` GUI-tier command was missing the Stage 2 and 3 checks CI
already ran. GLOSSARY: no new terms (user-facing text says "revision history").

**4. Acceptance run sheet** (the one manual row in acceptance.md, "Real-data run (performed by
the owner)", run by the agent on a copy, see 5):

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| Real-data run | step 1 — the Sessions tab shows "Could not load <job id>: … workflow_manifest.json …" and the GUI stays on the Session it showed before; step 2 — each command prints one line `❌ Cannot read the revision history: … workflow_manifest.json …` and nothing else; step 3 — `sha256sum -c` reports every checkpoint `OK`, and Load lists all three Revisions. | On a copy of a real Job (13 Revisions), through `ui.core.sessions.resume_session` and the CLI handlers rather than the live GUI: step 1's error text and the unchanged GUI state as expected; step 2 one `❌` line each; step 3 the Job folder byte-identical (MD5 of every file), and all 13 Revisions listed after the restore. **Look closely:** the NiceGUI rendering of step 1 was checked only by A34 in the GUI tier. The live stack runs images built before this stage, so the owner's run needs rebuilt images (`./docker_build.sh`) and a recreated stack. |

Executable acceptance tests: `python3 -m pytest tests/acceptance/6 tests/characterization/6
-p no:cacheprovider` → `185 passed, 3 skipped` · acceptance files unchanged since approval: yes.

**5. Real-data example:** a copy of `orchestrator_output/job_20261111_113953_2b1aa5` (13
Revisions) in the scratchpad, manifest truncated to half its bytes, the script run with
`PYTHONIOENCODING=utf-8 PYTHONPATH=<repo> python3 run.py <copy>`:
```
Revisions before: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]
GUI Load: Could not load job_20261111_113953_2b1aa5: <copy>\job_20261111_113953_2b1aa5\workflow_manifest.json: is not valid JSON (Unterminated string starting at: line 54 column 20 (char 1208))
GUI state after refused Load: viewed_job_id = None | active Session = None
CLI> show history
❌ Cannot read the revision history: <copy>\job_20261111_113953_2b1aa5\workflow_manifest.json: is not valid JSON (Unterminated string starting at: line 54 column 20 (char 1208))
CLI> undo 1
❌ Cannot read the revision history: <copy>\job_20261111_113953_2b1aa5\workflow_manifest.json: is not valid JSON (Unterminated string starting at: line 54 column 20 (char 1208))
Job folder unchanged: True
After restoring the manifest, Load lists: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]
GUI now on: job_20261111_113953_2b1aa5
```

**6. Secrets scan:** `gitleaks detect --log-opts="stage-6-start..HEAD"` (8.18, the pre-commit
binary) → no leaks found; the pattern grep over the stage diff finds only docstrings and settings
code (`saved[key]`), no values. `.gitignore` unchanged.

**7. Commits in this stage:** see the hand-over message (`git log --oneline stage-6-start..HEAD`).

Status at close: AWAITING ACCEPTANCE

## Acceptance findings
None: accepted 2026-12-04.

## Delivered
Stage 6 made the Revision history refuse damage instead of overwriting it.
- `load_json_dict` returned `None` only for a missing file. It raised `CorruptJsonError` (a
  `ValueError`) or `UnreadableJsonError` (an `OSError`) for the rest, and the readers that could
  do without the file moved to `load_json_dict_or_none`.
- `atomic_write_json` wrote through a unique temp file, cleaned up on any failure, and retried a
  transient Windows `PermissionError` on the replace.
- `FileLock` wrote its holder's token, broke a stale lock only under the guard
  `<lock>.break-<token>`, polled on every busy path, and released only its own lock.
- `WorkflowStateManager` read the manifest and checkpoints strictly. It refused a corrupt,
  unreadable or badly shaped manifest, a missing one beside checkpoints
  (`ManifestMissingError`), and a corrupt checkpoint on restore. It committed each Revision
  (diff, checkpoints, manifest, latest files, `job.log`) in one locked section.
- `common/docking_box.py` gave the parser, the CLI prompt and `moldina-runner` one Docking box
  rule, applied by the runner before any file was written.
- The GUI's Load stayed on its Session when it refused a Job, and the CLI's `show history` and
  `undo` printed `❌ Cannot read the revision history: …`.
