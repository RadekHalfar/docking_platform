# Development Plan

> **Living document.** This is `docking_platform`'s working plan, per
> `workplan_creation_guide.md`. Completed history through Phase 10
> (the interactive CLI docking session, v1.0) has been condensed into
> [CHANGELOG.md](CHANGELOG.md) rather than kept here — read that file for
> what already shipped and how it was verified. This file starts fresh at
> **Phase 11**, using the fuller Context/Critical-Findings/staged-with-review
> structure `workplan_creation_guide.md`'s own adaptation note asks for going
> forward, rather than continuing the lighter per-phase format the earlier,
> now-archived phases used.

---

## Context

**v1.0** (Phases 1–10, see `CHANGELOG.md`) built a persistent, human-in-the-
loop docking session in the CLI (`nlp_orchestrator.py --interactive`): start
a job, change parameters, redock only the affected steps, save named result
variants, inspect history, undo. **v2.0** (Phase 11, this plan) does two
things: (1) gives every session a detailed, human-readable log capturing its
whole timeline — not just the latest run's results — and (2) wires the GUI
(`ui/app.py`, Streamlit) into that same session model, so the redock/
parameter-change/undo workflow that today only exists in the CLI also works
from the browser.

**Decisions already made** (with the project owner, before drafting):

- 2026-09-12: scope includes wiring the GUI into a continuing session
  (reusing one `job_id`/`WorkflowStateManager` across parameter edits and
  redocks), not just adding a log viewer for existing one-shot GUI jobs.
- 2026-09-12: `dev_plan.md`'s finished history (Phases 1–10) moves to
  `CHANGELOG.md`; this file starts fresh at Phase 11 with the fuller
  structure `workplan_creation_guide.md` recommends for phases going forward.
  Still-open items from the old file's tail (security hardening, GUI
  framework reconsideration) are carried into this file's Future Work, not
  dropped.
- 2026-09-12: this phase is labeled **v2.0** — the project's first version
  label (no `pyproject.toml`/`package.json`/`VERSION` existed before it).
- 2026-09-12: after every stage below (including review stages), work stops
  for the user to review and commit — see "Execution protocol." No stage is
  self-committed, regardless of size.

---

## Part 1 — Critical findings

1. **No consolidated per-session log anywhere.** Step narration exists
   (`_step_print()`, `services/llm_orchestrator/orchestrator.py:64`) but only
   reaches a console handler or, in the GUI, an in-memory queue discarded
   when the job ends (`ui/orchestrator_bridge.py:76`). *Resolution: Stage
   11.1.*
2. **`workflow_results.json` is clobbered, not merged, on every
   `execute_workflow()` call** (`orchestrator.py:564`), so a session with
   more than one redock loses earlier steps' results from the on-disk
   snapshot. The CLI already knows this is wrong and patches it in memory
   only, per-process (`nlp_orchestrator.py:395`, `_execute_partial_rerun`).
   *Resolution: Stage 11.1, fixed at the source so it's correct on disk for
   every caller, not just papered over in one process's memory.*
3. **The GUI has no session concept at all** — every "Run Docking" click
   generates a brand-new, unrelated `job_id` (`ui/app.py:173`) with
   `state_manager=None`, unlike the CLI's `InteractiveSession`. *Resolution:
   Stage 11.2.*
4. **Failed jobs are invisible in the sidebar once their live bridge is
   gone** — `list_completed_jobs()` filters to `status == "completed"` only
   (`ui/job_history.py:25`, intentionally pinned by
   `test_excludes_failed_jobs`). *Resolution: Stage 11.3.*

---

## Part 2 — Module interchange contracts

Not an HTTP API contract — the GUI calls `WorkflowOrchestrator` in-process
(`ui` and `services/llm_orchestrator` share one Python process). The real
cross-boundary contract in this repo is the **shared
`orchestrator_output/job_<id>/` directory tree** on the bind-mounted Docker
volume: the `ui` container, the orchestrator/`script-runner` process, and
each MCP service container (`rcsb_downloader`, `ligand_preparer`,
`protein_preparer`, `moldina_runner`) all see the same volume at different
mount paths, translated at the boundary by
`common/path_utils.py::to_container_path()` (outbound) and
`ui/app.py::_resolve_container_path()` (inbound). Phase 11 adds one new file
to that contract:

| File | Written by | Read by | Phase 11 |
|---|---|---|---|
| `workflow_results.json` | orchestrator process, end of each `execute_workflow()` call | `ui` (job history, results panel) | **Changed**: merges across calls instead of being overwritten (Stage 11.1) |
| `workflow_manifest.json` + `checkpoints/` | orchestrator process, via `WorkflowStateManager` | orchestrator process (rerun/undo), `ui` | Unchanged shape; now also a log-writer (Stage 11.1) |
| `docking_progress.json` | `moldina_runner` container | `ui` (live progress bar) | Unchanged |
| `job.log` | orchestrator process + `WorkflowStateManager` (**new**) | `ui` (**new**: Session Log viewer, Stage 11.3) | **New file in the contract** |

No MCP JSON-RPC tool signature changes in this phase, so no Cross-Module
Compatibility Review is triggered per `development_process_rules.md` §5 —
noted explicitly rather than silently omitted.

---

## Part 3 — Deployment & tooling

Unchanged from existing repo convention, not re-decided here: unit/contract
tests via `pytest -m "not integration"` (CI: `.github/workflows/tests.yml`),
opt-in live checks via the `integration` marker, real-system verification via
`docker compose --profile dev run --rm script-runner` / `docker compose up`
(Docker-based validation preferred over host Python). No new tooling
introduced by Phase 11.

---

## Execution protocol (every stage below, including review stages)

Per `development_process_rules.md` §3 and §8: **stop at the end of every
stage and wait to be told to proceed** — never chain straight into the next
stage. Each stop delivers:

1. Full accumulated test suite run (`pytest -m "not integration"`), not just
   what the stage added.
2. A short summary of what was actually built.
3. Docs updated in the same pass — the relevant `docs/*.md` file(s) plus this
   plan file's own stage entry flipped to done with a real past-tense
   account — found via a repo-wide grep for the stage's keywords/renamed
   symbols, not just the files the stage description names.
4. A manual test checklist (concrete commands + expected output).
5. A real-data example wherever possible, via `docker compose`, not host
   Python — explicitly noted as skipped-and-why when a stage has no
   real-data angle.
6. A suggested conventional-commit-style commit message. **Not committed by
   the assistant** — staged and handed over for review/commit.

**Review-stage triage** (R1, R2, Tier-3 — per `development_process_rules.md`
§4): every finding triaged as *fixed immediately*, *deferred with a written
reason*, or *accepted as a documented risk* — with an explicit recommendation
stated for every deferred/accepted one (fix now anyway vs. genuinely leave
it, and why), never the triage label alone. A conditional deferral
("revisit if X happens") gets all three required parts: a code comment at
the exact fix location naming the symptom/fix/trigger, a matching Future
Work bullet, and the review report's own entry updated to confirm the
trigger exists and where.

---

## Part 4 — Phase 11: Session Logging & GUI Session Management (v2.0)

### Stage 11.1 — Session log foundation + results-merge fix — DONE (2026-09-12)

Backend-only, no GUI dependency, independently testable.

**Work:**
- New `common/job_log.py`: `append_job_log(job_dir, level, message)` —
  append-mode write of one `f"{utc_iso_timestamp} [{level}] {message}\n"`
  line, guarded by the existing `FileLock` pattern (`common/file_io.py:48`)
  on a `.job_log.lock` file so the orchestrator and state manager can't
  interleave partial lines when both touch the same job_dir mid-run.
- Hook `WorkflowStateManager._next_revision()`
  (`services/llm_orchestrator/workflow_state_manager.py:58`) — the single
  choke point for every `parameters_update` / `state_update` /
  `undo_restore` event — to also call `append_job_log()`. For
  `parameters_update`, diff against the previous `load_latest_parameters()`
  and log only the changed keys (e.g. `ligand_ids: ['ATP'] -> ['HEM']`).
  `state_update`/`undo_restore` get a terser one-liner.
- `WorkflowOrchestrator.execute_workflow()` (`orchestrator.py:187`): opening
  line (job_id, job_name, requested steps); a duration appended to each
  step's existing "✅ ..." completion message; one line per `call_mcp_tool()`
  call; on failure, `traceback.format_exc()` in full (today only `str(e)`
  survives anywhere, `orchestrator.py:559`); closing line with final status
  + total elapsed time; a pointer line to the existing per-ligand
  `docking_results/<ligand>_moldina_output.log` files after docking, instead
  of duplicating their content.
- `save_results_bundle()` (`services/llm_orchestrator/interactive_session.py:48`):
  one log line on a named-bundle save (success or failure).
- **Merge fix**: before writing `results_file` (`orchestrator.py:564`), load
  any existing `workflow_results.json`, merge `results` dicts (new wins per
  step), recompute `services_executed` as `[s for s in WORKFLOW_STEPS if s
  in merged]` (import `WORKFLOW_STEPS` from `workflow_definition`), keep the
  latest call's `status`/`errors`, keep an existing non-empty `job_name` if
  the new call didn't supply one — same semantics `_execute_partial_rerun`
  already uses in memory (`nlp_orchestrator.py:395-401`), just persisted.
  No-op for a fresh job_dir, so existing single-run tests are unaffected.

**Not in scope** (see Future Work): aggregating each MCP microservice's own
container-local logger output into `job.log`.

**Exit criteria:** `pytest tests/test_workflow_state_manager.py
tests/test_llm_orchestrator.py` green, including new tests asserting (a)
`job.log` gets a diff line on `save_parameters_checkpoint`, a line on
`restore_revision`, and start/step/traceback/closing lines from
`execute_workflow()`; (b) `workflow_results.json` accumulates correctly
across two sequential `execute_workflow()` calls with different `services`
against the same `job_dir`.

**Result:** Built as scoped. `common/job_log.py::append_job_log()` is a new,
`FileLock`-guarded append-only writer (`job_dir/job.log`, one
`<UTC ISO timestamp> [LEVEL] <message>` line per call). `WorkflowStateManager`
now calls it from the single `_next_revision()` choke point: a parameter
diff line (only the keys that actually changed, `old -> new`) on every
`save_parameters_checkpoint()`, and a terser one-liner for
`save_execution_state_checkpoint()`/`restore_revision()` — the diff itself is
computed by the caller (before the "latest" parameters file is overwritten)
and passed through as an optional `log_message`, so the manifest's own
`details` shape is unchanged and doesn't balloon with full parameter
snapshots. `WorkflowOrchestrator.execute_workflow()` gained a start line
(job_id/job_name/services), a per-step completion line with duration for
all five steps, a pointer line to the per-ligand
`docking_results/<ligand_id>_moldina_output.log` files after `dock`, a full
`traceback.format_exc()` line on failure, and a closing line with final
status + total elapsed time; `call_mcp_tool()` itself now logs exactly one
line per call (success or failure) so every MCP round-trip is covered
without instrumenting each of the five call sites separately.
`save_results_bundle()` logs one line per save attempt (success or
failure/rejected). The `workflow_results.json` clobber was fixed at the
write site in `execute_workflow()`: any existing on-disk file for that
`job_dir` is loaded first, its `results` dict is merged with the new call's
(new wins per step), `services_executed` is recomputed from
`WORKFLOW_STEPS` filtered to whatever now has a result, and a
previously-set non-empty `job_name` survives a call that didn't supply one
— a no-op for a fresh `job_dir`, verified by
`test_fresh_job_dir_is_unaffected_by_merge_logic`. 25 new tests added across
`tests/test_workflow_state_manager.py` and `tests/test_llm_orchestrator.py`;
full suite (`docker compose --profile dev run --rm script-runner python -m
pytest -m "not integration"`) is green at 676 passed / 14 skipped / 1
deselected, no regressions.

### Review Stage R1 — covers Stage 11.1 — DONE (2026-09-12)

Written findings report (`docs/reviews/`) before GUI work starts: is the log
format actually clear/readable end-to-end for a multi-redock session, does
the merge fix have any edge case the tests miss (e.g. a step that partially
wrote `results["results"][step]` before raising). Runs `/code-review` as the
correctness pass and `/simplify` as the reuse/efficiency pass over Stage
11.1's diff, per `development_process_rules.md` §4.

**Result:** Full report at `docs/reviews/stage_11_1_r1.md`. 14 findings
triaged: 9 fixed immediately, 2 deferred with a written trigger (code comment
+ Future Work bullet, both below), 3 accepted as documented risk. Fixes:
`workflow_results.json`'s merge-on-write is now lock-guarded
(`.workflow_results.lock`) and uses `atomic_write_json` instead of a bespoke
unlocked `open(..., 'w')` — closing the exact race-on-clobber the Stage 11.1
fix exists to prevent, just one layer up; `WorkflowStateManager._next_revision()`
now writes its `job.log` line *inside* the manifest's `FileLock` block so
line order can't diverge from revision order under concurrent writers;
`call_mcp_tool()` no longer falls back to a shared `unknown_job/` log
directory when `current_job_id` is unset; 4 pre-existing `call_mcp_tool`
tests that were writing real files outside `tmp_path` (a regression exposed,
not caused, by Stage 11.1's new logging) now pass `output_base=str(tmp_path)`;
`execute_workflow()`'s per-step timing collapsed from a
`step_start_times` dict + two closures down to a local `step_t0` var and one
`_log_step_done()` helper, removing 5 near-identical `append_job_log(...)`
call sites; the parameter-key-diff logic `_format_parameters_diff()` used is
now extracted into `common/param_diff.py::changed_parameter_keys()` so Stage
11.2's planned `compute_changed_params()` can reuse it instead of adding a
third near-duplicate implementation. Full suite green after fixes: 676
passed / 14 skipped / 1 deselected, no regressions.

### Stage 11.2 — GUI session/redock wiring — DONE (2026-09-12)

Reuses the CLI's tested building blocks instead of reimplementing them:
`InteractiveSession`, `WorkflowStateManager`, `compute_rerun_steps` /
`describe_rerun_plan` (`services/llm_orchestrator/rerun_planner.py`),
`REQUIRED_PARAMETERS_BY_STEP` / `CORE_PARAMS` (`workflow_definition.py`).

**Work:**
- Add `compute_changed_params(old, new) -> set[str]` to
  `interactive_session.py` (pure, unit-testable) — the GUI-side equivalent of
  how the CLI tracks `pending_changed_params`.
- `st.session_state.interactive_session` holds one `InteractiveSession`.
- Rework `_handle_run_docking()` (`ui/app.py:147`):
  - No active session → unchanged shape, but now also create a
    `WorkflowStateManager`, `save_parameters_checkpoint(params,
    source="initial_parse")`, `session.activate(...)`, run the full 5-step
    pipeline with `state_manager` passed through.
  - Active session → diff params with `compute_changed_params`; no changes →
    inform the user, do nothing; changes → `save_parameters_checkpoint(...,
    source="interactive_update")`, compute `compute_rerun_steps(...)`,
    preflight `REQUIRED_PARAMETERS_BY_STEP` the way `_execute_partial_rerun`
    does (`nlp_orchestrator.py:358`), show `describe_rerun_plan(steps)`
    behind a **"Confirm redock"** button (mirrors the CLI's `[Y/n]` prompt)
    before running.
- `OrchestratorBridge.start_workflow()` / `_run()`
  (`ui/orchestrator_bridge.py:41`): thread a `state_manager` parameter
  through to `execute_workflow()`.

**Exit criteria:** live check via `docker compose up` — run an initial
docking, change one parameter, redock, confirm only the affected steps
re-execute and `job.log`/`workflow_results.json` both reflect the full
two-run history correctly.

**Result:** Built as scoped, reusing the CLI's tested building blocks rather
than reimplementing them. `interactive_session.py::compute_changed_params(old,
new) -> set[str]` is a thin wrapper over the R1-extracted
`common/param_diff.py::changed_parameter_keys()` — the GUI's one-shot
equivalent of the CLI's incrementally-accumulated `pending_changed_params`,
since the GUI submits the whole form at once rather than one `set ...`
command at a time. `ui/session_state.py::init()` now seeds
`st.session_state.interactive_session` with one `InteractiveSession()`.
`ui/orchestrator_bridge.py::OrchestratorBridge.start_workflow()`/`_run()`
gained a `state_manager` parameter threaded straight through to
`execute_workflow()`. `ui/app.py::_handle_run_docking()` now branches on
`session.has_active_job()`: the no-session path is unchanged in shape but
now also creates a `WorkflowStateManager`, calls
`save_parameters_checkpoint(params, source="initial_parse")`, and
`session.activate(job_id, state_manager)` before starting the bridge; the
active-session path (`_handle_redock_request()`) diffs the submitted params
against `state_manager.load_latest_parameters()`, and — if anything
changed — checkpoints the new params (`source="interactive_update"`),
computes the minimal rerun plan via `rerun_planner.compute_rerun_steps()`
intersected with the job's original `services_executed`, preflights
`REQUIRED_PARAMETERS_BY_STEP` the same way `nlp_orchestrator.py`'s
`_execute_partial_rerun()` does, and stages the plan in
`st.session_state["_pending_rerun"]` rather than running immediately. The
Run Docking/Reset button pair is replaced by a `describe_rerun_plan(...)`
info box plus **Confirm redock** / **Cancel** buttons whenever a plan is
staged — Streamlit has no blocking `input()`, so this two-click pattern
stands in for the CLI's `[Y/n]` prompt; **Confirm redock**
(`_execute_confirmed_redock()`) starts a fresh `OrchestratorBridge` against
the *same* `job_id`/`state_manager`. `render_chat()` now syncs
`session.last_results` from `bridge.get_result()` the moment a job (initial
or redock) finishes — trusting the already-merged dict
`execute_workflow()` returns (per R1 finding #5's recommendation) instead of
re-deriving a second in-memory merge, so a subsequent redock's
`original_services` never goes stale. Verified two ways: 7 new unit tests
(`tests/test_interactive_session.py` for `compute_changed_params`;
2 new cases in `tests/test_ui_orchestrator_bridge.py` for `state_manager`
threading) — full suite green at 683 passed / 14 skipped / 1 deselected,
no regressions (`docker compose --profile dev run --rm script-runner python
-m pytest -m "not integration"`); and a real-data run against the live MCP
stack (`docker compose up`, RCSB protein `6lu7` + ligand `ATP`) exercising
the exact GUI code path end-to-end — initial 5-step run, a `box_size`-only
change correctly diffed to `{'box_size'}`, the rerun plan correctly reduced
to `['dock', 'visualize']`, a second `execute_workflow()` call against the
same `job_id`, and the resulting `workflow_results.json`/`job.log` both
showing all five steps' results merged across the two runs. The actual
Streamlit page was confirmed to load and serve without exception after the
change (`docker compose restart ui`, HTTP 200, clean logs), but was not
click-driven through a real browser session — no browser-automation tooling
(Playwright/chromium-cli) was available in this environment; the manual
test checklist below covers that gap.

### Stage 11.3 — GUI session UX — DONE (2026-09-12)

**Work:**
- **Terminology**: rename GUI-facing *copy* from "Job" to "Session" ("Job
  History" → "Session History", "Job Log" → "Session Log", job labels →
  session labels). Internal names (`job_id`, `job_dir`, `job.log`,
  `workflow_results.json`, `WorkflowStateManager.job_dir`) stay as-is —
  shared with the CLI/orchestrator/tests; display-layer change only.
- **New Session button**: detaches from the *current* job's session linkage
  — clears `interactive_session`, `job_id`, `job_name`, `viewed_job_id`,
  `bridge`, `_job_done`, chat messages — so the next "Run Docking" click
  starts a brand-new `job_dir`/revision history. Keeps parameter widget
  values (so inputs aren't lost) and LLM provider settings untouched.
- **`_reset_session()` change** (`ui/app.py:190`): today it deletes every
  `session_state` key including `settings` (LLM provider/model/API key) —
  stop clearing `settings` for now, implemented as a preserved-keys set
  (`_reset_session(preserve: set[str] = {"settings"})`) rather than an
  inline exclusion, so a future "also clear settings" hard-reset option is a
  one-line change.
- **Load → resume a session**: the sidebar's `Load` button (`ui/app.py:322`)
  reconstructs a `WorkflowStateManager` from the selected job_dir (safe: it
  reads whatever manifest/checkpoints already exist there) and calls
  `session.activate(job_id, state_manager, last_results=...)`, so redocking
  can continue immediately from a session loaded off disk. New capability,
  not a CLI port — the CLI has no "resume an existing job_id" command today.
- **Delete session button**: destructive — gets the same toggle-then-confirm
  pattern already used for rename (`ui/app.py:326-354`): `Delete` reveals a
  warning plus `Confirm delete` / `Cancel`; on confirm, `shutil.rmtree` the
  job_dir, clear the cached job-list, clear `viewed_job_id`/active session
  state if the deleted session was the one in view.
- **Failed-sessions visibility**: `list_failed_jobs(output_base)` in
  `ui/job_history.py` (mirrors `list_completed_jobs()`, filters
  `status == "failed"`, surfaces the first error instead of ligand count).
  `list_completed_jobs()` stays unchanged (pinned by
  `test_excludes_failed_jobs`, feeds "Compare jobs"). A "Failed sessions"
  sidebar section reuses the same Load pattern.
- **Session Log viewer**: `_render_job_log(job_id)` reads
  `OUTPUT_BASE / job_id / "job.log"` fresh every rerun (no caching), rendered
  in an expander via `st.code(...)` (last ~500 lines, full-file
  `st.download_button`), called from all three branches of
  `_render_job_results()` (running/completed/failed).

**Not in scope** (see Future Work): GUI buttons for `undo <revision>` /
`show history` / `save results as <name>`.

**Exit criteria:** live check of every new/changed control (rename copy, New
Session, resume-via-Load, delete-with-confirm, failed-sessions section, log
viewer) in the running GUI.

**Scope additions beyond the above** (found while designing Delete, not in
the original bullet list — see `docs/reviews/` when R2 is written for the
full rationale): while implementing Delete, found that a redock's
`workflow_results.json` only gets rewritten when the run *finishes*, so
mid-redock the on-disk status is stale — a previously-failed job being
silently redocked would still show `status="failed"` and appear deletable
in the sidebar while a background thread is actively writing into that same
directory, so `shutil.rmtree` could race `append_job_log()`/
`atomic_write_json()`'s `mkdir(parents=True, exist_ok=True)` and leave a
"zombie" directory. Fixed proactively (this is exactly the kind of thing
Review Stage R2 is listed above to check for) rather than deferred:
- **Delete is now disabled** for a `job_id` the current browser session's own
  `OrchestratorBridge` is actively running (`is_running()`), with an
  explanatory caption. This only detects the current tab's own bridge, not
  another tab/process on the same job_id — documented as a known residual
  gap rather than silently assumed solved.
- **New: a Stop button + cooperative cancellation**, so a session blocked by
  that guard is never permanently stuck. `WorkflowOrchestrator.execute_workflow()`
  gained an optional `cancel_event: threading.Event` parameter (default
  `None`, zero behavior change for the CLI), checked once before each of the
  5 steps via a small `_maybe_cancel()` closure; a cancelled run persists a
  new `"cancelled"` status (alongside `"completed"`/`"failed"`) with
  `errors` noting "Workflow cancelled by user request", falling through to
  the existing job.log/merge-and-write tail code unchanged so the on-disk
  state is always accurate immediately. `OrchestratorBridge` gained a fresh
  `threading.Event` per `start_workflow()` call plus `request_stop()`/
  `stop_requested()`, and `ui/app.py`'s running-session view gained a
  **Stop** button next to the progress bar. Known, stated limit: a single
  MCP call already in flight (capped at its own 300s timeout,
  `common/mcp_client.py:20`) can't be interrupted mid-request — cancellation
  only prevents the *next* step from starting, so worst-case latency to
  actually stop is bounded (not instant, never unbounded).
- **Failed Sessions gets full Rename + Delete**, not just Load (the user's
  explicit choice over this bullet list's literal "reuses the Load
  pattern") — `list_failed_jobs()` now covers both `"failed"` and
  `"cancelled"` statuses, sharing one `_render_session_row()` helper with
  Session History (Compare's checkbox column is the only thing that's
  Session-History-only).

**Result:** Built as scoped, plus the three additions above. Terminology:
every user-facing "Job"/"job" string in `ui/app.py` and `docs/GUI_GUIDE.md`
reworded to "Session"/"session" (headers, button/tab labels, chat/status
messages, captions) — internal identifiers (`job_id`, `job_dir`, `job.log`,
`_render_job_*`/`_job_label`/`list_completed_jobs`/`rename_job` names, all
`job_*` widget keys) untouched, confirmed by a full re-grep after the
rename pass. `ui/session_state.py` gained `start_new_session()` (detaches
`interactive_session`/`job_id`/`viewed_job_id`/`bridge`/`_job_done`/chat
while preserving parameter widgets and `settings`, sharing one
`_GREETING_MESSAGE` constant with `init()`), used by both the new **New
Session** button and by deleting the session currently active/in view.
`ui/app.py::_reset_session()` takes a `preserve` set (default
`{"settings"}`) instead of wiping every key. The parameters panel's button
row is now 3 columns (Run Docking / New Session / Reset), each with a
`help=` string distinguishing "keep params, detach" from "clear
everything". `_render_job_history()`'s **Load** button now also calls
`_resume_session()`: reconstructs a `WorkflowStateManager` against the
existing `job_dir` and `session.activate(job_id, state_manager,
last_results=...)`, so a session picked up after a browser refresh (which
resets Streamlit's session state entirely, confirmed live) can be redocked
immediately instead of only viewed. `ui/job_history.py` gained a shared
`_scan_jobs(output_base, statuses, extra_fields)` helper so
`list_completed_jobs()` (unchanged public shape, confirmed by its existing
tests staying green untouched) and the new `list_failed_jobs()` don't
duplicate the glob/parse/filter loop. `_render_session_row()` in
`ui/app.py` renders Load/Rename/Delete identically for both Session History
and Failed Sessions rows; Delete reuses the exact toggle-then-confirm
pattern already used for Rename. `_render_job_log()` (Session Log viewer)
reads `job.log` fresh every rerun into an `st.expander` (last 500 lines +
full-file download button), called from the running branch, both
"completed" branches, and once from inside `_render_workflow_failure()`
(covering both "failed"/"cancelled" branches in one place). Verified: 21
new unit tests (`tests/test_job_history.py::TestListFailedJobs` — 9 cases;
`tests/test_llm_orchestrator.py::TestWorkflowCancellation` — 4 cases;
`tests/test_ui_orchestrator_bridge.py` — 4 new cases for
`request_stop()`/`stop_requested()`/`cancel_event` threading/a fresh event
per run) — full suite green at 701 passed / 14 skipped / 1 deselected, no
regressions (`docker compose --profile dev run --rm script-runner python -m
pytest -m "not integration"`); and a real-data run against the live MCP
stack confirming a `cancel_event` set ~1s into a real 5-step run against
`6lu7`/`ATP` actually stopped the workflow before `dock`/`visualize` ran,
persisted `status="cancelled"` to both `workflow_results.json` and
`job.log`, and correctly surfaced via `list_failed_jobs()` (not
`list_completed_jobs()`) with `first_error="Workflow cancelled by user
request"`. As with Stage 11.2, the Streamlit page was confirmed to load and
serve without exception after the change (`docker compose restart ui`,
HTTP 200, clean logs) but not click-driven through a real browser — no
Playwright/chromium-cli was available in this environment; the manual test
checklist below covers that gap and should be run before/instead of relying
solely on this account.

**Manual test checklist** (`docker compose up -d`, http://localhost:3000):
1. Run a session to completion; click **New Session** — parameters stay
   filled, chat resets to the greeting, Session History still lists the
   finished session.
2. Refresh the browser, click **Load** on that session — results show
   immediately, and changing a parameter + Run Docking now shows **Confirm
   redock** instead of starting a brand-new session.
3. Start a session, click **Stop** mid-run — it settles as cancelled
   (typically within seconds, bounded by ~5 min worst case) and appears
   under **Failed Sessions** with "Workflow cancelled by user request".
4. In Session History and Failed Sessions: Rename and Delete both work
   (toggle → confirm/cancel); Delete is disabled with an explanatory
   caption for a job_id currently running in this same browser tab.
5. Expand **Session Log** in the results panel while a session is running,
   completed, and failed/cancelled — recent lines show, download produces
   the full file.
6. Skim the sidebar/results panel/tab labels for any leftover "Job" copy.

### Review Stage R2 — covers Stages 11.2–11.3 — DONE (2026-09-13)

The GUI is the first externally-facing surface this phase changes. Written
findings report before calling the phase done: does the redock confirm flow
ever let a stale rerun plan execute against changed params (a Streamlit
rerun timing risk), does Delete ever race with an in-progress bridge on the
same job_id, is destructive-action confirmation actually two real clicks
apart. Runs `/code-review` and `/simplify` per `development_process_rules.md`
§4.

**Result:** Full findings report at `docs/reviews/stage_11_2_11_3_r2.md`. All
three of the risks this stage's own entry named turned out to be real,
reachable bugs, not "confirmed fine" — a first read of the existing guards
(Delete's `running_here` check, the two-click toggle-then-confirm pattern)
would have suggested otherwise:
- **New Session/Reset/sidebar Load could orphan a still-running bridge** and
  desync `job_id` from the job it was actually running, silently defeating
  Delete's own running-job guard and reopening the exact "zombie directory"
  race Stage 11.3 said it had closed. Fixed via a new
  `_active_bridge_job_id()` helper (`ui/app.py`) used to disable all three
  actions while genuinely running.
- **A staged redock plan survived a sidebar Load of a different session**
  and, if confirmed afterward, executed the old session's steps/params
  against the newly-loaded job_id/state_manager — this is exactly the
  "stale rerun plan" risk named above. Fixed by tagging `_pending_rerun`
  with the job_id it was computed for and validating that tag before
  executing, plus clearing it on Load as defense in depth.
- **`rename_job()` (pre-existing code) had no lock/atomicity** on the same
  `workflow_results.json` the orchestrator's own redock-merge write
  protects with `FileLock`/`atomic_write_json` (R1 finding #1) — a hazard
  that only became live once Stage 11.2 introduced a second concurrent
  writer to that file. Fixed by having `rename_job()` share the same lock.

Two more correctness bugs were found and fixed (`render_chat()`'s "failed"
branch appending no chat message; the live-bridge error path skipping the
Session Log viewer), plus a `/simplify` pass across
reuse/simplification/efficiency/altitude yielding 10 findings — 5 fixed
(including extracting `rerun_planner.missing_required_params()`, shared by
the CLI and GUI's redock preflight, and consolidating `_render_job_results()`'s
duplicated completed/failed dispatch), 1 deferred with a trigger comment +
Future Work bullet (the `execute_workflow()` cancellation-guard duplication),
4 accepted as documented risk. Full suite green after fixes: 708 passed / 14
skipped / 1 deselected (`docker compose --profile dev run --rm script-runner
python -m pytest -m "not integration"`), up from 701 before this review's
fixes (+7 new tests: `tests/test_rerun_planner.py` for
`missing_required_params`, `tests/test_job_history.py` for `rename_job`'s new
locking). The `ui` container was restarted and confirmed to come up clean
(HTTP 200, no exceptions in logs) after the changes; the interactive
guard/redock-mismatch behavior itself was verified by code inspection against
the now-unit-tested primitives it's built on, not click-driven through a real
browser — no Playwright/chromium-cli was available in this environment, the
same stated limitation Stage 11.2/11.3 recorded. See
`docs/reviews/stage_11_2_11_3_r2.md` for the full report, including the
exception-handling pass (no band-aid catches found) and the Conventions
pass (no `CLAUDE.md` exists in this repo to check against).

### Stage 11.4 — Docs + Tier-3 final review — DONE (2026-09-14)

**Work:**
- `docs/LLM_ORCHESTRATION.md` output tree (`:554`): add `job.log`, note
  `workflow_results.json` now accumulates across redocks.
- **Version label**: add a minimal `VERSION` file (repo root, content `2.0`)
  — the project's first version marker. Kept intentionally minimal (a plain
  file, no semver tooling/CI gate) since nothing in the repo consumes a
  version today.
- Tier-3 review: re-verify R1 and R2's findings still hold against the
  finished phase, confirm the whole flow end-to-end (fresh session → redock
  → resume from sidebar → delete), not stage-by-stage in isolation.

**Result:** `docs/LLM_ORCHESTRATION.md`'s output tree and
`workflow_results.json`/`job.log` sections (`:554`–`:641`) already documented
`job.log` and the merge-across-redocks behavior — both were added in Stage
11.1/11.3's own "docs in the same pass" work, confirmed by `git log` against
that file (last touched by `e599df3`, Stage 11.1's commit) and a full re-read
against the current code; no further doc changes were needed there.
`docs/GUI_GUIDE.md` was checked the same way and already covers every Stage
11.2/11.3 control (redock confirm flow, New Session/Reset, Load-to-resume,
Delete with confirm, Failed Sessions, Stop/cancellation, Session Log). Added
`VERSION` (repo root, content `2.0`) as scoped.

Tier-3 review re-verified, by direct code inspection against the current
tree (not just re-reading the reports), that every R1/R2 fix is still present
and every deferred finding's trigger condition still hasn't occurred:
`orchestrator.py`'s `workflow_results.json` merge still uses
`FileLock(".workflow_results.lock")` + `atomic_write_json` (R1 #1); its
`NOTE (R1, Stage 11.1 review...)` trigger comment on the merge's staleness
gap (R1 #2) is intact, and every caller still reaches `execute_workflow()`
via `compute_rerun_steps()`; `nlp_orchestrator.py`'s trigger comment for the
CLI's in-memory merge duplicating the on-disk one (R1 #5) is intact and
untouched; `ui/app.py::_active_bridge_job_id()` still gates New
Session/Reset/every sidebar Load (R2 #1); `_pending_rerun` is still tagged
with the job_id it was computed for and validated before a confirmed redock
executes, with `_resume_session()` still clearing it defensively (R2 #2);
`ui/job_history.py::rename_job()` still acquires the same
`.workflow_results.lock` and uses `atomic_write_json` (R2 #3); the
`_maybe_cancel()` cancellation guard is still pasted onto exactly 5 step
conditions in `execute_workflow()` — the deferred R2 #10 finding's trigger
(a 6th workflow step) has not occurred, and its trigger comment is intact.
Full suite green: `pytest -m "not integration"` → 708 passed / 14 skipped / 1
deselected (`docker compose --profile dev run --rm script-runner`), matching
R2's post-fix count exactly, confirming no regression since. End-to-end flow
verified live against the real MCP stack (`docker compose up`, RCSB protein
`6lu7` + ligand `ATP`) via a script exercising the exact functions
`ui/app.py` calls (`WorkflowOrchestrator.execute_workflow`,
`WorkflowStateManager`, `compute_changed_params`, `compute_rerun_steps`,
`missing_required_params`) rather than the functions being reimplemented for
the test: fresh session (5-step run, `status="completed"`) → redock after a
`box_size`-only change (correctly diffed to `{'box_size'}`, reduced to
`['dock', 'visualize']`, merged `services_executed` on disk still covers all
5 original steps) → resume (`WorkflowStateManager` reconstructed fresh from
the job_dir, as `_resume_session()` does, correctly reads back the redocked
`box_size` and the parameter-diff line in `job.log`) → delete
(`shutil.rmtree(job_dir)`, as the GUI's Delete handler does, cleanly removes
the directory). As in Stage 11.2/11.3/R2, this was not click-driven through
a real browser — no Playwright/chromium-cli was available in this
environment (checked again for this stage; still absent) — but the `ui`
container was restarted and confirmed to come up clean (HTTP 200, no
exceptions in `docker compose logs ui`) after the `VERSION` file addition.
The manual test checklist in Stage 11.3's entry above remains the
recommended real-browser pass before treating Phase 11 as fully closed.

---

## Changelog (Phase 11 — unplanned fixes found during development)

*(Appended to as real bugs/gaps are found outside a planned stage, per
`development_process_rules.md` §2.)*

- **GUI chat forgot prior parameters on a follow-up message (2026-09-14).**
  Trigger: user reported that after "Download 6lu7 and dock ATP with
  center 10 20 30 box 25 30 35" parsed correctly, a follow-up in the same
  chat ("can you add one atp ligand?") replaced `ligand_ids` with just
  `["ATP"]` instead of `["ATP", "ATP"]`, and reported `protein_id`/
  `center`/`box_size` as newly "Still needed" even though they were
  already collected. Root cause: `ui/app.py::_on_chat_submit()` called
  `parse_workflow_with_llm()` fresh on every message with no prior
  context, and `WorkflowParser.validate_workflow()` fully replaces
  `parsed_workflow` each call, so `missing_required` was computed against
  the isolated new turn only. Fix: added
  `parse_followup_with_llm()` (`services/llm_orchestrator/workflow_llm_parser.py`)
  which is given the current parameters/services as context and returns
  only what the new message adds or changes — for `ligand_ids` it
  interprets add/replace/remove intent against the current list and
  returns the full resulting array. `_on_chat_submit()` now merges that
  delta onto `st.session_state.parser.parsed_workflow` (already a
  persistent object across chat turns) instead of replacing it wholesale.
  Files touched: `services/llm_orchestrator/workflow_llm_parser.py`,
  `services/llm_orchestrator/__init__.py`, `ui/app.py`. Verified: 4 new
  cases in `tests/test_llm_orchestrator.py` (ligand accumulation, field
  preservation, visualization-keyword fallback on follow-ups, an
  end-to-end merge check); full suite green (654 passed / 73 skipped at
  the time); manually confirmed against the exact reported repro via the
  live `mcp-ui` container.
- **Loading a session left the "Current parameters" panel empty, with no
  indicator of which session was active (2026-09-14).** Trigger: user
  reported that after clicking **Load** on a session in Session History,
  the Input & Parameters panel showed nothing, as if no parameters had
  ever been set. Root cause: `_resume_session()` (`ui/app.py`) only ever
  set `job_id`/`job_name`/`viewed_job_id` and activated
  `interactive_session` — it never touched `st.session_state.params` or
  the `param_*` widget keys, which `_render_params_summary()` and every
  input widget read from; `apply_parsed_params()` (the only code path
  that populates both) was never called on Load. Separately, there was no
  UI element showing which session (name + id) was currently loaded.
  Fix: `_resume_session()` now calls
  `state_manager.load_latest_parameters()` and applies it via a new
  `load_session_params()` helper (`ui/session_state.py`, resets then
  reuses `apply_parsed_params()`'s widget-sync mapping) and seeds
  `parser.parsed_workflow` so a chat follow-up right after a Load merges
  correctly; `render_chat()` now shows `Session: **name** (`id`)` above
  the "Chat" subheader (reusing the existing `_job_label()` helper)
  whenever a session is active. Files touched: `ui/app.py`,
  `ui/session_state.py`. Verified: full suite green (654 passed / 73
  skipped); manually confirmed via the live `mcp-ui` container (Load
  shows both the session indicator and the restored parameters).
- **Editing a parameter without redocking had nowhere to persist, so it
  was silently lost when switching sessions and back (2026-09-14).**
  Trigger: user reported that after loading a session and changing the
  docking box size (without clicking Run Docking), loading a different
  session and loading back discarded the edit. Root cause: the box/center
  text inputs (`_render_docking_box()`) have no `on_change` callback
  (unlike `param_protein_id`/`param_ligand_ids_text`), so an edit only
  ever lived in the raw widget keys; the only two places that ever
  persist parameters to disk (`save_parameters_checkpoint()`, in
  `_handle_run_docking()` and `_handle_redock_request()`) both require
  clicking **Run Docking**, and `_resume_session()` always repopulates
  widget keys from the last real checkpoint, discarding anything typed
  but never checkpointed. Auto-saving into the existing checkpoint on
  every edit was considered and rejected: `save_parameters_checkpoint()`
  creates a new immutable revision + `job.log` line every call (not meant
  to fire per keystroke), and `_handle_redock_request()`'s diff
  specifically compares the live form against the last checkpoint to
  decide which steps need rerunning — pre-saving edits there would make
  that diff always come back empty. Fix (explicit control, chosen over
  silent auto-save-on-switch after discussion of the tradeoff): added a
  non-revisioned `save_draft_parameters()`/`load_draft_parameters()`/
  `clear_draft_parameters()` slot on `WorkflowStateManager`
  (`draft_parameters.json`, no manifest revision, no `job.log` entry) and
  a **Save Session** button (`_handle_save_session()`, next to Run
  Docking/New Session/Reset) that writes the current form into it without
  running/redocking anything; `_resume_session()` prefers the draft over
  the real checkpoint when present; the draft is cleared once a real
  checkpoint is saved (`_handle_run_docking()`'s initial save,
  `_handle_redock_request()`'s interactive update), so it never lingers
  stale. Accepted tradeoff: an edit made and then switched away from
  *without* clicking Save Session is still lost. Files touched:
  `services/llm_orchestrator/workflow_state_manager.py`, `ui/app.py`.
  Verified: 6 new cases in `tests/test_workflow_state_manager.py`
  (round-trip, overwrite-in-place, clear, no-op clear, and — the key
  property — that the draft never bumps `get_current_revision()` or
  appears in `list_revisions()`); full suite green (660 passed / 73
  skipped); manually confirmed via the live `mcp-ui` container (edit →
  Save Session → switch away → switch back retains the edit; a
  subsequent Run Docking still correctly diffs and redocks).

---

## Future Work

- **`workflow_results.json` merge has no staleness check for a non-standard
  partial-step call** (R1 finding #2, `docs/reviews/stage_11_1_r1.md`;
  trigger comment at `services/llm_orchestrator/orchestrator.py`, merge
  block in `execute_workflow()`) — deferred because every caller today
  reaches `execute_workflow()` via `rerun_planner.compute_rerun_steps()`,
  which always includes every downstream step when an upstream one reruns.
  Revisit if a caller ever invokes `execute_workflow()` with a services list
  computed by something other than `compute_rerun_steps()`.
- **`nlp_orchestrator.py::_execute_partial_rerun()`'s in-memory results merge
  duplicates (and could diverge from) `execute_workflow()`'s on-disk merge**
  (R1 finding #5, `docs/reviews/stage_11_1_r1.md`; trigger comment at
  `nlp_orchestrator.py`, `_execute_partial_rerun()`'s merge site) — deferred
  because reconciling it means changing the CLI's tested rerun path, out of
  scope for a backend-only stage. Revisit if the two are ever observed to
  disagree in practice, or the next time this function is touched for an
  unrelated reason.
- **Cross-container MCP microservice log aggregation into `job.log`** (Stage
  11.1's deferred item) — would need every service importing a shared writer
  and coordinating cross-container concurrent appends on the shared volume;
  the per-ligand docking logs already cover the failure modes actually seen.
- **Server/Multi-Machine Deployment Security Hardening — remaining items**
  (carried from the old `dev_plan.md`, started 2026-08-01; see
  `CHANGELOG.md` for what's already shipped): once shared API-key auth
  exists, revisit whether `docker-compose.yml` ports can be un-bound from
  `127.0.0.1` with TLS added via a reverse proxy. (~~Non-root `appuser` for
  `pymol_visualizer`/`pymol_interactive`~~: moot since Stage 18.1 removed
  both; struck in Stage 19.1. Every remaining image runs as `appuser`.)
- **`execute_workflow()`'s cancellation guard (`"<step>" in services and not
  _maybe_cancel()`) is pasted identically onto all 5 step conditions** (R2
  finding #10, `docs/reviews/stage_11_2_11_3_r2.md`; trigger comment at
  `services/llm_orchestrator/orchestrator.py`, just above the
  `_maybe_cancel()` definition) — deferred because a proper fix means
  restructuring the whole method into a step-list-driven loop, a materially
  bigger change than a review pass should make. Revisit when a 6th workflow
  step is added (the highest-risk moment: a copy-pasted step guard could
  silently omit the cancellation check) or next time this method is
  restructured for an unrelated reason.
- **A model name typed into Settings → Download a model needs Enter before
  Download** (found by the owner during Stage 18.3's manual check,
  2026-10-27; trigger comment at `ui_nice/settings_dialog.py`,
  `_on_download`). Quasar commits a typed name to the select only on Enter,
  and the click on **Download** blurs the box and drops the text. A
  workaround that kept the text from the select's `input-value` events
  passed the GUI tests and a headless Chromium check against the live GUI,
  but changed nothing in the owner's browser, so it was removed. Documented in
  `docs/GUI_GUIDE.md` and the README. A likely proper fix is a plain
  `ui.input` for the name, which syncs on every keystroke, with the
  recommended models as buttons or autocomplete beside it, instead of a
  `new-value-mode` select. The fix must be reproduced in the owner's browser
  first, not only headless. Revisit at the next Settings-dialog stage, or
  sooner if users report it.
- **A model download's Cancel waits for Ollama's next stream line → if a
  Cancel is seen to hang** (Review Stage R5, Deferred #1,
  `docs/reviews/stage_18_r5.md`; trigger comment in
  `services/llm_orchestrator/llm_adapters.py::pull_ollama_model`). While
  Ollama sends nothing (verifying a multi-GB layer, a stalled connection) the
  Cancel waits up to the 600 s read timeout, and the GUI's one-download lock
  stays held. *Fix:* let the cancelling thread close the response.
  *Recommendation:* leave it; Ollama sends status lines throughout a normal
  pull.
- ~~**GUI Framework Alternative to Streamlit**~~ — decided 2026-10-05:
  NiceGUI, scheduled as **Phase 16** (Part 9 below), which also covers the
  multi-monitor layout complaint that triggered this item.

---

## Part 5 — Phase 12: Chat-Driven Docking Box Auto-Fill from Protein Geometry

> Full context, critical findings, and per-stage work detail live in the
> approved plan this phase was drafted from
> (`C:\Users\radek\.claude\plans\can-you-analyze-the-modular-lollipop.md`);
> summarized here per this file's own "the plan file is the source of truth"
> convention. Follows `workplan_creation_guide.md`'s structure.

**Context:** Setting the docking box today requires either typing six
numbers by hand or using the 3Dmol.js box picker (click-to-set-center +
size sliders) — both require the user to already know/guess reasonable
coordinates. This phase adds two chat-invocable commands, usable from both
the GUI chat and the CLI's `--interactive` session: "set up box center as
protein center" (sets `center` to the protein's bounding-box midpoint) and
"look across all protein" (sets `box_size` to the protein's bounding-box
extent per axis, +10% padding, guaranteeing full coverage).

**Decisions already made** (2026-09-14): scope covers both GUI and CLI
chat surfaces (the intent-detection layer is already shared code); the
protein must already be loaded/prepared when the command is issued — no
new auto-fetch-on-demand plumbing; "protein center" means the geometric
bounding-box midpoint, not the atom centroid, since only the bounding-box
definition guarantees the paired box actually covers the whole structure;
the bounding box is computed from `ATOM` records only; detection is
deterministic/regex-based, never LLM-guessed (matching this codebase's
existing "never invent center/box_size" rule).

**Critical findings** (full detail in the plan file): (1) a near-identical
geometry computation already exists in `pymol_interactive` but on a path
this project deliberately moved off of (3Dmol.js replaced PyMOL) — a new
self-contained Python PDB parser is built instead, not a `pymol_interactive`
dependency; (2) the CLI's existing `_deterministic_intent()` catch-all for
`set`/`use`/`change`/... would misclassify both example phrases as
`update_parameters` unless the new check runs before it; (3)
`docs/DOCKING_PARAMETERS.md`'s existing "don't dock the entire protein"
guidance is superseded by this being the user's explicit request (documented
as a performance tradeoff, not blocked); (4) GUI and CLI chat are two
independent pipelines — the regex detector is written once and wired into
each surface's own existing conventions rather than forced into one shared
code path; (5) no schema changes needed, `validate_coordinates()` already
accepts any 3-number list.

**Module interchange contracts:** no new shared-volume file — this phase
only reads the existing `prepared/<protein_id>_prepared.pdb` output already
produced by `protein_preparer` and already consumed by the box picker/
results viewer.

### Stage 12.1 — Shared geometry core — DONE (2026-09-14)

**Result:** Built as scoped. `common/pdb_geometry.py` is a new, small,
dependency-free module (matches the style of the existing
`common/param_diff.py`): `parse_atom_coordinates(pdb_text)` extracts (x, y,
z) from `ATOM` records only via fixed-column PDB parsing (columns
31-38/39-46/47-54), skipping any line that doesn't parse rather than
raising (real-world PDB files routinely carry non-conforming lines);
`compute_protein_center_and_box(pdb_text, padding_fraction=0.10)` returns
`(center, box_size)` — `center` is the bounding box's geometric midpoint
per axis (`(min+max)/2`), `box_size` is the extent per axis expanded by
`padding_fraction`, both rounded to 3 decimals; raises `ValueError` on zero
`ATOM` records (empty/ligand-only/malformed input). New fixture
`tests/fixtures/mini_protein.pdb` (4 `ATOM` records at hand-computable
coordinates plus 1 `HETATM` well outside their bounding box) backs 7 new
tests in `tests/test_pdb_geometry.py`: coordinate parsing with `HETATM`
excluded, unparseable-line tolerance, default/custom/zero padding, and the
empty-input `ValueError` (both a genuinely empty structure and a
`HETATM`-only one). Full suite green: 725 passed / 14 skipped / 1
deselected (`docker compose --profile dev run --rm script-runner python -m
pytest -m "not integration"`), no regressions. Real-data check: ran
`compute_protein_center_and_box()` against the real, previously-cached
`cache/6LU7.pdb` (SARS-CoV-2 main protease, 2387 `ATOM` records) inside the
`script-runner` container — `center=[-25.544, 12.854, 58.25]`,
`box_size=[55.736, 71.983, 65.124]`, plausible for a ~300-residue protein
and a visibly large "whole protein" box, consistent with
`docs/DOCKING_PARAMETERS.md`'s existing note that dock-the-entire-protein
boxes are large/slow. Docs update deferred to Stage 12.2 by design — this
stage has no user-facing surface yet (nothing calls the new module from
chat until Stage 12.2's wiring), so there is no doc content to add here;
noted explicitly rather than silently skipped.

### Stage 12.2 — Chat detection + GUI wiring — DONE (2026-09-14)

**Result:** Built as scoped. `detect_protein_geometry_command(text)`
(`services/llm_orchestrator/workflow_llm_parser.py`) is a pure-regex
detector (`_PROTEIN_CENTER_RE`, `_WHOLE_PROTEIN_BOX_RE`) returning
`"center"`, `"box_size"`, or `None` — no LLM call, matching this
codebase's existing "never guess center/box_size" rule.
`resolve_prepared_protein_pdb_path(last_results)`
(`services/llm_orchestrator/interactive_session.py`) is a small, defensive
dict-walk (`results.prepare_protein.prepared_proteins[0].pdb_path`, `None`
on any missing step) shared by both the GUI (this stage) and the CLI
(Stage 12.3). `ui/app.py::_on_chat_submit()` now checks
`detect_protein_geometry_command()` before the existing LLM-parsing block;
a match calls new `_handle_protein_geometry_command(target)`, which
resolves a receptor PDB via new `_resolve_prepared_protein_pdb_path()`
(prefers the box picker's already-loaded receptor, falls back to the
active session's last `prepare_protein` result, both translated through
the existing `_resolve_container_path()`), reads it, calls
`compute_protein_center_and_box()`, and applies the result via the
existing `apply_parsed_params()` — reusing the exact sync point the box
picker and LLM-extracted path already use, so no new persistence/redock
logic was needed; the value lands in the manual `param_center_x/y/z`/
`param_box_x/y/z` fields and the existing Stage 11.2 redock-confirm flow
picks it up unchanged. A missing/not-yet-loaded protein gets a clear "load
a protein first" chat reply instead of an error.

Tests: 8 new regex cases (`tests/test_session_intents.py` — 9 positive
"center" phrasings, 9 positive "box_size" phrasings, 10 negative cases
guarding against Critical Finding #2's collision risk, plus a test
documenting that `_deterministic_intent()`/`classify_session_intent()`
don't call the new detector yet — that's Stage 12.3) and 6 new cases for
`resolve_prepared_protein_pdb_path()` (`tests/test_interactive_session.py`
— `None` input, empty dict, missing step, empty list, missing key, happy
path). Full suite green: 761 passed / 14 skipped / 1 deselected (`docker
compose --profile dev run --rm script-runner python -m pytest -m "not
integration"`), up from 725 at Stage 12.1, no regressions.

Real-data check (`docker compose --profile dev run --rm script-runner`):
ran the actual `WorkflowOrchestrator.execute_workflow(["get_input_files",
"prepare_protein"])` against the live MCP stack for real protein `6lu7`,
then `resolve_prepared_protein_pdb_path()` → read the real prepared PDB →
`compute_protein_center_and_box()` → `center=[-25.544, 12.854, 58.25]`,
`box_size=[55.736, 71.983, 65.124]` (matches Stage 12.1's raw-cache-file
check, confirming preparation doesn't move the protein's heavy-atom
coordinates) — and confirmed both example chat phrases detect correctly
end-to-end. Scratch job directory removed after the check. `ui` container
restarted clean (HTTP 200, no exceptions in `docker compose logs ui`); as
with prior GUI-touching stages, not click-driven through a real browser —
no Playwright/chromium-cli available in this environment — the manual
test checklist below covers that gap.

**Finding surfaced for Stage 12.3:** verifying this against `script-runner`
(the same container `nlp_orchestrator.py` runs in) required manually
translating the `pdb_path` MCP services return (`/app/orchestrator_output/
...`, the *service's own* mount point) to `script-runner`'s own mount
(`/workspace/orchestrator_output/...`) — the same "shared volume, different
mount path per container" constraint `ui/app.py::_resolve_container_path()`
already exists to handle for the GUI. The CLI has no equivalent helper
today because nothing previously needed to `open()` a cross-container
result file directly from the orchestrator process (paths were only ever
forwarded to the *next* MCP call, never read locally). **Stage 12.3 must
add one** (e.g. a small `_resolve_local_container_path()` next to
`_handle_set_protein_geometry()` in `nlp_orchestrator.py`, translating
`/app/orchestrator_output` → the orchestrator's own `output_base`) — not
originally called out in this stage's plan, added here as a concrete,
now-known requirement rather than left for Stage 12.3 to rediscover.

**Manual test checklist** (`docker compose up -d`, http://localhost:3000):
1. Without loading a protein, type "look across all protein" in chat —
   expect "I don't have a protein loaded yet..." with no error.
2. Set a protein ID and click **Run Docking** (or use **Load receptor for
   box picking**); once a receptor exists, type "set up box center as
   protein center" — the **Center X/Y/Z** fields update to the computed
   midpoint and a confirmation appears in chat.
3. Type "look across all protein" — the **Box X/Y/Z** fields update to the
   bounding-box extent +10% and a confirmation appears in chat.
4. Click **Run Docking** again with an active session — the existing
   redock-confirm flow triggers exactly as it would for a manually-typed
   box change (only `dock`/`visualize` planned for rerun).

### Stage 12.3 — CLI wiring — DONE (2026-09-14)

**Result:** Built as scoped, plus the path-translation addition Stage
12.2 flagged. `_deterministic_intent()`
(`services/llm_orchestrator/workflow_llm_parser.py`) now calls
`detect_protein_geometry_command()` immediately after the existing
`use_pymol_box` check and before the generic `update_parameters` prefix
match, returning `{"intent": "set_protein_geometry", "name": "center"|"box_size"}`
— placement verified necessary and correct: without it, "set up box
center as protein center" would be swallowed by the `^(change|set|use|
update|switch)\s+` catch-all (Critical Finding #2), confirmed by a new
regression-guard test. `"set_protein_geometry"` added to `_SESSION_INTENTS`.

New shared `common/path_utils.py::from_container_path(path, local_root,
container_root="/app/orchestrator_output")` — the reverse of
`to_container_path()` — remaps an MCP service's own container-mount path
(e.g. `/app/orchestrator_output/job_x/...`, what `prepare_protein`
results actually contain) back to *this* process's local mount of the
same shared volume. `ui/app.py::_resolve_container_path()` refactored to
delegate to it (pure refactor, same behavior, confirmed by the full
existing GUI real-data flow still working); `nlp_orchestrator.py` is the
first CLI-side caller, since nothing previously needed to `open()` a
cross-container result file directly from the orchestrator process
(paths were only ever forwarded to the *next* MCP call).

`nlp_orchestrator.py`: the persistence tail of `_handle_update_parameters()`
(checkpoint save, changed-keys diff, `docking_box.json` sync) extracted
into `_persist_parameter_updates(updates, session) -> Set[str]`, reused
unchanged by `_handle_update_parameters()` (confirmed a pure refactor —
its existing tests pass untouched) and by new
`_handle_set_protein_geometry(target, session, orchestrator) -> Set[str]`:
resolves the prepared PDB path via `resolve_prepared_protein_pdb_path()`,
translates it via `from_container_path(raw_path, orchestrator.output_base)`,
reads it, computes via `compute_protein_center_and_box()`, and persists
through the shared helper — an informational no-op (not a chain-halting
failure) when no protein is prepared yet or the file is gone. New
`set_protein_geometry` branch in `_dispatch_intent()` mirrors
`update_parameters`'s `pending_changed_params`/rerun-hint handling.
`_print_interactive_help()` lists both example commands.

Tests: 2 new cases for `from_container_path()`'s default/custom
`container_root`, unchanged-path passthrough, backslash normalization, and
a round-trip proof with `to_container_path()`
(`tests/test_common_file_and_path_utils.py`); the Stage 12.2 test
documenting "not wired yet" replaced with one confirming both phrases now
classify as `set_protein_geometry` with the right `name`, plus a
regression guard that an ordinary `set center to 10,20,30` still
classifies as `update_parameters` (`tests/test_session_intents.py`); 4 new
cases for `_handle_set_protein_geometry()` — no prepared protein, center
computed correctly from a real fixture PDB (via the container-path
translation), box_size computed correctly, and the prepared file missing
from disk (`tests/test_nlp_orchestrator.py`). Full suite green: 771
passed / 14 skipped / 1 deselected (`docker compose --profile dev run
--rm script-runner python -m pytest -m "not integration"`), up from 764
before this stage, no regressions.

Real-data check (`docker compose --profile dev run --rm script-runner`):
ran a real `WorkflowOrchestrator.execute_workflow(["get_input_files",
"prepare_protein"])` for `6lu7` against the live MCP stack, then drove
both commands through the actual production call chain —
`classify_session_intent()` (confirmed `set_protein_geometry` for both,
zero LLM calls) → `_dispatch_intent()` → `_handle_set_protein_geometry()`
— against a real `InteractiveSession`/`WorkflowStateManager`: `center`
computed as `[-25.544, 12.854, 58.25]`, `box_size` as `[55.736, 71.983,
65.124]` (matching Stages 12.1/12.2's numbers exactly), each persisted as
its own checkpoint revision (2 and 3), `pending_changed_params` correctly
set to `{'center', 'box_size'}`. Also confirmed command-chaining:
`split_command_sequence("change ligand to HEM and look across all
protein")` correctly splits into two segments, no chaining-specific code
needed. Scratch job directory removed after the check.

**Docs updated:** `docs/LLM_ORCHESTRATION.md`'s intent table gained the
`set_protein_geometry` row plus a new "Set protein geometry (Phase 12)"
subsection (mirroring "Update parameters"'s style) explaining the
deterministic-only classification and the shared persistence path;
`docs/GUI_GUIDE.md`/`docs/DOCKING_PARAMETERS.md` (already updated in
Stage 12.2) already correctly described this as "GUI and CLI
`--interactive` both" — no change needed there, confirmed by re-reading
both against the finished CLI behavior.

### Review Stage R1 — covers Stages 12.1–12.3 — DONE (2026-09-14)

**Result:** Full findings report at `docs/reviews/stage_12_r1.md`. 9
findings triaged: 5 fixed immediately, 2 deferred with a written trigger,
2 accepted as documented risk (one an explicit "considered, declined").
Both `/code-review` correctness findings turned out to be real, reachable
bugs, not "confirmed fine":
- **`_resolve_prepared_protein_pdb_path()` could silently compute geometry
  from a stale, unrelated protein** — the box picker's `_box_picker_receptor_pdb`
  was preferred over the active session's own result and nothing cleared it
  when a different protein/session started. Fixed via new
  `ui/session_state.py::clear_box_picker_state()`, called from
  `start_new_session()` and `_handle_run_docking()`'s fresh-job branch.
- **`_WHOLE_PROTEIN_BOX_RE` could swap a targeted box-resize request for a
  full blind-docking box** — verified `"cover the whole protein pocket"`
  matched and would have silently triggered blind docking. Fixed by
  anchoring all three alternatives to end-of-string (`[\s.!?]*$`, allowing
  only a trailing "box"), verified against the full positive table plus 4
  new adversarial negative cases.

`/simplify`'s 4 parallel angle-agents (reuse/simplification/efficiency/
altitude) found: the box picker's own `prepare_protein` dict-walk still
duplicated `resolve_prepared_protein_pdb_path()` (fixed — now calls it);
`nlp_orchestrator.py`'s `update_parameters`/`set_protein_geometry` dispatch
branches repeated the same shape (fixed — extracted
`_mark_changed_and_hint_rerun()`); `ui/app.py`'s local geometry-path
resolver was named one underscore away from the shared function it wraps
(fixed — renamed to `_find_receptor_pdb_for_geometry`);
`common/pdb_geometry.py` duplicates (by necessity — different
`ATOM`-only-vs-`+HETATM` semantics) `protein_preparer`'s own PDB column
parsing (deferred, trigger added); `set_protein_geometry` has no
LLM-classifier fallback tier unlike every sibling intent (deferred,
trigger added — this is Phase 12's own already-documented "deterministic
only" design decision, not a missed gap); a double `stat()` syscall and a
regex-alternative "duplication" that turned out to be doing real
correctness work were each evaluated and explicitly declined to fix, with
reasons stated. Exception-handling pass: all 4 `try`/`except` blocks added
by Phase 12 are legitimate I/O/parse boundary catches, no band-aids found.

Full suite green after fixes: 775 passed / 14 skipped / 1 deselected
(`docker compose --profile dev run --rm script-runner python -m pytest -m
"not integration"`), up from 771 before this review, no regressions. `ui`
container restarted clean (HTTP 200, no exceptions) after the fixes.
`ui/app.py`/`ui/session_state.py` remain outside automated test coverage —
confirmed `streamlit` isn't installed in the test-running `script-runner`
container, a pre-existing condition since Stage 11.2, not introduced here;
Finding #1's fix was verified by code inspection plus a live import/restart
check instead.

## Changelog (Phase 12 — unplanned fixes found after Review Stage R1 closed)

- **`common/pdb_geometry.py`/`protein_preparer` PDB column-parsing
  duplication unified (2026-09-14).** Trigger: user asked to fix Review
  Stage R1 finding #4 directly, which had been triaged as deferred (see
  the finding's own updated entry above and `docs/reviews/stage_12_r1.md`).
  Root cause: the deferral reasoning conflated "different record-type
  filtering" with "different parsing" — only the former is actually true.
  Fix: extracted `common/pdb_geometry.py::parse_pdb_atom_line()` (returns a
  `PdbAtomRecord` with every field either caller needs) as the one shared
  definition of "parse one PDB atom line"; `parse_atom_coordinates()` and
  `protein_preparer`'s `convert_to_pdbqt_manual()` both call it now, each
  keeping its own filtering/formatting logic. Files touched:
  `common/pdb_geometry.py`, `services/protein_preparer/__init__.py`.
  Verified: byte-for-byte identical `convert_to_pdbqt_manual()` output
  against the pre-fix version for a fixture with `ATOM`+`HETATM`+a
  malformed line; a real `prepare_protein` run against `6lu7` through the
  live MCP stack (`conversion_method: manual_rigid`, `final_atoms: 4798`,
  downstream geometry computation unchanged); 6 new tests
  (`tests/test_pdb_geometry.py`, `tests/test_protein_preparer.py`); full
  suite green (781 passed / 14 skipped / 1 deselected, up from 775, no
  regressions).
- **GUI test-coverage gap closed for `ui/app.py`/`ui/session_state.py`'s
  non-widget helpers (2026-09-14).** Trigger: user asked to fix the review
  report's testing note (`docs/reviews/stage_12_r1.md`), which had
  documented zero automated coverage for both files (pre-existing since
  Stage 11.2, not a Phase 12 regression). Root cause of the gap:
  `streamlit` is intentionally absent from `script-runner`'s image/CI's
  `requirements.txt` (kept separate from the shared base, per this
  project's own service-independence convention) — but `Dockerfile.ui`
  builds `FROM mcp-docking-base:latest` too, so the `ui` container already
  had `pytest`/`pytest-mock` inherited from that same base, no new
  dependency needed to actually run tests there. Fix: new
  `tests/test_ui_session_state.py` (14 tests) and
  `tests/test_ui_app_helpers.py` (13 tests), each starting with
  `pytest.importorskip("streamlit")` so they skip cleanly under the
  default suite/CI and only really execute via
  `docker compose run --rm ui python -m pytest tests/test_ui_*.py -v` — a
  new, explicitly-invoked third test tier, documented in
  `docs/DOCKER_DEPLOYMENT.md` (new "GUI (Streamlit) Unit Tests" section),
  `README.md`, and `workplan_creation_guide.md`'s Stage-0 testing-tiers
  note. Directly covers Review Stage R1 finding #1's fix with a real
  regression test (`test_start_new_session_clears_stale_box_picker_receptor`),
  not just code inspection. Scope, stated explicitly rather than silently
  assumed complete: the non-widget helper/state functions only — the
  `_render_*` widget-rendering functions (most of `ui/app.py`'s bulk)
  still have no automated coverage and would need a real Streamlit
  script-run context or an `AppTest`-based harness. Files touched:
  `tests/test_ui_session_state.py` (new), `tests/test_ui_app_helpers.py`
  (new), `docs/DOCKER_DEPLOYMENT.md`, `README.md`,
  `workplan_creation_guide.md`, `docs/reviews/stage_12_r1.md`. Verified:
  all 27 new tests pass via `docker compose run --rm ui python -m pytest`;
  full `script-runner` suite stays green with the two new files correctly
  reported as skipped (781 passed / 16 skipped / 1 deselected, up from 14
  skipped, no regressions).
- **GUI geometry commands auto-fetch the protein + box-picker viewer UX
  (2026-09-30).** Trigger: user reported "I don't see protein and docking
  box" after a chat geometry command, and the two-step flow (click **Load
  receptor for box picking** first) proved annoying — pulls forward the
  "GUI auto-fetch/prepare on demand" Future Work item below. Root cause of
  the reported bug: the immediate geometry path only updated the manual
  Docking Box fields, never the picker's own `picked_center`/`picker_box_*`
  state, so the viewer kept showing a stale/no box. Fix: extracted
  `_start_box_picker_prep()` (shared by the button and the chat command);
  a geometry command with no prepared receptor now starts that job and
  stashes `_pending_geometry_target`, applied by `_render_box_picker()`'s
  bridge-completion handling (followed by one `st.rerun()` so the chat
  reply actually renders — the chat column is drawn before the params
  panel); `_apply_protein_geometry()` syncs the picker state via
  `_sync_picker_box_from_manual_inputs()`; `_seed_picker_box_from_manual_inputs()`
  shows an already-set box on receptor load; `clear_box_picker_state()`
  also drops a pending target. Viewer: user reported the box invisible
  and the protein inside it hidden — root cause: the translucent box fill
  and the 0.85-opacity cartoon both went through 3Dmol's unsorted
  transparent pass, so the box occluded the cartoon, and 1px wireframe
  lines were too thin to see. Now: opaque cartoon in box-picker mode, box
  drawn as 12 opaque cylinder edges, in-box residues highlighted (orange
  cartoon + thin sticks), labeled X/Y/Z axis arrows, 1 Å number-input
  steps (verified by a headless-Chrome render against a prepared 6LU7). Files
  touched: `ui/app.py`, `ui/session_state.py`,
  `ui/components/mol_viewer/index.html`, `docs/GUI_GUIDE.md`,
  `tests/test_ui_app_helpers.py`, `tests/test_ui_session_state.py`.
  Verified: GUI test tier 35 passed via the `ui` container (up from 27);
  the rerun-after-completion path is not covered by automated tests
  (widget-rendering code, see Future Work).

### Future Work (Phase 12)

- **LLM-based recognition of this command for phrasing the regex misses**
  (Review Stage R1 altitude finding, `docs/reviews/stage_12_r1.md`; trigger
  comment at `services/llm_orchestrator/workflow_llm_parser.py`, just above
  the `detect_protein_geometry_command()` call in `_deterministic_intent()`)
  — deferred because the numeric computation stays fully deterministic
  either way and extending intent *recognition* to the LLM (mirroring
  `use_pymol_box`'s existing two-tier setup) is a real, bounded follow-up,
  not a correctness gap in what's shipped. Revisit if real usage shows a
  common phrasing the two regexes miss. Re-evaluated 2026-09-30 while
  planning Phase 13 and kept deferred (owner decision): still no evidence
  of a real missed phrasing (nothing on disk logs chat text). New finding
  for whoever picks this up: adding `set_protein_geometry` to
  `_INTENT_CLASSIFIER_SYSTEM` alone would barely help, because
  `_deterministic_intent()`'s `^(change|set|use|update|switch)\s+`
  catch-all classifies most paraphrases as `update_parameters` before the
  LLM tier ever runs — a real fix needs a deterministic "geometry-ish"
  gate (mentions protein/receptor + box/center/middle, no numbers) that
  returns `None` so the LLM tier gets the input; and the GUI chat would
  need `classify_session_intent()` wired in, since it doesn't call it at
  all.
- ~~GUI auto-fetch/prepare on demand when no protein is loaded yet~~ — DONE
  (2026-09-30), see the Phase 12 changelog above.
- Configurable padding percentage via chat — deferred as unrequested scope;
  the function signature already accepts a `padding_fraction` parameter.

---

## Part 6 — Phase 13: GUI Revision Controls (history / undo / save-as) + Render-Level GUI Tests

> Drafted 2026-09-30 from the approved plan
> (`C:\Users\radek\.claude\plans\can-you-plan-and-merry-firefly.md`),
> summarized here per this file's "the plan file is the source of truth"
> convention. Follows `workplan_creation_guide.md`'s structure. Pulls two
> items out of Future Work: Phase 11's "GUI parity for `undo`/`show
> history`/`save results as`" and Phase 12's "automated coverage for
> `ui/app.py`'s `_render_*` widget code".

**Context:** The CLI's interactive session has `show history`, `undo
<rev>` and `save results as <name>`. Phase 11 put the GUI on the same
`InteractiveSession`/`WorkflowStateManager` but left these three
commands CLI-only (Stage 11.3 "Not in scope") — typing them into the GUI
chat today just goes to the workflow parameter parser and does nothing.
Separately, `ui/app.py`'s `_render_*` widget code has no automated tests
at all (including the 2026-09-30 deferred-geometry rerun fix in
`_render_box_picker`); the GUI tier only covers non-widget helpers. This
phase adds GUI parity for the three commands (buttons *and* typed chat
commands) and a Streamlit `AppTest` harness that exercises the render
code, extended with every new control as it lands.

**Decisions already made** (2026-09-30, with the owner):
- Scope: GUI controls for history/undo/save-as, plus AppTest render tests.
- GUI chat recognizes the three commands **deterministically only** —
  reuses `_deterministic_intent()` and routes only `show_history`/
  `undo_revision`/`save_results`; every other message keeps today's path,
  no new LLM call.
- LLM recognition of geometry commands stays in Future Work (no evidence
  of real missed phrasings; see that entry's 2026-09-30 note).
- AppTest tests join the existing explicitly-invoked `ui`-container tier
  (`tests/test_ui_*.py` + `pytest.importorskip`), not CI; no new
  dependency (`streamlit.testing.v1` ships with streamlit).
- Execution protocol unchanged: stop after every stage with the six-item
  checklist; never self-committed.

**Critical findings** (from code research, each with its resolution):
1. **Redock after undo would be a no-op or the wrong partial rerun.**
   `_handle_redock_request` diffs the form against
   `load_latest_parameters()` — equal after a restore — and
   `apply_parsed_params()` never writes `param_parallel`/
   `param_max_workers` while `_collect_form_params()` always reads them,
   so the diff can come out as `{parallel}` and rerun only dock/visualize
   with the *old* protein/ligands. *Resolution (13.2):* the GUI starts
   using `session.pending_changed_params` like the CLI; redock uses
   `diff | pending` and only re-checkpoints on a non-empty `diff`.
2. **Params are checkpointed before "Confirm redock", and Cancel (or the
   missing-params error return) doesn't roll back** — "latest params" can
   run ahead of the results on disk. *Resolution (13.2):* `pending |=
   changed` right after that checkpoint when steps exist; cleared only on
   a *completed* run of the active job (deliberately stricter than the
   CLI, which clears on failure too).
3. **`pending_changed_params` leaks across Load** —
   `InteractiveSession.activate()` doesn't reset it and `_resume_session()`
   reuses the object. *Resolution (13.2):* reset it in `activate()`
   (correct for the CLI's callers too).
4. **Restore can't run inline in the params panel** — it writes `param_*`
   / `picker_box_*` widget keys after those widgets rendered
   (`StreamlitAPIException`). *Resolution:* `on_click` callback; the
   shared handler never calls `st.rerun()`. The chat path is already safe
   (chat column renders first).
5. **`load_session_params()` only overwrites keys present in the loaded
   dict** — e.g. a stale `param_protein_id` survives restoring a
   `protein_file` revision; same latent bug in `_resume_session()`.
   *Resolution (13.2):* reset `param_*` to `_WIDGET_DEFAULTS` first, in one
   helper used by both.
6. **A restored revision is lost on Load** — `_resume_session()` prefers
   `draft_parameters.json`. *Resolution:* undo clears the draft.
7. **Undo while a job runs would change its params mid-flight** (the
   orchestrator re-reads latest params before every step). *Resolution:*
   controls disabled while `_active_bridge_job_id()` is set.
8. **Saved bundles would show up as duplicate downloads** —
   `_render_file_downloads()` does `rglob("*")`. *Resolution (13.3):*
   exclude `saved_results/`.
9. **CLI bug** — `_handle_save_results()` prints the original bundle name
   after falling back to `name_HHMMSS`, and that fallback can itself
   collide within the same second. *Resolution (13.3):* shared
   `timestamped_bundle_name()` in `interactive_session.py` (loops until
   free), used by CLI and GUI; the CLI prints the final name.
10. **AppTest pitfalls** — real Ollama `/api/tags` request on first render;
    `ui.settings.SETTINGS_FILE` frozen at import; process-global
    `st.cache_data`; a running fake bridge triggers the endless
    `sleep(2); st.rerun()` poll; the custom 3Dmol component returns `None`
    under AppTest; some buttons start real orchestrator threads.
    *Resolution:* the Stage 13.1 harness fixture.
11. **Doc drift** — `docs/STATE_PERSISTENCE_STRATEGY.md` says the GUI
    lacks these commands and wrongly says undo acts on
    `session.last_results`; `README.md` calls it "CLI-only". Fixed in the
    stages' doc sweeps. (This file's Phase 12 R1 entry said "7 findings"
    where the report has 9 — fixed 2026-09-30.)

Checked, no issue: the `ui` process runs as root and creates job dirs
itself, so `save_results_bundle()`'s plain `mkdir` is fine. No MCP tool
signature or compose changes, so no Cross-Service Compatibility Review is
triggered (`development_process_rules.md` §5) — noted explicitly.

**Module interchange contracts:** saved bundles reuse the existing
`job_<id>/saved_results/<name>/` layout the CLI already writes
(`save_results_bundle()`). Stage 13.1b (added mid-phase) adds one file
and two additive response fields:

| File / field | Written by | Read by | Notes |
|---|---|---|---|
| `job_<id>/docking_results/STOP_REQUESTED` | `ui` (`OrchestratorBridge.request_stop()`, only if the dir exists); **removed** by the orchestrator right before each dock step | `moldina-runner` (polled before each ligand and every 0.5 s while one runs) | New. Helpers in `common/docking_stop.py`. |
| `run_docking` response `stopped` / `skipped`, `status: "stopped"` | `moldina-runner` | orchestrator (cancels the workflow) | Additive; call signature unchanged. |
| `docking_progress.json` `status: "stopped"` | `moldina-runner` | `ui` progress bar | New status value. |

### Stage 13.1 — AppTest harness + render tests for existing code — DONE (2026-09-30)

**Result:** Built as scoped, and the new tests found one real bug on
their first run. New `tests/test_ui_apptest.py` (11 tests, Streamlit
1.61.1's `streamlit.testing.v1.AppTest`, guarded by
`pytest.importorskip`). Its `app` fixture runs the real `ui/app.py`
script hermetically: `OUTPUT_BASE` → `tmp_path`; unroutable
`LLM_ENDPOINT`; `ui.settings.SETTINGS_FILE`,
`ui.ollama_models.list_ollama_models`, `ui.mol_viewer.render_mol_viewer`
(a `ViewerRecorder` that records the args the page passed the 3Dmol
component) and `ui.orchestrator_bridge.OrchestratorBridge` (a
`FakeBridge`, always finished) monkeypatched; `st.cache_data.clear()`.
Confirmed that module-attribute patches reach the AppTest script run
(same process; `app.py`'s `from ui.x import y` re-binds every run).
Tests: fresh-page smoke render; box picker passes center/box size to
the viewer; no-receptor state offers "Load receptor"; the deferred
geometry command (finished `box_picker_bridge` + `_pending_geometry_target`
→ center applied, "Protein center set to" visible in chat, bridge
cleared) and its failed-fetch reply; a finished run's chat reply for
completed/failed/cancelled/error (parametrized); a completed session's
results + viewer loaded from disk; sidebar lists completed and failed
sessions with their Load buttons.

**Bug found and fixed:** a finished docking run's chat reply ("Workflow
completed successfully!" / "Workflow failed: …" / "Session stopped.")
did not appear until the user's next interaction. Same root cause as
the 2026-09-30 box-picker fix: `render_chat()`'s completion sync appended
the message *after* the chat history had already rendered, and with the
bridge finished the bottom-of-page poll no longer reran. All four
parametrized cases failed before the fix. Fix: `st.rerun()` once at the
end of that sync block (it only runs while `_job_done` was False, so it
can't loop).

Docs: `docs/DOCKER_DEPLOYMENT.md`'s "GUI (Streamlit) Unit Tests" section
rewritten (helper vs render tests; the fixture's hermeticity rules; the
3Dmol JS itself stays a real-browser check); `workplan_creation_guide.md`
testing-tier note; `tests/test_ui_app_helpers.py` docstring. `README.md`'s
command is unchanged and still correct.

Verified: `ui` tier 90 passed (`docker compose run --rm ui python -m
pytest tests/test_ui_*.py`, read-only repo mount as documented);
full hermetic suite 781 passed / 17 skipped / 1 deselected (`docker
compose --profile dev run --rm script-runner python -m pytest -m "not
integration"`), up from 16 skipped (the new file, correctly skipped
without streamlit), no regressions. Real-data example: `ui` container
restarted against the live stack, clean start; the chat-reply fix gets
a manual browser check (checklist in the stage hand-over).

### Stage 13.1b — Immediate docking stop — DONE (2026-10-01)

Unplanned scope, added mid-phase from a user report and planned
separately (`C:\Users\radek\.claude\plans\can-you-plan-and-merry-firefly.md`,
overwritten for this stage): clicking **Stop** during a large docking run
(e.g. 300 ligands) showed "waiting for the current step to finish..." and
then docked every remaining ligand first.

**Critical findings:** (1) cancellation was only checked *between* steps,
and the whole dock step is one blocking `run_docking` MCP call;
(2) `moldina-runner` ran each ligand with a blocking `subprocess.run`, so
even a signal reaching the service couldn't interrupt a ligand;
(3) the `moldina-runner` image bakes in its code *and* `common/` (only
`ui`/`script-runner` mount the repo), so the change only takes effect after
rebuilding `mcp-docking-base` and `mcp-moldina-runner`; (4) the stop
signal must cross containers whose mounts of the shared volume differ, and
creating `docking_results/` from the root `ui` process could leave a dir
the non-root `moldina-runner` can't write into.

**Decisions** (owner, 2026-10-01): in-flight ligands are **killed
immediately** (not allowed to finish); after a stop the session is **just
marked cancelled** — no partial-results view, no visualize.

**Result:** New `common/docking_stop.py` — a `STOP_REQUESTED` flag file
in `job_<id>/docking_results/` (contract table above). The orchestrator
creates the dir and clears a stale flag *before* the dock step's own
cancel check, so a stop arriving afterwards is either caught by that check
or seen by `moldina-runner` mid-run. `OrchestratorBridge.request_stop()`
sets the cancel event and writes the flag (only if the dir exists).
`moldina-runner`: new `_run_cancellable()` (`Popen` + 0.5 s
`communicate()` poll; SIGTERM, SIGKILL after 5 s; 1 h timeout kept) used
for both the Linux and WSL paths; `_dock_one_ligand()` returns
`(result, error, stopped)` and skips a ligand when the flag is already
there; the sequential loop breaks, queued parallel tasks return at once;
a killed ligand is neither `successful` nor `failed` but `skipped`; new
response fields `stopped`/`skipped`, `status: "stopped"`, and
`docking_progress.json` ends in `"stopped"` (new
`_DockingProgress.stopped()`/`abandon()`). A stopped run never raises
"failed for all ligands". The orchestrator records the partial dock result
but doesn't add `dock` to `services_executed` or checkpoint it (a later
redock docks everything again), and marks the run cancelled, which skips
visualize. GUI Stop caption now says docking halts within seconds.

Tests: 5 `common/docking_stop.py` tests; 7 `moldina-runner` tests (stop
before start, between ligands, mid-ligand kill, parallel, unchanged normal
status, timeout still raises, SIGKILL escalation), using real
`subprocess.TimeoutExpired` with only `Popen` faked — the existing tests'
`mock_subprocess` fixture now routes `Popen` through its `run` mock, so
they kept their meaning unchanged; 3 orchestrator tests (stopped result →
cancelled/visualize skipped/no dock checkpoint, stale flag cleared before
the call, cancel before dock → no call); 3 bridge tests. Full hermetic
suite 806 passed / 17 skipped / 1 deselected (up from 788); `ui` tier 101
passed.

**Cross-service compatibility (development_process_rules.md §5,
lightweight):** `run_docking`'s signature is unchanged and its response
change is additive; the orchestrator is its only caller; no compose/env
changes. Rebuilt `mcp-docking-base` + `mcp-moldina-runner`, confirmed the
new code inside the container, all services healthy.

**Real-data example:** new opt-in `tests/test_docking_stop_integration.py`
(`integration` marker, self-skips without the live stack) runs a real
6LU7 + 8-ligand job through `OrchestratorBridge` against the live
services, presses Stop once `docking_progress.json` shows a ligand in
progress, and removes its job dir afterwards. Result: **stopped 0.3 s
after the request** while ligand 1 was docking — `status=stopped`,
`successful=0 failed=0 skipped=8 total=8`, workflow `cancelled`, progress
file `stopped`; `ps` inside `moldina-runner` afterwards showed no leftover
Moldina processes.

Not covered: the CLI has no Stop control (Ctrl+C only), unchanged; on
Windows/WSL dev mode, terminating `wsl.exe` may not stop the Linux-side
process (documented in `docs/MOLDINA_DOCKING.md`).

Docs: `docs/GUI_GUIDE.md` (Stopping a Running Session),
`docs/MOLDINA_DOCKING.md` (response fields + new "Stopping a run"),
`docs/API.md` (`run_docking` response + note),
`docs/STATE_PERSISTENCE_STRATEGY.md` (Stop description).

**Exit criteria:** met — suites green, images rebuilt, live stop verified.

### Stage 13.2 — GUI revision history + undo — DONE (2026-10-01; owner's live-browser check passed 2026-10-02)

Planned separately (`C:\Users\radek\.claude\plans\hidden-growing-canyon.md`).
That planning pass re-checked Critical Findings 1–7 against the code as it
stood after 13.1b and the 2026-10-01 redock fix: all still held. It added:

- **A.** Finding 1 had narrowed but was still real. Redock now merges
  defaults, but a restored `parallel`/`max_workers` still diffed as
  `{parallel}`, which would rerun dock/visualize over the newer revision's
  prepared files. With nothing differing, a redock was a no-op.
- **B.** "Parameters currently at rev N" had no API: `get_current_revision()`
  also counts `state_update` events.
- **C.** The widget reset belongs in `load_session_params()` itself, which has
  one caller. `param_job_name` is kept, and parallel/max_workers are loaded
  there, not in `apply_parsed_params()`, whose chat-parse callers carry the
  validator's default `parallel: False`.
- **D.** Load left the box picker out of sync, for the same reason as the
  2026-10-01 picker fix.
- **E.** `pending` is cleared in `render_chat()`'s completion sync.
- **F.** AppTest needed a way to test "disabled while running" without an
  endless poll.
- **G.** No cross-service impact.

**Result:**

*Backend:*
- `InteractiveSession.activate()` resets `pending_changed_params`
  (Finding 3).
- New additive `WorkflowStateManager.get_parameters_revision()` (B).

*Widget loading:*
- `load_session_params()` resets every `param_*` widget except
  `param_job_name` before loading (Finding 5). It also sets `param_parallel`
  and `param_max_workers`, the latter clamped to this machine's worker cap,
  which is the widget's `max_value`.
- New `ui/app.py::_load_params_into_form()` (`load_session_params` + picker
  sync + parser seed) is shared by `_resume_session` and undo. This also
  fixes D.

*Undo:*
- New `_undo_to_revision(rev) -> str` refuses when there is no active
  session, while the tab's bridge runs (Finding 7), or on an unknown
  revision.
- Otherwise it calls `restore_revision`, clears the draft (Finding 6), drops
  `_pending_rerun`, reloads the form and sets `pending |= CORE_PARAMS`.
- It never calls `st.rerun()`.

*Revision history panel:*
- A collapsed **Revision history** expander in the summary slot (active
  session only). It holds the `_format_history_markdown()` table, a "currently
  at revision N" caption, a newest-first selectbox of revisions that have
  parameters, and **Restore revision**.
- The button is an `on_click` callback (Finding 4), disabled while running.
- A stale selection left over from another session is dropped before
  rendering.

*Redock:*
- Plans from `changed | pending`.
- Re-checkpoints only on a real diff.
- Sets `pending |= changed` before the missing-params check (Finding 2).
- `pending` is cleared only by a **completed** run of the active job.

*Chat:*
- `show history` / `history` and `undo N` go through
  `_deterministic_intent()` after the geometry check. A bare `undo` asks which
  revision.
- Every other intent, including `save_results`, keeps the LLM path.

**Tests:**

*Unit tests:*
- `activate()` reset.
- 3× `get_parameters_revision()`.
- 2× `load_session_params` (stale widgets reset / job name kept;
  parallel + clamped workers).

*AppTest:* 12 tests:
- the expander lists revisions, and is hidden with no session;
- restore loads params, syncs the picker, removes the draft, sets
  pending = CORE_PARAMS and logs to `job.log`;
- redock after a restore plans all steps with no extra revision;
- a cancelled redock plan is offered again;
- pending is cleared only on completed (parametrized ×3);
- restore is disabled while running;
- chat undo is refused while running;
- chat `show history` / `undo` / `undo 99` / `undo 1`;
- `show history` with no session.

For the two "while running" tests, app.py's own `time.sleep` raises a
sentinel, chosen by the caller's filename. The page has fully rendered by
then, and each test asserts it was the only exception (F).

Against the pre-change `ui/` code, the Finding-2, completed-clears-pending
and both widget-reset tests fail. All of them pass with the change.

Full hermetic suite: 810 passed / 17 skipped (up from 806). `ui` tier: 115
passed (up from 101).

**Docs:**
- `docs/GUI_GUIDE.md`: new "Revision History and Undo" section, plus a
  redock note on the in-memory pending flag.
- `docs/STATE_PERSISTENCE_STRATEGY.md`:
  - the "GUI does not yet have" claim, now only save-as;
  - the wrong "undo operates on `session.last_results`" claim;
  - new "GUI notes" subsection, including the in-memory-only limitation.
- `README.md`: "CLI-only" → "CLI + GUI".
- `docs/LLM_ORCHESTRATION.md`'s Interactive Mode intro. It still said the
  GUI "does not wire in `WorkflowStateManager`". That pre-existing drift
  dated from Phase 11 and was found during the sweep.
- `compute_changed_params()` docstring.

**Real-data example:** `ui` was restarted against the live stack. It is
healthy, serves the new code, and its logs show no exceptions. The
end-to-end exit-criteria run (`6lu7` → change box → redock → restore →
redock plans all steps → `job.log` has `Restored revision`) needs a real
browser. It is in the stage hand-over as a manual checklist and has **not**
been done yet.

**Exit criteria:** tests green — met. Live GUI run — met (owner's browser
check, 2026-10-02).

### Stage 13.3 — GUI save results as — DONE (2026-10-01; owner's live-browser check passed 2026-10-02)

Planned separately (`C:\Users\radek\.claude\plans\shiny-hatching-neumann.md`).
That planning pass re-checked Critical Findings 8 and 9: both still held. It
added:

- **H.** `save_results_bundle(overwrite=True)` only replaced the subdirs it
  copied again. A narrower-scope overwrite kept the old `visualization/`
  under `scope: docking` metadata. This is a CLI bug too.
- **I.** `name_HHMMSS` of a 58–64 char name exceeds the 64-char limit, so the
  CLI's fallback save failed.
- **J.** An `OSError` from `copytree` would crash the page (or print a CLI
  traceback).
- **K.** The chat column renders before the results panel, so an inline
  button's reply would not show. Early `st.rerun()`s drop unrendered widget
  values.
- **L.** **Save Session** (draft params) already exists, so the new control
  must not look like it.
- **M.** Deviation from this entry's draft: no `auto_suffix` kwarg. The
  conflict stores the suggested name and the button saves under exactly that.
- **N.** `pending` is in-memory only. The plan accepted this as a
  documented risk. Implementation then **reversed that** (see below).
- **G.** No cross-service impact. No MCP/compose/env change, so no §5 review.

**Result:**

*Backend (`interactive_session.py`, shared by CLI + GUI):*
- New `timestamped_bundle_name(job_dir, name)` returns `<name>_HHMMSS`. It
  adds `_2`, `_3`, ... while the name is taken (Finding 9), and truncates
  the base to stay within 64 chars (I).
- `save_results_bundle` removes the old bundle before an overwrite (H).
- It catches `OSError` around the writes (a real I/O boundary): the partial
  bundle is removed, a `job.log` ERROR line is written, and it returns
  `success: False` (J). The copy/metadata body moved into
  `_write_bundle_contents()`.

*CLI:* `_handle_save_results` uses `timestamped_bundle_name()` and prints the
**final** bundle name (Finding 9).

*`WorkflowStateManager.parameters_ran()` (new, additive):* True when a
`state_update` event follows the latest parameters revision in the manifest.

**Found during the real-data example:** the owner's own 13.2 browser-check
session `job_20261001_084546_3747f6` had results from revision 10's
parameters, then five restores, none redocked (latest params = rev 20).
After a Load, `pending` is reset, so the save was **allowed**. The bundle
recorded revision 20's parameters over results they never produced. N was
therefore not a corner case. The manifest already holds the answer, so it is
fixed with this on-disk check rather than accepted.

*GUI (`ui/app.py`):*
- `_save_block_reason()` returns a reason when there is no active session, the
  tab's bridge is running, `pending` is non-empty, `parameters_ran()` is False,
  or the `workflow_results.json` status is not `completed`.
- `_save_results(name, scope, *, overwrite=False) -> str` validates the name,
  then calls `save_results_bundle` with `get_current_revision()` and
  `load_latest_parameters()`, the same sources as the CLI.
  - On `"exists"` it stores `_save_conflict` with a suggested name.
  - On success it clears the conflict and replies with the path and
    artifacts.
  - It never calls `st.rerun()`.
- A collapsed **Save results as…** expander directly below the 3D viewer
  and above **Session Log**, where the owner asked for it after the first
  hand-over. It is shared with Session Log through
  `_render_save_and_log()`, including `_render_visualization()`'s two
  no-receptor early returns. Active session only:
  - **Bundle name** and **Include** (all / docking / visualization);
  - **Save results bundle**, disabled with the reason as a caption;
  - on a conflict, **Overwrite** / **Save as `<name>_HHMMSS`** / **Cancel**.
  - Every button is an `on_click` callback (K).
- Chat: `save results/docking/visualization as <name>` routes through
  `_deterministic_intent()` to the same helper. Without a name it asks for
  one.
- `_render_file_downloads()` skips `saved_results/` (Finding 8).
- `save_bundle_name`/`save_scope` joined `_PERSISTED_WIDGET_KEYS` (K).

**Tests:**

*Unit tests:*
- `test_save_bundle.py` (5): narrower-scope overwrite drops stale artifacts;
  an `OSError` gives a failed result with no partial bundle and a `job.log`
  line; suffix format; collision → `_3` (frozen clock); a 64-char name is
  truncated and still valid.
- `test_nlp_orchestrator.py` (1): a declined overwrite prints the final
  suffixed name.
- `test_workflow_state_manager.py` (3): `parameters_ran()` with no checkpoint,
  before/after a step, and after a never-redocked restore, also through a
  fresh manager.

*AppTest (9):*
- panel save writes the bundle and replies;
- blocked while pending (after a restore), in the panel and in chat;
- blocked when params never ran after a Load (the real case);
- chat save refused while running;
- conflict → Save as `<suggested>`, then → Overwrite (stale `visualization/`
  gone);
- chat `save docking as` + nameless `save results`;
- downloads exclude bundles;
- typed name/scope survive an early chat rerun;
- the expander renders between the viewer and Session Log.

Against the pre-change code, the overwrite, CLI-final-name, downloads,
persisted-keys and never-ran tests each fail, and they pass with the change.

Full hermetic suite: 819 passed / 17 skipped (up from 810). `ui` tier: 125
passed (up from 117; 126 after the placement change).

**Docs:**
- `docs/GUI_GUIDE.md`: new "Saving Results Bundles" section.
- `docs/STATE_PERSISTENCE_STRATEGY.md`:
  - the intro's "GUI does not yet have save_results" claim;
  - GUI save guard + `parameters_ran()` + overwrite/fallback notes;
  - the 13.2 limitation paragraph now notes that save is unaffected.
- `docs/LLM_ORCHESTRATION.md`:
  - the "save is CLI-only" claim;
  - the overwrite/suffix wording;
  - pre-existing drift: the name regex said `{0,64}`, the code is `{0,63}`.
- `README.md`:
  - GUI note under the interactive commands;
  - pre-existing drift: the `ui/` tree line still said "one-shot workflows
    only" (stale since Phase 11);
  - the GUI_GUIDE docs-list blurb.

**Real-data example:** inside the `ui` container, the real `ui/app.py` was
driven through AppTest (sidebar **Load**, then **Save results bundle** /
chat) against **copies** in `/tmp` of two real `6lu7` sessions. Copies were
used so the owner's data was not touched.
- `job_20261001_082020_41a1dc` (ATP): saved `trial_a` with
  `docking_results/` (`ATP_out.pdbqt` etc.), `visualization/`
  (`ATP_poses.{pdb,mol2,sdf}`), `docking_box.json` and `metadata.json`
  (`source_revision` 9, scope all). The `job.log` line was written, and no
  download button pointed into `saved_results/`.
- `job_20261001_084546_3747f6`: refused, "The parameters (revision 20) have
  not been run yet…". This is the bug above.
- `ui` was restarted against the live stack: healthy, no errors in its logs.
- Clicking through it in a real browser on a live session is the owner's
  manual check (checklist in the hand-over) and has **not** been done yet.

**Exit criteria:** tests green — met. Real bundle saved from a real `6lu7`
session and inspected — met via the real app code on real session copies.
Live-browser click-through — met (owner, 2026-10-02).

### Review Stage R1 — covers Stages 13.1, 13.1b, 13.2, 13.3 (Phase 13's Tier-3 final review) — DONE (2026-10-01; owner's live-browser check passed 2026-10-02)

**Result:** Full report at `docs/reviews/stage_13_r1.md`. Scope was
`0e08e98..62f4243`, deliberately wider than Phase 13's own commits: four
commits that landed after Phase 12's R1 (`2666c77`, `ec0fc7b`, `dff7826`,
`c7598a4`, incl. the 2026-09-30 geometry auto-fetch/box-picker UX) had never
been reviewed, and this review closes that gap. Method:
- `/code-review`, with every candidate verified first (Streamlit-runtime ones by
  AppTest repros in the `ui` container);
- `/simplify`'s four angle-agents;
- an exception pass;
- a Phase 12 R1 re-check.

**Correctness: 11 findings, 10 fixed, 1 accepted.** Most were real,
reachable dead ends or silent data changes:
- **#1:** a picker box size reverted after any chat message and was
  mirrored into the real Docking Box (→ docked with the wrong box). The
  picker sizes are now seeded/persisted, with no `value=`.
- **#2:** a session stopped during its first run could never dock again
  (plan intersected with executed steps). Unfinished steps are now always
  planned.
- **#3 / carried item 1:** a restored-but-never-run revision was a dead end
  after a Load. `_resume_session()` now seeds `pending |= CORE_PARAMS` from
  `parameters_ran()`. The first attempt, checking it inside the redock, was
  rejected because it widened a known `pending` set to a full rerun.
- **#4:** a stopped redock was merged as if dock had run, next to the old
  visualize. The orchestrator merge now drops requested-but-unfinished steps'
  stale results. This is the first real case of Stage 11.1 R1 #2.
- **#5:** a failed bundle overwrite deleted the old bundle. It is now written
  to `.<name>.partial` and swapped in.
- **#6:** `undo` took the first number anywhere in the sentence. Shared with
  the CLI; now only a number directly after `undo` counts.
- **#7:** GUI chat `undo` of a state-only revision silently rolled back the
  runtime state. Now refused; the CLI keeps its documented behaviour.
- **#8:** a Streamlit session-state policy warning. Fixed by #1.
- **#9:** history listed twice per render.
- **#11 (Phase 12 re-check):** Phase 12 R1's stale-receptor fix never covered
  Load/Restore of another protein. `_load_params_into_form()` now clears it
  when the protein changes.
- **#10 (accepted):** a blank atom name on a short PDB line is skipped.
  Mandatory field, own preparer's files.

**Carried items:**
- **GUI redock + `parameters_ran()`:** fixed as #3.
- **CLI `save results as`:** fixed. It now refuses when `parameters_ran()`
  is False, the same bug as Stage 13.3's, CLI side.
- **`use_container_width`:** fixed. All 9 uses changed to `width="stretch"`,
  confirmed supported by Streamlit 1.61.1.

**`/simplify`: 23 findings.**
- **Fixed (10):**
  - file-input invalidation entries derived from
    `REQUIRED_PARAMETER_ALTERNATIVES`;
  - one `_read_box_fields()`;
  - one picker failure reply;
  - `WORKFLOW_STEPS` instead of literal step lists;
  - bundle-name constants (`SAVED_RESULTS_DIRNAME`, regex built from
    `_MAX_BUNDLE_NAME_LEN`);
  - viewer half-extents;
  - downloads walk prunes `saved_results/`;
  - history listed once (= #9);
  - picker persistence (= #1);
  - test fixtures that recorded "completed" sessions no real run produces
    (no step after the parameters, no `services_executed`), which would
    have let the pending tests pass for the wrong reason.
- **Deferred with all three trigger parts (3):** chat history drawn before
  replies; box state stored twice; pending vs `parameters_ran()` as two
  sources of truth. See Future Work below.
- **Declined with reasons (10):** notably the `moldina_runner` cosmetics.
  They are behaviour-neutral but would force an image rebuild and a live
  Stop re-check.

**Exception pass:** clean. All five added catches are real boundaries that
convert to an explicit result.

**Tests and verification:** new regression tests:
- 7 AppTest functions (8 cases);
- 1 orchestrator test;
- 1 save-bundle test;
- 1 CLI test;
- 4 intent cases.

All 11 new failing cases fail against `62f4243`'s code (checked in a
temporary worktree) and pass after.
- **Full hermetic suite:** 826 passed / 17 skipped / 2 deselected, up from
  819. A first run hung: four CLI tests faked "completed" sessions whose
  parameters had no step run after them, so the new save guard refused and
  the scripted `input()` ran out. Those fakes now record the run.
- **`ui` tier:** 134 passed, up from 126.
- **Live Stop integration test** (the orchestrator merge changed): stopped
  in 0.6 s.
- **Real data, #3:** the real `ui/app.py` on a copy of the owner's
  never-redocked session `job_20261001_084546_3747f6` (rev 20). Load, then
  Run Docking, now stages the full 5-step plan (before: "nothing to
  redock"); Save stays blocked.
- **`ui` restarted:** healthy, HTTP 200, clean log.

Docs:
- `docs/GUI_GUIDE.md`: redock after stop/Load, undo number rule,
  overwrite safety, picker receptor lifecycle;
- `docs/STATE_PERSISTENCE_STRATEGY.md`: the "in memory only" limitation is
  replaced by the Load seeding, plus the merge rule, CLI save guard,
  overwrite and GUI undo refusal.

**Exit criteria:** every finding triaged — met; suites green — met; live GUI check of every Phase 13 control — met (owner's browser check,
2026-10-02).

### Stage 13.4 — Chat history drawn last — DONE (2026-10-01; owner's live-browser check passed 2026-10-02)

Review Stage R1's deferred altitude finding #1 (`docs/reviews/stage_13_r1.md`).
Approved plan: `C:\Users\radek\.claude\plans\from-last-review-can-cheeky-rabbit.md`.
The chat history was drawn at the top of the script, before most code that
posts a reply ran, so each reply source had its own workaround: a rerun after
a finished docking run, after a deferred geometry command, after every chat
message, after three reply-only button paths; and the "reply buttons must be
on_click callbacks" rule.

**What changed (`ui/app.py`):**
- `render_chat()` now only places the history container (and the chat
  input) and returns it. `_render_chat_history()` fills it at the end of the
  script, above the polling rerun. Anything that appends to `messages` during
  a run is shown in that run.
- Both bridges' completion handling moved out of the panels into
  `_process_bridges()` (`_process_docking_bridge()`,
  `_process_box_picker_bridge()`), called before the layout. It even runs
  before the sidebar, whose Load/Delete buttons can cut a run short. Its
  `picker_box_*`/`param_*` writes now happen before any widget exists. The
  picker's failure message (previously an inline `st.error`) goes through
  `_box_picker_error` and is shown once by `_render_box_picker()`.
- **Reruns removed (7):**
  - docking completion;
  - deferred geometry completion;
  - chat submit;
  - Run Docking with missing params;
  - redock "nothing to redock";
  - Save Session (both replies).
- **Reruns kept:** those that refresh *other* widgets already drawn this
  run: starting a run or redock (sidebar guards, Run/New/Reset states),
  "no steps need re-executing" (it wrote a revision the history panel
  already showed), sidebar Load/Delete, Stop, picker click/Discard, Reset.
- **The on_click rule** no longer exists for replies. Restore revision stays a
  callback because it rewrites already-drawn `param_*` keys. Save results stays
  one so the conflict buttons and block caption are fresh in the same run.
  Both comments now give those reasons.
- **`_PERSISTED_WIDGET_KEYS` stays.** It is still needed for the remaining
  early reruns (sidebar Load/Delete before every panel, Run Docking before the
  results panel's save fields) and for widgets that are only drawn in some
  runs (another input mode, picker sizes with no receptor). Its comment now
  says so.

**Found on the way:** with a pending geometry command, a failed receptor prep's
`st.error` was drawn and then immediately lost to the completion rerun. It now
shows (covered by the new test below).

**Tests:** 7 new AppTest functions (9 cases). Each asserts the reply shows in
the same run and that `ui/app.py` called no `st.rerun()` (recorded by a
`page_reruns` fixture). Cases: finished run (completed / cancelled / error),
deferred geometry success, failed prep (picker error + chat reply), chat
command, Run Docking with missing params, redock with nothing changed, Save
Session. All 9 fail against `db8ad95`'s `ui/` code and pass after. The
existing reply/persistence tests pass unchanged.
- **`ui` tier:** 143 passed, up from 134.
- **Full hermetic suite:** 826 passed / 17 skipped / 2 deselected,
  unchanged. The AppTest file skips there, since streamlit is only in the
  `ui` image.
- **`ui` restarted:** healthy, HTTP 200, clean log.
- **Real data:** I drove the real `ui/app.py` through AppTest inside the live
  `ui` container, with real MCP services and no fakes, on a copy of
  `job_20261001_113214_f98dda` (local files, completed). The copy and the
  prep job's folder were removed afterwards. Each reply showed in the same
  run, and `ui/app.py` made no rerun other than starting a job and the
  polling loop:
  - Load, then `show history`, Save Session, and
    `save results as s134_probe` (the bundle was written to disk);
  - a real redock with exhaustiveness set to 4, run to "Workflow completed
    successfully!" (7 s, 3 polls);
  - a fresh page with the real receptor, then "use protein center": a real
    fetch/prepare job, then "Protein center set to (21.856, 17.732, 9.243)"
    (1 poll).

**Found, not fixed (pre-existing, owner's call):** Save Session can never
say "No parameter changes to save." `_handle_save_session()` diffs the full
checkpoint against `_collect_form_params()`, which holds only the form's own
keys. `changed_parameter_keys()` counts a key present on one side only as
changed. So `protein_file`, `energy_range`, etc. always differ, and every
click writes a draft identical to the checkpoint and says "Parameters
saved". This is the same shape R1 fixed in the redock path (merge defaults
and params before diffing). `test_save_session_replies_without_rerun`
currently accepts either reply. Tighten it when this is fixed.
**Fixed 2026-10-02** — see the Phase 13 changelog ("Save Session never said
'No parameter changes to save'"); the test now expects exactly that reply.

**Exit criteria:** suites green — met; live check (chat message, finished run,
"use protein center" before any receptor is loaded, Save Session — each reply
appears without a second click) — met (owner, 2026-10-02).

### Stage 13.5 — Docking Box fields as the only box state — DONE (2026-10-01; owner's live-browser check passed 2026-10-02)

Review Stage R1's deferred altitude finding #2 (`docs/reviews/stage_13_r1.md`).
Approved plan: `C:\Users\radek\.claude\plans\plan-and-implement-from-shiny-dijkstra.md`.
The box was stored twice: in the six Docking Box fields (what gets docked) and
in the picker's own state (`picked_center`, `picker_box_x/y/z`,
`_box_picker_last_size`). Code copied values between them in both directions,
and three Phase 13 fixes plus R1 #1 were those copies drifting apart.

**Owner's UI decision (asked in planning):** the picker's "Box size X/Y/Z"
number inputs go; each axis keeps a − / + button pair that steps the Docking
Box field by 1 Å.

**What changed:**
- **`ui/app.py`, `_render_box_picker()`:** the viewer reads
  `_read_box_fields()` on every run.
  - A box size that isn't a positive number is passed as `None`. The
    component then draws its 20 Å fallback, and a caption says it's a
    placeholder.
  - The caption "Picked center" became "Box center", read from the fields.
- **Clicks:** the component returns its last click on every rerun. Each
  click now carries a `clickId` (`ui/components/mol_viewer/index.html`,
  `Date.now()`). The page applies a click only when the whole value differs
  from `_box_picker_last_click`, the one picker-specific key left, which is
  an event marker, not geometry.
  - `_apply_viewer_click()` writes `param_center_*`. If the size fields
    are unset, it also writes the 20 Å that was shown
    (`_PICKER_DEFAULT_BOX_SIZE`), as before.
- **Size buttons:** six buttons in one row ("X −" … "Z +", one row because
  Streamlit advises against nesting columns twice). Each is an `on_click`
  `_step_box_size(axis, delta)`, clamped at `_PICKER_MIN_BOX_SIZE`. An
  unset field steps from 20.
- **Removed:**
  - `_sync_picker_box_from_manual_inputs()` (with its R1 trigger comment),
    `_seed_picker_box_from_manual_inputs()` and
    `_mirror_box_to_manual_inputs()`;
  - their calls in `_apply_protein_geometry()`, `_process_box_picker_bridge()`
    and `_load_params_into_form()`;
  - the `on_change` sync on the six Docking Box inputs;
  - the resize mirror;
  - in `ui/session_state.py`: `_PICKER_BOX_DEFAULTS` (out of `init()` and
    `_PERSISTED_WIDGET_KEYS`). `clear_box_picker_state()` drops
    `_box_picker_last_click` instead of the old keys.

**Found on the way (both confirmed by a test failing on HEAD first):**
- **A typed center reverted to the last clicked atom.** After one click,
  the component kept returning that click. The picker re-applied it
  whenever it differed from its own copy of the center, which the typed
  value had just updated. Typing a center after any click was lost on the
  next run (`'4.000' == '7.5'`). The old test missed it because its fake
  viewer returned nothing.
- **A chat-parsed box never reached the viewer.** `apply_parsed_params()`
  wrote the fields but nothing synced the picker, so it kept drawing the
  old box.

**Tests:**
- `test_ui_app_helpers.py`: the 6 sync/seed tests were replaced by
  `_apply_viewer_click` / `_step_box_size` tests.
- `test_ui_apptest.py`:
  - picker, summary and typing tests rewritten to set the fields and assert
    on what the viewer was passed;
  - the resize test became a − / + test;
  - the below-minimum test became a placeholder test (4 cases) plus a
    small-positive-size case;
  - restore asserts the viewer draws the restored box;
  - `test_picker_box_size_survives_early_rerun_in_chat_column` was removed,
    because its state no longer exists;
  - new: typed center survives a click, same-atom re-click applies, chat box
    moves the viewer. The first and third fail against HEAD and pass after.
    The re-click one passes on HEAD only because HEAD re-applied every
    click, which was the first bug.
- `test_ui_session_state.py`: `clear_box_picker_state` keys.
- **`ui` tier:** 149 passed, up from 143.
- **Full hermetic suite:** 826 passed / 17 skipped / 2 deselected,
  unchanged.
- **`ui` restarted:** healthy, HTTP 200, clean log.

**Real data:** I drove the real `ui/app.py` through AppTest inside the live
`ui` container, with real MCP services and only the 3Dmol component stubbed.
- **Load receptor for box picking** for 6lu7 (a real fetch/prepare,
  `6LU7_prepared.pdb`): no box, placeholder caption.
- A click on atom N SER A 1 `[-32.073, 9.085, 33.695]`: fields
  `-32.073 / 9.085 / 33.695 / 20.000 ×3`, and the viewer draws the same.
- Y +, Z −: `20.000 / 21.000 / 19.000`, and the viewer follows.
- A center X typed as 7.5 stays 7.5 over two runs.
- A re-click on the same atom applies it again.
- Chat "use protein center": "Protein center set to (-25.544, 12.854,
  58.25)", and the fields and viewer match.
- The prep job's folder was removed afterwards.

**Exit criteria:** suites green — met; live browser check (click an atom,
type a center and see it stay, click the same atom again, − / +, a chat
message with coordinates moves the box) — met (owner's browser check,
2026-10-02, including the `clickId` re-click).

## Changelog (Phase 13 — unplanned fixes found during development)

- **"Current parameters" summary went stale after a visual box pick or
  resize (2026-10-01).** Trigger: user report during Stage 13.1's manual
  testing — selecting the protein center visually or changing the box
  size didn't update the summary table. Two root causes in
  `ui/app.py::_render_params_summary()`: (1) it preferred
  `params["center"]`/`params["box_size"]` (lists that only change on chat
  parsing or a run) over the Docking Box fields, which are what
  `_collect_form_params()` actually docks with and what the box picker
  writes (`_mirror_box_to_manual_inputs()`) — so once chat parsing had set
  a center, the summary kept showing it; (2) it rendered at the top of the
  panel, before `_render_box_picker()` mirrors a resize into the fields
  in the same run. Fix: the summary reads Center/Box from the Docking Box
  fields only, and is drawn into an `st.container()` placeholder created
  at the top of `render_parameters_panel()` but filled after
  `_render_docking_box()`; it also shows when only box fields are set.
  Files touched: `ui/app.py`, `tests/test_ui_apptest.py`. Verified: 3 new
  AppTest regression tests (stale parsed params, resize mirrored in the
  same run, visual atom-click pick via the viewer recorder's simulated
  return value) — all 3 fail against the pre-fix `ui/app.py` and pass
  after; `ui` tier 93 passed; `ui` container restarted, healthy, no
  exceptions in its logs.
- **Box picker went out of sync when the Docking Box fields were edited
  by hand (2026-10-01).** Trigger: user report right after the previous
  fix — typing a new center/size updated "Current parameters" but the
  "Pick Docking Box Visually" viewer kept showing the old box (and its
  next click/resize would have overwritten the typed values). Root cause:
  the picker keeps its own state (`picked_center`, `picker_box_x/y/z`,
  `_box_picker_last_size`) that every other writer already syncs via
  `_sync_picker_box_from_manual_inputs()`, but the six Docking Box
  `text_input`s never did. Fix: they now call that helper as `on_change`
  (a callback runs before the next script run, i.e. before the picker's
  widgets exist, so writing their keys is allowed). The helper now skips
  the box-size half when any edge is below the picker's `min_value`
  (new `_PICKER_MIN_BOX_SIZE`, also used by the picker's
  `number_input`s), since writing e.g. a half-typed "0.5" into those keys
  would raise. Files touched: `ui/app.py`, `tests/test_ui_apptest.py`,
  `tests/test_ui_app_helpers.py`. Verified: 3 new AppTest tests (typed
  center moves the picker box, typed size resizes it, a below-minimum
  size doesn't crash) + 1 helper unit test; the two sync tests fail with
  the `on_change` hooks stripped and pass with them; `ui` tier 97 passed;
  `ui` container restarted, healthy, no exceptions in its logs.
- **Redock of a Local Files / Batch session always failed, and would
  have docked stale ligands (2026-10-01).** Trigger: user report —
  changing only the ligand file and clicking Run Docking gave "Cannot
  redock — required parameters are missing: ligand_ids (required by
  'dock'), …, protein_id (required by 'visualize')". Confirmed against the
  real session on disk (`job_20261001_070721_e63ec0`, revision 7's
  `job.log` diff). Three root causes:
  (1) `rerun_planner.missing_required_params()` (shared by CLI + GUI) only
  accepted `protein_id`/`ligand_ids`, while `WorkflowParser` already treats
  `protein_file` / `ligand_files` / `ligand_folder` as satisfying them;
  (2) `PARAM_INVALIDATION_MAP` had no entries for those three file keys,
  so swapping ligand files would not rerun `get_input_files` /
  `prepare_ligands` and would have redocked the *old* prepared ligands;
  (3) the GUI's `_handle_redock_request()` diffed the raw form against a
  checkpoint written from `validate_workflow()`'s defaults-filled output,
  so every redock "changed" `energy_range`/`num_modes`/`population`/...
  to `None` (a bogus dock/visualize plan, and a checkpoint that dropped
  those defaults). Fix: new `REQUIRED_PARAMETER_ALTERNATIVES` in
  `workflow_definition.py`, honoured by `missing_required_params()`; the
  three file keys added to `PARAM_INVALIDATION_MAP` with the same targets
  as their ID counterparts; `_handle_redock_request()` applies
  `get_default_parameters()` first, the same way the validator does.
  Files touched: `services/llm_orchestrator/workflow_definition.py`,
  `services/llm_orchestrator/rerun_planner.py`, `ui/app.py`,
  `tests/test_rerun_planner.py`, `tests/test_ui_apptest.py`,
  `docs/SERVICE_SELECTION_AND_DEPENDENCIES.md` (invalidation matrix — also
  added the already-mapped `parallel`/`max_workers` rows it was missing).
  Verified: 7 new planner tests + 1 AppTest reproducing the exact report
  (Local Files session, ligand file swapped, Run Docking → plan is
  get_input_files/prepare_ligands/dock/visualize, defaults kept); the
  AppTest fails against the pre-fix code with the user's exact error
  message and passes after; full hermetic suite 788 passed / 17 skipped;
  `ui` tier 98 passed. Note for the existing session: its revision 7
  checkpoint was written before this fix (defaults dropped), so its next
  redock will also list those defaults as changed once — harmless, since
  the plan already reruns dock/visualize.
- **Docking Box (and other parameter) fields emptied after a successful
  docking run (2026-10-01).**
  - **Trigger:** user report after Stage 13.2. After a successful run, the
    center/box fields in Input & Parameters were blank, so continuing with a
    redock meant retyping them.
  - **Root cause** (confirmed in Streamlit 1.61's `script_runner.py` /
    `session_state.py`): a run cut short by `st.rerun()` is not a "premature
    stop". Its stale-widget cleanup still runs with only the widgets rendered
    so far, and it drops every other keyed widget's value. `init()` then
    re-seeds the empty `_WIDGET_DEFAULTS`.
  - **What triggered it:** `render_chat()`'s `st.rerun()` after a finished
    run, **added by Stage 13.1's chat-reply fix — a regression from that
    fix**. It runs in the chat column, before the parameters panel renders.
    The older post-chat-message `st.rerun()` has the same shape. Values typed
    or picked in the panel were lost (box, pH, exhaustiveness, ...). An RCSB
    session even fell back to Local Files mode (`input_mode`).
  - **Fix:** `ui/session_state.py::init()` re-assigns every key in the new
    `_PERSISTED_WIDGET_KEYS` (`_WIDGET_DEFAULTS` + `input_mode` +
    `revision_to_restore`) through `st.session_state` at the start of every
    run. Streamlit exempts values set during a run from that run's cleanup.
    This covers every early `st.rerun()`, not just the two found.
  - **Excluded:** the file uploaders (Streamlit refuses API sets) and the
    box picker's size inputs (they pass `value=`, and are re-synced from the
    Docking Box fields).
  - **Files touched:** `ui/session_state.py`, `tests/test_ui_apptest.py`.
  - **Verified:** a new parametrized AppTest (run completed / chat message;
    values typed via the widgets, as a user would) fails before the fix with
    the typed values lost, and passes after. It also asserts that no
    "Session State API" warning appears. `ui` tier: 117 passed. Full hermetic
    suite: 810 passed / 17 skipped. `ui` restarted, healthy, no errors in its
    logs.
- **Save Session never said "No parameter changes to save" (2026-10-02).**
  - **Trigger:** found in Stage 13.4 and left open for the owner, who then
    asked for the fix. Approved plan:
    `C:\Users\radek\.claude\plans\plan-and-implement-from-shiny-dijkstra.md`.
  - **Root cause:** `_handle_save_session()` diffed the checkpoint against
    `_collect_form_params()`, which holds only the form's own keys. The
    checkpoint is `validate_workflow()`'s defaults-filled output. Since
    `changed_parameter_keys()` counts a key present on one side only as
    changed, every click wrote a draft and said "Parameters saved". The
    draft it wrote also lacked those defaults.
  - **Found while planning, same handler:** with no change, an earlier draft
    was left on disk. `_resume_session()` prefers a draft, so after setting a
    field back and saving, the next Load brought the undone edit back.
  - **Fix (`ui/app.py`):**
    - a new `_params_as_checkpointed()`
      (`{**get_default_parameters(), **params}`) is shared with
      `_handle_redock_request()`; the R1 explanation moved into its
      docstring;
    - Save Session diffs and saves that dict, built from the form-updated
      `st.session_state.params`, the same input as the redock diff;
    - with no change, it calls `clear_draft_parameters()`.
  - **Files touched:** `ui/app.py`, `tests/test_ui_apptest.py`,
    `docs/GUI_GUIDE.md`, `docs/STATE_PERSISTENCE_STRATEGY.md`.
  - **Verified:**
    - Tests:
      - `test_save_session_replies_without_rerun` now expects exactly "No
        parameter changes to save." and no draft;
      - new: a real change saves a draft that keeps the defaults and is
        restored by Load;
      - new: the form set back to the checkpoint clears a stale draft, and
        Load shows the checkpoint.
    - All three fail against `fcd97fb` and pass after. The "real change"
      one was expected to pass on HEAD, but HEAD's draft had no defaults
      (`KeyError: 'energy_range'`).
    - `ui` tier: 151 passed. Full hermetic suite: 826 passed / 17 skipped /
      2 deselected.
    - `mcp-ui` restarted: healthy, HTTP 200, clean log.
    - **Real data:** the real `ui/app.py` driven through AppTest in the live
      `ui` container, on a copy of `job_20261002_085102_3e8235` (copy
      removed afterwards, source untouched):
      - Load, then Save: "No parameter changes to save.", no draft;
      - exhaustiveness 8 → 12, then Save: draft with exhaustiveness 12 and
        the defaults;
      - Load: the form shows 12;
      - set back to 8, then Save: "No parameter changes to save.", draft
        removed;
      - Load: 8.

### Future Work (Phase 13)

Deferred by Review Stage R1 (`docs/reviews/stage_13_r1.md`, "Deferred, with
triggers"), with a trigger comment at the fix site. (Two of R1's three
deferrals are done: chat history drawn before replies in Stage 13.4, box
geometry stored twice in Stage 13.5.)

- **`pending_changed_params` vs `parameters_ran()`** — two sources of truth
  for "have these parameters run"; Load seeds one from the other with a
  `CORE_PARAMS` over-approximation. Fix: record the parameters revision each
  completed run used and derive pending keys from it. Trigger comment:
  `workflow_state_manager.py`, `parameters_ran()`. Revisit when a third
  caller needs it, the two disagree in a real session, or the full rerun
  after a Load is a real complaint.

---

## Part 7 — Phase 14: Parallel docking defaults & transparency

> Drafted 2026-10-05 from the approved plan
> (`C:\Users\radek\.claude\plans\pasted-content-id-f00b-plan-a-vectorized-church.md`),
> summarized here per this file's "the plan file is the source of truth"
> convention. Follows `workplan_creation_guide.md`'s structure. Execution
> protocol unchanged: stop after every stage with the six-item checklist;
> never self-committed. This entry scopes the phase; the phase still gets
> its own planning pass before any of its code is written
> (`development_process_rules.md` §1).

**Context:** `ui/worker_cap.py::detect_moldina_worker_cap()` reads `moldina-runner`'s `limits.cpus` (currently 10) from `docker-compose.yml`. On any failure it silently falls back to the `ui` container's `os.cpu_count()`, which has no limit. The caption at `ui/app.py:1321-1325` then says "N CPU core(s) detected on this machine", which is wrong in both cases. The GUI's default worker count is the full cap (`ui/session_state.py:30`). The best worker count (~4–5) was measured under `cpus: '4'` / `4G`; the limits are now `10` / `8G`, and memory per worker has never been measured.

**Decisions already made (2026-10-05):**
- Item 1 is pure code. Item 2's code change waits on the owner's benchmark numbers.
- Benchmark Moldina here. Phase 15 adds a Vina row to the same table.
- Default worker count is `min(measured best, cap)`, kept in checked-in config, not a magic number.

**Critical findings:**
1. The bare `except Exception: pass` in `worker_cap.py` is a band-aid catch (rules §6): it hides *why* the fallback happened. *Resolution (14.1):* catch the specific failures (`OSError`, `yaml.YAMLError`, `KeyError`, `TypeError`, `ValueError`) and return an explicit result with a reason. Startup still never fails because of this check.
2. Doc drift: `docs/BATCH_DOCKING.md:147` cites `ui/session_state.py:_detect_moldina_worker_cap()`. It actually lives in `ui/worker_cap.py::detect_moldina_worker_cap`. *Fix in 14.1.*
3. `DETECTED_CPU_COUNT` is a misleading name for "the docking service's worker cap". *Resolution:* rename it in the same pass and grep the tests.
4. `benchmark_docking.py` doesn't sample memory, and "run `docker stats` by hand" is a throwaway step (rules §6). *Resolution (14.2):* add a `--sample-stats` option.
5. The cap ignores per-ligand `cpu` (workers × cpu can exceed the quota). Harmless today because the GUI pins `cpu=1`, but it becomes real in Vina mode. *Resolution:* Phase 15, finding 3.

### Stage 14.1 — Worker-cap source & honest caption — DONE (2026-10-05)
Planning pass: `C:\Users\radek\.claude\plans\do-planning-pass-for-calm-blossom.md`.
- `ui/worker_cap.py::detect_moldina_worker_cap()` now returns a frozen dataclass `WorkerCap(cap, source: "compose" | "fallback", reason)`. The bare `except Exception` is gone. The file read catches `FileNotFoundError` / `OSError` / `yaml.YAMLError`, the key lookup catches `KeyError` / `TypeError`, the conversion catches `TypeError` / `ValueError`, and a non-positive limit is a plain value check. Each path returns its own reason. `import yaml` moved to module level: PyYAML is a base-image dependency, so a missing one should fail loudly, not show up as a "fallback".
- New pure helper `describe_worker_cap(wc) -> (warning | None, caption)` holds the GUI text, so it is unit-tested without Streamlit. Normal case: caption "Docking service is limited to N CPUs (docker-compose.yml). Running many ligands in parallel increases memory usage — …". Fallback: `st.warning` "Couldn't read the docking service's CPU limit from docker-compose.yml; showing this machine's core count instead. The real limit may be lower. (<reason>)", followed by the memory caption.
- `DETECTED_CPU_COUNT` was renamed to `WORKER_CAP` (it holds the `WorkerCap`) in `ui/session_state.py` and `ui/app.py`. The planning pass found one more call site, `tests/test_ui_session_state.py`, which now uses `WORKER_CAP.cap`.
- Doc drift fixed in `docs/BATCH_DOCKING.md` and also in `docs/DOCKING_PARAMETERS.md`, which the planning pass found citing the same stale `ui/session_state.py:_detect_moldina_worker_cap()`. Both now describe the fallback warning.
- Tests:
  - `tests/test_worker_cap.py` was rewritten to the dataclass: 13 detection paths (success, fractional, missing file, invalid YAML, empty file, missing service, no limit, `deploy: null`, 0, negative, non-numeric, `cpu_count()` → None, real repo compose → `source == "compose"`) and 2 `describe_worker_cap` cases.
  - `tests/test_ui_apptest.py` has two new cases: the compose caption, and the fallback warning with its reason plus `max == cap`. The fallback test also `setitem`s `_WIDGET_DEFAULTS["param_max_workers"]`, because that default is frozen at import from the real cap (10), and a default above the patched max makes `st.number_input` raise.
- Verified: the `ui` tier (`docker compose run --rm --no-deps ui python -m pytest -m "not integration"`) gave 947 passed. Its one failure, `test_llm_orchestrator.py::TestIntegration::test_full_workflow_mock`, is the `ui` service's read-only `/workspace` mount and is unrelated. That test passes in the hermetic run: 833 passed in `mcp-docking-base` with a writable mount. Real data, in the live `mcp-ui` container: the real compose gives `WorkerCap(cap=10, source='compose')`, and a missing file gives `WorkerCap(cap=20, source='fallback', reason='docker-compose.yml not found at …')`. That fallback number is 2× the real limit, which the old code would have shown silently. The browser check of the caption after `docker compose restart ui` is left to the owner, because restarting `ui` kills any GUI-driven run in progress.

### Stage 14.2 — Benchmark memory sampling — DONE (2026-10-05)
Planning pass: `C:\Users\radek\.claude\plans\can-you-plan-and-effervescent-tome.md`.
- `benchmark_docking.py` gained `--sample-stats` and `--stats-interval` (default 1.0 s).
  - Pure parsers: `parse_size_to_bytes()` handles binary and decimal units, and `parse_stats_line()` parses `"<used> / <limit>|<cpu>%"`. Both raise `ValueError` on malformed input, including docker's `--` for a stopped container.
  - `summarize_samples()` reports peak and mean memory, peak memory per worker, and peak and mean CPU%. With no samples it returns only `{"n_samples": 0}`, never made-up zeros.
  - `read_container_stats()` is the `docker stats` subprocess boundary.
  - `ContainerStatsSampler(container, interval)` is a context manager running a daemon thread. Only the known failures (`OSError`, `TimeoutExpired`, `RuntimeError`, `ValueError`) are caught; they are counted in `errors` with `last_error` and printed per configuration. Any other exception is a bug and is not swallowed. The container name is a parameter, so Stage 16.0 can point it at `mcp-ui`.
- **Design decision found in planning:** the idle runner sits at about 37 MiB, so peak memory per worker is `(peak − idle baseline) / min(workers, ligands)`. The baseline is one sample taken before the first configuration; if it can't be read, the script exits with a clear message instead of reporting meaningless numbers. Configurations that fail are sampled too, because a memory-pressure failure is exactly when the numbers matter. Each `docker stats --no-stream` call takes about 1–2 s, so peaks are sampled lower bounds; the output and the docs say so.
- Table: three columns (`peak MiB`, `mean MiB`, `MiB/worker`), shown only with the flag. JSON: each row gains `stats`, and the top level gains `container_name`, `stats_interval` and `idle_mem_bytes`. Without the flag, the output is unchanged.
- Host `python3` (3.12.10, `requests` 2.32.3) runs the script as is. The docstring examples said `python`, which is Python 2 in Git Bash. They now say `python3`, and the docstring lists the prerequisites (Python 3.8+, `requests`, repo root, `docker` on PATH).
- Tests: a new `tests/test_benchmark_docking.py` with 30 cases covering units, the real captured live line, malformed lines, the summary math (idle subtraction, clamp at 0), the sampler collecting until stopped, counted failures with their reason, an unexpected exception not being swallowed, and table formatting.
- Docs: `docs/BATCH_DOCKING.md` adds a `python3 … --sample-stats` example and explains what memory per worker means and its limits.
- Verified:
  - Hermetic suite (`script-runner --no-deps`): 863 passed. `ui` tier: 978 passed. Both are the 14.1 counts plus the 30 new tests.
  - Real smoke run, `python3 benchmark_docking.py --job-id job_20261001_071808_ee7e7d --num-ligands 2 --worker-counts 2 --sample-stats`: idle 37.4 MiB. Sequential: 6.2 s, peak 406.8 MiB, 369.4 MiB/worker. `parallel_2`: 4.2 s, 1.47×, peak 622.0 MiB, 292.3 MiB/worker. Only 2–3 samples per configuration, so these are smoke numbers, not the 14.3 baseline.
  - The smoke run's `_benchmark_45d2d5ba/` was deleted afterwards.

**Exit met:** tests are green, and the smoke run printed the memory columns.

### Stage 14.3 — Measured default & recorded numbers — DONE (2026-10-05)
Planning pass: `C:\Users\radek\.claude\plans\can-you-plan-and-effervescent-tome.md` (14.3 revision).
- **Owner decision in planning:** I ran the benchmark myself instead of the owner, on `job_20261001_071808_ee7e7d`, which the owner confirmed is representative. 50 ligands, worker counts 2,4,6,8,10, `--sample-stats`. The decision rule was fixed before the run: default = the smallest worker count within 5% of the fastest wall clock, plus a memory check against `limits.memory`.
- **Result** (`cpus: '10'`/`8G`, cgroup budget 10.00 cores, idle 37.6 MiB, 300/300 dockings succeeded, 0 failed memory samples):

  | Workers | Wall clock | Speed-up | Peak memory | Peak memory/worker |
  |---|---|---|---|---|
  | 1 | 113.8 s | 1.00× | 647.6 MiB | 610.1 MiB |
  | 2 | 58.4 s | 1.95× | 1260.5 MiB | 611.5 MiB |
  | 4 | 30.8 s | 3.69× | 2233.3 MiB | 548.9 MiB |
  | 6 | 26.3 s | 4.32× | 3293.2 MiB | 542.6 MiB |
  | 8 | 24.3 s | 4.68× | 3809.3 MiB | 471.5 MiB |
  | 10 | 23.4 s | 4.86× | 4963.3 MiB | 492.6 MiB |

  Applying the rule: 8 workers (24.3 s ≤ 24.6 s threshold) is the measured best. The memory check passes: 37.6 + 8 × 612 MiB ≈ 4.8 GiB < 8 GiB. Scaling is near-linear up to 4 workers and flattens after, so 8 buys about 27% over 4 for about 1.6 GiB more memory. These ligands are fast (about 2.3 s each), so slower ligands may scale differently; the docs say so.
- The raw JSON is kept in the repo at `docs/benchmarks/2026-10-05_moldina_cpus10_mem8g.json`, so R1 can re-check the table against it. The run's `_benchmark_e5bce045/` output was deleted.
- `ui/worker_cap.py`:
  - `MEASURED_BEST_WORKERS = 8` and `MEASURED_PEAK_MIB_PER_WORKER = 612` (worst per-worker figure, rounded up). Their comment names the date, the limits, the JSON, the docs table and the rule.
  - `default_worker_count(wc)` = `min(best, cap)`.
  - The `describe_worker_cap()` caption gains "Benchmarked best: 8 workers (up to ~612 MiB memory each; see docs/BATCH_DOCKING.md)." in both the compose and fallback paths.
- `ui/session_state.py`: the `param_max_workers` default is `default_worker_count(WORKER_CAP)`. Session loads still clamp to the cap.
- Tests:
  - `test_worker_cap.py`: `default_worker_count` below, equal to and above the cap; the fallback cap; the measured text in both captions.
  - `test_ui_session_state.py`: the init default is `min(best, cap)`.
  - `test_ui_apptest.py`: the compose caption shows the measured best, and the rendered widget value equals the default. Both worker-cap AppTests now pin `_WIDGET_DEFAULTS` from `default_worker_count`, so they don't depend on the real compose file.
- Docs:
  - `BATCH_DOCKING.md`: a new "Benchmark baseline (2026-10-05)" section with the table, the probe, the workload, the command, the JSON link and the rule. The GUI paragraph now separates the cap from the default.
  - `DOCKING_PARAMETERS.md`: the GUI default.
  - `DOCKER_DEPLOYMENT.md`: re-benchmark after changing the limits.
  - The `README.md` tree entry and the `session_state.py` comment.
- Verified: hermetic suite 869 passed and `ui` tier 985 passed (14.2's counts plus the new tests). In the live `mcp-ui` container: `WorkerCap(cap=10, source='compose')` → default 8, with the caption above. The browser check after `docker compose restart ui` is left to the owner, as in 14.1.

**Exit met:** the numbers are in the docs, the default comes from them, and the tests are updated and green.

### Review Stage R1 — covers 14.1–14.3 (Phase 14 Tier-3), widened to 13.4/13.5 — DONE (2026-10-05)
Planning pass: `C:\Users\radek\.claude\plans\plan-and-do-phase-memoized-waffle.md`. Report: `docs/reviews/stage_14_r1.md`.

**Scope and method.**
- **Scope:** `db8ad95..41e1ed3`. Besides 14.1–14.3, this covers three commits that had shipped after Phase 13's R1 without review: Stage 13.4, Stage 13.5 and the Save Session "no changes" fix (`b1ff2d2`). That gap was named and closed per rules §4, and the owner chose the wider scope.
- **Passes:** `/code-review` (high), `/simplify` (four angle agents), an exception-handling pass, and a re-check of the benchmark numbers against the JSON.

**Correctness: 11 findings, 10 fixed, 1 accepted as risk.**
- **Fixed:**
  - **Poll race (13.4):** a job finishing during a script run was never handled until the next click. The page now polls once more after a bridge that was running at the top of the run.
  - **Benchmark timing (14.2):** wall clock included the stats sampler's shutdown, up to one `docker stats` call. The new `run_timed()` takes the time before the sampler stops. The 50-ligand benchmark was re-run: 8 workers / 612 MiB still hold, now on evidence that isn't biased.
  - **− / + on an unset box size (13.5):** the button seemed dead. It now fills in the placeholder on all three axes.
  - **Click on an undrawable box (13.5):** a click on `0, 20, 20` docked a box other than the one shown. `_drawable_box_size()` is now the one test for render, click and step, and the placeholder is passed to the viewer from Python.
  - **Compose parsing (14.1):**
    - `.inf`, NaN and non-UTF-8 files no longer crash startup.
    - `cpus: '0.5'` gives 1 instead of falling back to the whole machine.
    - A limit above the host's cores is clamped to them, the same rule the server uses.
  - **Caption (14.3):** it named "8 workers" whatever the limit. It now names the 10-CPU conditions when the cap differs (`MEASURED_AT_CPUS`).
  - **Smaller fixes:** two stale `render_chat()` comments, a duplicated sampler exception tuple (now `STATS_ERRORS`), and "1 CPUs".
- **Accepted as risk:** `--stats-interval 0`, and one idle baseline per run.

**Quality: 9 fixed, 3 deferred with triggers, 8 declined.**
- **Fixed:**
  - Single-reply bridge handling.
  - `_sync_form_into_params()`.
  - The benchmark loop on the sampler's context manager.
  - Test-helper dedup: `_prep_done_bridge()`, and the two copied tests folded back into their originals.
  - "sampled peak" wording instead of "up to".
  - New: `TestMeasuredConstantsMatchBenchmark` re-derives `MEASURED_BEST_WORKERS` and `MEASURED_PEAK_MIB_PER_WORKER` from both benchmark JSONs.
- **Deferred:** see Future Work below.
- **Exception pass:** clean.

**Benchmark re-check.**
- All table cells match the JSON.
- The idle baseline is 37.6 MiB, not 37.5; corrected in `BATCH_DOCKING.md` and in 14.3 above.
- The re-run is kept as `docs/benchmarks/2026-10-05_moldina_cpus10_mem8g_r1_rerun.json`, with a paragraph in `BATCH_DOCKING.md`.

**Verified.**
- 25 new or changed regression tests fail on `41e1ed3` and pass with the fixes.
- Hermetic suite: 887 passed. `ui` tier: 1007 passed.
- Real data in the live `mcp-ui` container: the real compose gives cap 10 → default 8. Temporary compose files: `0.5` → 1, `4` → 4 with the conditions note, `64` → 20 (this host's cores).
- The owner's browser check of the 14.1–14.3 caption and default passed (2026-10-05). The fixes to the box − / + and the poll in `ui/app.py` take effect after `docker compose restart ui`; that click-through is the owner's.

### Changelog (Phase 14 — unplanned fixes found during development)

- **2026-10-05 — orchestrator tests wrote into the repo (found in Stage 14.1).**
  - *Trigger:* Stage 14.1's full `ui`-tier run failed `tests/test_llm_orchestrator.py::TestIntegration::test_full_workflow_mock` with `OSError: [Errno 30] Read-only file system`. The test used `WorkflowOrchestrator(output_base="./test_output")`, so it wrote a job log and results into the repo, and the `ui` service mounts the repo read-only.
  - *Leftover state:* in writable runs it passed but left `test_output/test_integration/` behind, which had been there since 2026-08-01. That breaks rules §3's "leave no trace".
  - *Fix:* that test and the three `TestWorkflowOrchestrator` construction tests (`test_init`, `test_orchestrator_default_service_urls_match_workflow_definition`, `test_orchestrator_service_urls_allow_env_override`) now use `tmp_path`, like the rest of the file. The leftover `test_output/` (`job.log`, `workflow_results.json`) was deleted. The `test_output/*` entry in `.gitignore` stays, because `script-runner` still writes there by design (CHANGELOG).
  - *Files:* `tests/test_llm_orchestrator.py`.
  - *Verified:* in the `ui` container (read-only repo), `test_llm_orchestrator.py` gave 54 passed and the full `-m "not integration"` run gave 948 passed, 12 skipped. The hermetic run (`mcp-docking-base`, writable mount) gave 833 passed. `test_output/` was not recreated.

### Future Work (Phase 14)

- **Adaptive concurrency / auto-tuned worker count** (from the parallel-docking follow-up list): back off when ligands time out or fail under memory pressure, or suggest a default from a short auto-benchmark. Revisit if the measured default from Stage 14.3 proves wrong for real batches.
- **Ask moldina-runner for its worker cap instead of parsing `docker-compose.yml`.** From Review Stage R1, deferred altitude finding #1 (`docs/reviews/stage_14_r1.md`).
  - *Trigger comment:* `ui/worker_cap.py`, the `detect_moldina_worker_cap()` docstring.
  - *When:* moldina-runner no longer runs on this host with this compose file (a remote/HPC runner, a renamed service).
  - *Fix:* an MCP-reported effective worker count, with the compose read kept as the fallback. That needs a cross-service review.
- ~~**Normalize parameter defaults in the shared diff, not at each GUI call site.**~~ **Done (2026-10-06)** in Phase 15's Review Stage R1 (`docs/reviews/stage_15_r1.md`, Quality #1): the trigger fired in substance, and `WorkflowStateManager` plus `compute_changed_params()` now fill defaults via `with_default_parameters()`.
- **Exact peak memory per benchmark configuration via cgroup `memory.peak`.** From Review Stage R1, deferred altitude finding #5.
  - *Trigger comment:* `benchmark_docking.py`, the `ContainerStatsSampler` docstring.
  - *When:* the per-worker memory figure starts deciding a limit (e.g. a memory-based worker cap) rather than a caption.
  - *Fix:* hold `memory.peak` open in a `docker exec` per configuration; reset it at the start and read it at the end.

---

## Part 8 — Phase 15: Selectable docking algorithm (Moldina PSO | Vina)

> Drafted 2026-10-05 from the approved plan
> (`C:\Users\radek\.claude\plans\pasted-content-id-f00b-plan-a-vectorized-church.md`),
> summarized here per this file's "the plan file is the source of truth"
> convention. Follows `workplan_creation_guide.md`'s structure. Execution
> protocol unchanged: stop after every stage with the six-item checklist;
> never self-committed. This entry scopes the phase; the phase still gets
> its own planning pass before any of its code is written
> (`development_process_rules.md` §1).

**Context:** docking always runs the `moldina` binary with `--search_alg_PSO --population N`. That same binary runs the classic Vina Monte Carlo search when `--search_alg_PSO` is omitted (owner, 2026-10-05). So a "Vina" option needs no new binary, Dockerfile change or config-file change: `center.txt` (center/size only) is valid in both modes. Only the command-line flags change. The new parameter must flow everywhere `box_size` does.

**Decisions already made (2026-10-05):**
- Vina mode uses the committed `Moldina/moldina` binary without `--search_alg_PSO` and `--population`. No Vina 1.2.x binary.
- Scope: the algorithm switch plus shared parameters only. Vina-only options (scoring function, seed) go to Future Work.
- Same container. Service, env var and log names (`moldina-runner`, `MCP_MOLDINA_RUNNER_URL`, `*_moldina_output.log`) stay. Renaming them is Future Work.
- Parameter `docking_algorithm` ∈ {`"moldina"`, `"vina"`}, default `"moldina"`. GUI labels: "Moldina (PSO)" and "Vina (Monte Carlo)".
- Benchmark: add `--docking-algorithm` and record a Vina row in Phase 14's table.

**Critical findings (from tracing the code and upstream `main.cpp`):**
1. **Vina mode means Vina 1.1.2-era search, not Vina 1.2.x.** Upstream Moldina is forked from Vina 1.1.2. The committed binary reports `AutoDock Vina 207916a-mod`, and its exact source commit is unknown (`Moldina/README.md`). *Resolution (15.1):* run non-PSO mode for real on the committed binary before building on it, and state in the docs exactly what "Vina" means here.
2. **PSO probably ignores `--exhaustiveness` and `--cpu`.** Upstream `do_search_PSO` doesn't read them, but this hasn't been confirmed on our binary. The GUI's Exhaustiveness field may do nothing in Moldina mode today. *Resolution (15.1):* compare PSO timing with exhaustiveness 1 vs 16 and cpu 1 vs 4. If confirmed, the GUI captions, docs and LLM prompt say these apply to Vina only.
3. **In Vina mode, `cpu` really matters** (Monte Carlo is multithreaded). The server clamps `cpu` and `max_workers` separately against the quota, so workers × cpu can oversubscribe it. *Resolution (15.1):* the server clamps workers to `quota // cpu`. 15.3 adds a "CPUs per ligand" field, enabled only for Vina, and the GUI's worker max becomes `cap // cpu`.
4. **A new parameter missing from `PARAM_INVALIDATION_MAP` triggers no redock** (`rerun_planner` uses `.get(param, set())`, pinned by `test_unknown_param_yields_empty`). *Resolution:* map `docking_algorithm` to `{dock, visualize}`.
5. **The MCP server calls `handler(**arguments)`** (`common/mcp_base.py:191`). If the orchestrator sends the new argument before the server accepts it, the call fails with a TypeError. The server code is baked into the `moldina-runner` image. *Resolution:* change both sides in the same stage and rebuild the image. This is an MCP tool signature change, so a Cross-Service Compatibility Review is triggered (rules §5).
6. **CLI routing pitfall:** `_deterministic_intent` sends anything starting with `dock|run|rerun|execute` to `rerun_steps` (`workflow_llm_parser.py:598`), so "dock with vina" would rerun instead of switching. *Resolution (15.2):* add a deterministic `detect_docking_algorithm_command()`, checked before the rerun prefix (CLI) and before LLM parsing (GUI). This mirrors Phase 12's geometry detector.
7. **LLM values are never type-checked or checked against allowed values.** *Resolution:* `workflow_parser.get_parameter_issue()` normalises aliases (vina / autodock vina / monte carlo → `vina`; moldina / pso → `moldina`) and rejects anything else with a clear message. Add the field and its allowed values to all four LLM prompts (`SYSTEM_PROMPT`, `_FOLLOWUP_SYSTEM_PROMPT`, `extract_updates_with_llm`, `_EXTRACT_PARAM_UPDATES_FROM_COMMAND_SYSTEM`).
8. **A validator-filled default would reset the GUI selector after every chat message.** This is the same trap `load_session_params()` documents for `parallel`. *Resolution:* apply `docking_algorithm` to the widget only when the user explicitly set it, or when loading a session.
9. **Old sessions have no `docking_algorithm` key.** `_params_as_checkpointed()` merges defaults, so they read as `"moldina"` with no bogus diff. *Resolution:* pin this with a test.
10. **The results don't record which algorithm produced them.** *Resolution:* add `docking_algorithm` to the dock result dict and to `parameters.txt` (whose header says "Moldina run parameters", and which hard-codes `search_alg_PSO`). Show it in the results panel and in the comparison table.
11. **Doc drift:** `Moldina/README.md` and `docs/MOLDINA_DOCKING.md` cite `github.com/psa-lab/Moldina`. The owner names `github.com/It4innovations/moldina-multiple-ligand-molecular-docking-over-autodock-vina`. *Fix in 15.1.* Also, `common/schemas.py::DockingSpec` (`num_modes=9`) is used only by its own test. Note it in Future Work; don't extend it.

**Module interchange contracts:** `run_docking` gains an optional `docking_algorithm` argument (default `"moldina"`, so the change is additive). The dock result gains a `docking_algorithm` key, and `parameters.txt` records it. `workflow_results.json` and checkpoints gain the key. Old files without it read as `"moldina"`.

### Stage 15.1 — Runner, MCP tool, orchestrator, definitions — DONE (2026-10-05)
Planning pass: `C:\Users\radek\.claude\plans\can-you-start-the-modular-lark.md`.
- New `common/docking_algorithm.py` is the one definition both containers share: `DOCKING_ALGORITHMS = ("moldina", "vina")`, `DEFAULT_DOCKING_ALGORITHM`, and `normalize_docking_algorithm()`. It matches case-insensitively, treats `-`/`_` as spaces, and maps `pso` / `moldina (pso)` → `moldina` and `autodock vina` / `monte carlo` / `vina (monte carlo)` → `vina`. Anything else gives `None`.
- `services/moldina_runner/__init__.py`:
  - The pure `_build_docking_command()` adds `--population N --search_alg_PSO` only for `moldina`. The shared flags are identical in both modes.
  - `run_moldina_docking(docking_algorithm="moldina")` normalises the value. An unknown one raises `ValueError` before any file is written.
  - Workers are clamped to `_detect_effective_cpu_count() // cpu` (finding 3).
  - `parameters.txt` now starts with `# Docking run parameters` and `docking_algorithm = …`, and lists `population`/`search_alg_PSO` only for PSO.
  - The result dict gains `docking_algorithm`.
- `server.py`: new handler argument and tool parameter, and an algorithm-neutral description; `population` is captioned PSO-only. `orchestrator.py` passes `params.get("docking_algorithm", "moldina")` and logs it.
- `workflow_definition.py`: default `"moldina"`, and `PARAM_INVALIDATION_MAP["docking_algorithm"] = {dock, visualize}` (finding 4).
- `workflow_parser.py`:
  - Recognised aliases are normalised in place by `validate_workflow()` and `update_parameters()`.
  - `get_parameter_issue("docking_algorithm")` returns `"invalid"` for anything else.
  - When `dock` is planned, an invalid value lands in `missing_required` with the prompt "Docking algorithm 'X' is not recognised. Use 'moldina' (PSO) or 'vina' (Monte Carlo)." (No change to `REQUIRED_PARAMETERS_BY_STEP`.)
  - The workflow summary shows `Docking Algorithm:`.
- `benchmark_docking.py`: `--docking-algorithm {moldina,vina}`. `population` is sent only for moldina. The header and the JSON record the algorithm.
- Tests:
  - New `tests/test_docking_algorithm.py`: aliases and rejects.
  - New `TestDockingAlgorithm` class in `tests/test_moldina_runner.py`: command per mode, shared flags identical, default PSO and `parameters.txt` contents, Vina end to end, alias, unknown raises with nothing run or written, and workers = `quota // cpu` for cpu 1/2/4/8.
  - `test_rerun_planner.py`: the map row. `test_workflow_definition.py`: the default.
  - New `TestDockingAlgorithmParameter` class in `test_llm_orchestrator.py`: default, alias, invalid → missing plus prompt text, ignored when not docking, `update_parameters` normalises and clears missing, summary, and the orchestrator passes the value to `run_docking` (default and vina).
  - `test_benchmark_docking.py`: population only for PSO.
- **Finding 1 — resolved, differently than assumed.** The committed binary reports `AutoDock Vina aea4fd5-mod`, not `207916a-mod`. Its options (`--scoring vina|vinardo|ad4`, `--batch`, `--autobox`, `--max_evals`, `--min_rmsd`, `--write_maps`) and its Vina-mode output format are Vina **1.2.x**'s. So "Vina mode" is Vina 1.2.x's Monte Carlo search inside the Moldina fork, not 1.1.2. Documented in `docs/MOLDINA_DOCKING.md § Vina mode` (see the Changelog for the binary's provenance).
- **Finding 2 — confirmed with numbers** (6lu7/ATP, box 22 Å at `[-10.8, 12.5, 68.9]`, direct `moldina` runs in `mcp-moldina-runner`):

  | Mode | Setting | Time | Best (kcal/mol) |
  |---|---|---|---|
  | PSO | exh 1 / 8 / 16, cpu 1 | 3.4 / 2.5 / 2.7 s | -4.2 / -4.3 / -4.0 |
  | PSO | exh 8, cpu 4 | 2.9 s | -4.8 |
  | Vina | exh 2 / 8, cpu 1 | 33.7 / 106.1 s | -5.49 / -5.80 |
  | Vina | exh 8, cpu 4 | 33.7 s | -5.79 |

  PSO ignores `exhaustiveness` and `cpu`, and its log header doesn't print exhaustiveness at all. Vina scales with both. The docs (`DOCKING_PARAMETERS.md`, `MOLDINA_DOCKING.md`, `API.md`, the MCP tool captions) now say so. The GUI captions and the LLM prompts follow in 15.3/15.2.
- Docs: `MOLDINA_DOCKING.md` (new "Vina mode" section, API examples, the URL fix → `github.com/It4innovations/moldina-multiple-ligand-molecular-docking-over-autodock-vina`), `DOCKING_PARAMETERS.md` (new parameter section; cpu/exhaustiveness/population marked per mode; the clamp; quick reference), `API.md` (parameter, result key; the table also gained the missing `parallel`/`max_workers` rows), `BATCH_DOCKING.md` (the clamp, the benchmark flag), `SERVICE_SELECTION_AND_DEPENDENCIES.md` (invalidation matrix row), `Moldina/README.md` (URL, provenance — see the Changelog).
- Verified:
  - Hermetic suite: `docker compose --profile dev run --rm --no-deps -e SERVICE_HOST=host.docker.internal script-runner python -m pytest tests/` gave 941 passed, 7 skipped. That includes `test_docking_stop_integration.py` against the rebuilt live runner, which before the rebuild failed exactly as finding 5 predicted: `run_docking_handler() got an unexpected keyword argument 'docking_algorithm'`.
  - `ui` tier (`docker compose run --rm --no-deps ui python -m pytest tests/test_ui_*.py`): 158 passed.
  - Real data: `benchmark_docking.py --job-id job_20261001_082020_41a1dc --num-ligands 1 --worker-counts "" --center -10.8 12.5 68.9 --box 22 22 22 --docking-algorithm {moldina,vina}` docked successfully in both modes: PSO 3.1 s, best -4.3; Vina 100.7 s, best -5.792 (15 modes each). `parameters.txt` is per mode as above. `_parse_moldina_stdout()` reads Vina mode's 3-decimal table correctly.
  - Cross-service check: `nlp_orchestrator.py "Download protein 6lu7 and ligand ATP, prepare them, and dock …"` against the live stack completed (`job_20261005_125346_9f9ec0`). Its dock result and `parameters.txt` record `docking_algorithm = moldina`, best -4.4.

### Stage 15.2 — Chat & CLI — DONE (2026-10-05)
Planning pass: `C:\Users\radek\.claude\plans\plan-and-implement-stage-composed-hejlsberg.md`.
- `workflow_llm_parser.py`:
  - New `detect_docking_algorithm_command()` returns `{"algorithm", "rerun"}`. It is pure regex, anchored over the whole command, and canonicalises through `normalize_docking_algorithm()`.
  - The shapes it accepts are `use|switch to|change to <alg>`, `set|change|switch [the] [docking] algorithm [to|=|:] <alg>` / `set docking_algorithm <alg>`, and `(re)dock|(re)run|execute [it|docking] [again] with|using <alg>` (with `rerun=True`).
  - `_deterministic_intent()` returns the new `set_docking_algorithm` intent before the rerun prefix (finding 6), so `split_command_sequence` now splits "use vina and rerun". Unknown names ("use gnina") don't match.
  - The four prompts gained `docking_algorithm` and its two values. `SYSTEM_PROMPT` also says exhaustiveness/cpu are Vina-only and population is PSO-only (finding 2).
- `nlp_orchestrator.py`:
  - `_handle_set_docking_algorithm()` is a no-op when the algorithm is already in use, and otherwise persists via `_persist_parameter_updates`.
  - The `set_docking_algorithm` dispatch branch: "dock with …" goes straight to the rerun plan. The `rerun_steps` body moved into the shared `_rerun_pending()`.
  - `_handle_update_parameters()` normalises an LLM-extracted algorithm, or drops an unknown one with a message (finding 7 for the CLI path).
  - The help text lists the new commands.
- `ui/app.py`:
  - `_on_chat_submit` runs the detector after the geometry check and before the LLM, and replies "Docking algorithm set to **Vina (Monte Carlo)**…". It switches only; Run Docking applies the change, and run/redock already diff `params["docking_algorithm"]`.
  - The LLM path applies `docking_algorithm` only when that turn's parse named it, so the validator's default and the prior turn's merged value never reset a chosen algorithm (finding 8 for the params dict; 15.3 does the widget). An explicit value is echoed as `- Algorithm: …`.
- `common/docking_algorithm.py`: new `DOCKING_ALGORITHM_LABELS` (shared by the CLI and GUI replies, and by the 15.3 selector). The docstring's "Vina 1.1.2-era" was corrected to 1.2.x (finding 1).
- Tests:
  - `test_session_intents.py`: 29 positive and 18 negative detector phrasings, classification without an LLM call, "dock"/"rerun docking"/"dock 6lu7 with ATP" still → `rerun_steps`, and chain splitting.
  - `test_nlp_orchestrator.py`: the handler (persist, no-op on the same algorithm). Real interactive-loop dispatch: "dock with vina" + `y` → `execute_workflow(["dock", "visualize"], docking_algorithm="vina")`; "use vina" only hints; "use vina" then "rerun" → dock/visualize. Alias normalised; an unknown algorithm dropped while other updates still apply.
  - `test_ui_app_helpers.py`: the chat command skips the LLM and replies. A follow-up turn and a first parse without the key keep `vina`. An explicit LLM value is applied and echoed.
- Docs: `LLM_ORCHESTRATION.md` (new "Set docking algorithm" section).
- Verified:
  - Hermetic suite: 1003 passed, 8 skipped (7 + `test_docking_stop_integration.py`, which skips when the runner is unreachable by service name).
  - `ui` tier: 162 passed.
  - Stop integration, run against the live stack through its host-published ports (`-e MCP_*_URL=http://host.docker.internal:<port>`, see below): passed; stopped after 0.4 s, 8 of 8 ligands skipped.
  - **Exit check, a real CLI session.** `nlp_orchestrator.py --interactive` with scripted stdin, `job_20261005_135507_a6d1bf` (6lu7/ATP, box 22 Å at `[-10.8, 12.5, 68.9]`, with visualization):
    - The initial PSO run gave best -4.3.
    - `dock with vina` → "Docking algorithm: Vina (Monte Carlo)", and the rerun plan was **dock, visualize only** → `y`. That gave checkpoint rev 7 `docking_algorithm = vina`, and the dock state (rev 8) recorded `vina`, best -5.777, in 107 s.
    - `use moldina` printed the rerun hint. Then `rerun` → dock and visualize → rev 10 `moldina`, dock state `moldina`, best -3.9, in 2 s.
    - The final `parameters.txt` reads `docking_algorithm = moldina` with `search_alg_PSO`. `history` lists each switch as a separate `interactive_update` checkpoint.
    - No LLM call was made for the algorithm commands.
- **Environment note (not a code issue):**
  - At check time the live stack was split. `mcp-moldina-runner` ran under compose project `af6ad…` and the rest under `ddd36…`, so they were on different networks. Both bind mounts resolve to the same folder: a file written by the runner is visible to the preparer. The likely cause is the same checkout being opened as `c:\` once and `C:\` another time.
  - Service-name URLs therefore can't reach the runner from the other services, which includes the GUI's Run Docking. The checks above went through the host-published ports instead.
  - Fix: `docker compose down`, then `up` from a single path; or the stopgap `docker network connect --alias moldina-runner <ddd36…>_mcp-network mcp-moldina-runner`.

**Exit:** a real CLI interactive session switches the algorithm and redocks only dock/visualize. ✅ (above)

### Stage 15.3 — GUI controls & Vina benchmark — DONE (2026-10-06); owner's browser check passed 2026-10-07
Planning pass: `C:\Users\radek\.claude\plans\can-you-plan-and-abundant-mccarthy.md`.

**Owner decisions in planning:**
- I ran the Vina benchmark myself, on 10 ligands, not the owner.
- PSO mode always sends `cpu=1`; the CPUs field shows only for Vina.
- Switching algorithm resets the worker count to that algorithm's benchmarked best; loading a session keeps its saved count.

**Code:**
- `ui/app.py`, Advanced expander:
  - A "Docking algorithm" radio (`param_docking_algorithm`, labels from `DOCKING_ALGORITHM_LABELS`). Its `on_change` resets the worker count.
  - "CPUs per ligand" (`param_cpu`), shown only for Vina, with a caption per finding 2. Moldina shows "uses 1 CPU per ligand and ignores Exhaustiveness". Exhaustiveness has a Vina-only help text.
  - The worker `number_input` max is `max_workers_for(cap, effective_cpu())`. The value is clamped before the widget renders, because a value above the max raises.
- `_collect_form_params()` sends `docking_algorithm` from the selector and `cpu = effective_cpu()`.
- The summary gains an **Algorithm:** line, and completed results show "Docked with …" (old results → Moldina).
- `ui/session_state.py`:
  - New `effective_cpu()` (1 unless Vina), `reset_workers_to_algorithm_default()` and `set_docking_algorithm_widget()`. The last one resets workers only on a real switch.
  - `apply_parsed_params()` moves the selector only for an explicit, *recognised* algorithm (finding 8, plus the crash fix below).
  - `load_session_params()` resets the selector to the default first (an old session → Moldina, finding 9), and clamps the loaded `max_workers` to `cap // cpu`.
- `ui/worker_cap.py`:
  - `MEASURED_BEST_WORKERS` and `MEASURED_PEAK_MIB_PER_WORKER` are now `{algorithm: value}`.
  - New `max_workers_for(wc, cpu)`, the same rule as the server's clamp.
  - `default_worker_count(wc, algorithm, cpu)`, and `describe_worker_cap(wc, algorithm)` names the algorithm.
- Comparison: `job_comparator.compare_jobs()` returns `algorithms` (one per job; old results → `moldina`). `build_comparison_html()` adds an **Algorithm row**: the table is ligand × job, so the plan's "column" became a row.
- `benchmark_docking.py`: new `--cpu N` (was hard-coded 1). The header and the JSON record it.

**Findings during the stage:**
- **A pre-Phase-15 session always planned a redock.** See the Changelog (2026-10-06): a 15.1 regression, fixed by `_latest_checkpoint_params()`.
- **An LLM reply naming an unknown algorithm would crash the page.** The value went into `st.radio`, which raises on a value outside its options. `apply_parsed_params()` now normalises it through `normalize_docking_algorithm()` and drops an unknown name; the validator already lists it as missing. A regression test fails without the fix.

**Vina benchmark** (`cpus: '10'`/`8G`, 10 ligands of `job_20261001_071808_ee7e7d`, exhaustiveness 8, all dockings succeeded, 0 failed memory samples; table in `docs/BATCH_DOCKING.md` § "Vina benchmark baseline"):

| Workers × CPU | 1×1 | 2×1 | 4×1 | **6×1** | 8×1 | 10×1 | 5×2 | 2×4 |
|---|---|---|---|---|---|---|---|---|
| Wall clock (s) | 615.2 | 313.0 | 178.3 | **134.6** | 141.5 | 144.3 | 128.4 | 122.4 |

- **Rule:** the same one as 14.3, fixed beforehand. The threshold is 141.3 s; 8 workers misses it by 0.2 s, so `MEASURED_BEST_WORKERS["vina"] = 6`.
- **Memory:** the worst per-worker figure is 586.5 MiB → 587 MiB. 34 MiB + 6 × 587 MiB ≈ 3.5 GiB, under 8 GiB.
- **Caveats, in the docs:**
  - With 10 ligands, the 6/8/10 rows differ mostly by how ligands fall into waves (within about 7%).
  - The multi-CPU splits finished 5–9% sooner on this small batch, because fewer, faster ligands leave a shorter tail. The default stays at cpu 1 by decision.
  - The `ui`-tier test runs overlapped the 1×1 (sequential) configuration only, on a 20-core host, so they cannot have affected the rows the rule uses.
- **Raw data:** `docs/benchmarks/2026-10-06_vina_cpus10_mem8g{,_cpu2,_cpu4}.json`. The runs' `_benchmark_*` outputs were deleted. Twelve older `_benchmark_*` folders from earlier runs are still in `orchestrator_output/`, left for the owner.

**Tests:**
- `test_worker_cap.py`: the per-algorithm mapping, `max_workers_for`, the caption naming the algorithm. `TestMeasuredConstantsMatchBenchmark` is now parametrised per algorithm, including the Vina JSON, and checks each JSON's algorithm and `cpu`.
- `test_ui_session_state.py`: `effective_cpu`, reset only on a real switch, the explicit / absent / unrecognised algorithm, old-session load → Moldina, loaded workers kept and clamped to `cap // cpu`.
- `test_ui_apptest.py`:
  - CPUs field only for Vina, the worker max `cap // 4`, and the value clamped;
  - switching algorithm → plan `["dock", "visualize"]` and a `vina` checkpoint;
  - PSO sends cpu 1 despite `param_cpu="4"`;
  - a loaded pre-Phase-15 session → selector Moldina, then "No parameter changes to save." and "nothing to redock";
  - a chat parse without the algorithm keeps `vina`;
  - an unknown algorithm doesn't crash;
  - "use moldina" moves the selector and resets workers;
  - the summary line, and "Docked with …" (new and old results).
- `test_job_comparator.py`, `test_ui_comparison.py` (the Algorithm row, absent for old comparison dicts), `test_benchmark_docking.py` (`--cpu`).

**Docs:** `BATCH_DOCKING.md` (the GUI paragraph, `--cpu`, the Vina baseline), `DOCKING_PARAMETERS.md` (selector, CPUs per ligand, the worker cap), `GUI_GUIDE.md` (new "Choosing the Docking Algorithm" section, the comparison row), `DOCKER_DEPLOYMENT.md`, the `README.md` tree entry.

**Verified:**
- `ui` tier: `docker compose run --rm --no-deps ui python -m pytest -m "not integration"` gave 1170 passed, 12 skipped.
- Hermetic suite: `docker compose --profile dev run --rm --no-deps script-runner python -m pytest tests/` gave 1016 passed, 19 skipped.
- Live `mcp-ui`: `WorkerCap(cap=10, source='compose')` → default 8 (Moldina) / 6 (Vina), max 10 / 5 / 2 at cpu 1 / 2 / 4. The Vina caption reads as above.
- The old-session and unknown-algorithm tests were each run against the code with the fix reverted, and fail there.

**Exit:** `ui` tier green ✅. The owner's live-browser check after `docker compose restart ui` is still open:
- the selector;
- the CPUs field shown and hidden;
- the worker max following CPUs;
- "use vina" in chat moving the selector;
- Run in an active session → a dock/visualize plan;
- "Docked with …";
- the comparison's Algorithm row.

### Review Stage R1 — covers 15.1–15.3 (Phase 15 Tier-3) + Cross-Service Compatibility Review — DONE (2026-10-06); owner's browser check passed and rebuilt runner verified 2026-10-07
Planning pass: `C:\Users\radek\.claude\plans\plan-and-do-phase-calm-aurora.md`. Report: `docs/reviews/stage_15_r1.md`.

**Scope:** `b5602ad..480c9a1`, exactly Phase 15's three commits; no review gap.

**Method:**
- `/code-review` (high effort).
- `/simplify`, report-only, with the four angle agents.
- The exception pass and the Vina benchmark re-check.
- Rules §5: the signature against every caller, the result shape against every consumer, the `common/` change against every image, compose/env/security, and a real CLI session.

**Owner decisions:**
- The root fix for Phase 14 R1's deferred #2.
- Fix the pre-existing CLI cancel bug now.

**Correctness (9, all fixed, each with a regression test that fails on `480c9a1`):**
1. The `run_docking` HTTP timeout assumed PSO's 120 s per ligand. Vina now gets `max(120, 30 × exhaustiveness)` per ligand, in the new `docking_timeout_seconds()`. `benchmark_docking.py`'s own default `--timeout-per-ligand` (a flat 180 s) now follows the same rule for Vina (`timeout_per_ligand()`).
2. The server divided PSO's workers by `cpu`, which PSO ignores. The new shared `cpus_per_ligand()` drives the server clamp and the GUI.
3. Every GUI chat message reset CPUs per ligand, Exhaustiveness and pH to the validator's defaults. Only the keys a message names now reach the form, and the first-parse prompt's examples no longer show those defaults.
4. An LLM-classified `set_docking_algorithm` was saved unnormalised.
5. "dock with vina" on a Vina session ran a full rerun.
6. An unrecognised algorithm was asked about on every later GUI follow-up.
7. Benchmark rows were labelled with the requested worker count. The result gains `workers`, which `workers_ran()` records.
8. The CLI counted a key an old checkpoint lacks as a change.
9. A first workflow cancelled at its confirmation prompt recorded its planned steps as executed, so a later rerun planned only "Run docking" and failed. **Pre-existing since 2026-04-14**; found by this review's real-data run. See the Changelog.

**Quality:**
- **12 fixed.**
  - **Defaults are filled in one place** (`with_default_parameters()` in `WorkflowStateManager` and `compute_changed_params()`). This closes Phase 14 R1 deferred #2 and deletes `_params_as_checkpointed`/`_latest_checkpoint_params`.
  - **Shared helpers** in `common/docking_algorithm.py`: `docking_algorithm_label()`, `docking_algorithm_of()` and `cpus_per_ligand()`. Plus `selected_docking_algorithm()` in `ui/session_state.py`, and parentheses handled in `normalize_docking_algorithm()`.
  - **Smaller fixes:**
    - literal defaults replaced by the constant;
    - the comparison reads each results file once;
    - the benchmark always sends `population`;
    - test helpers consolidated;
    - `example_complete_workflow.py`'s misleading prints corrected.
- **2 deferred with triggers** (Future Work below).
- **11 declined with reasons**, including the efficiency angle's four unmeasurable nits.

**Exception pass:** clean. A removed silent default in `job_comparator`; one documented fallback deferred to Stage 16.4.

**Benchmark re-check:** every Vina table cell and both constants match the JSON.

**Compatibility:**
- **Signature and shape:** compatible in both mixed-version directions. No argument was added; `workers` is an additive key.
- **Images:** `mcp-docking-base` must be rebuilt before `moldina-runner`, because the runner now imports `cpus_per_ligand`.
- **Compose, ports, env:** unchanged; all ports are still bound to `127.0.0.1`.
- **Real CLI session** against the live services (`job_20261006_040834_a05077`, 6lu7/ATP): PSO best -4.4 in 5.0 s; `dock with vina` → a dock-only plan, best -5.782 (15 modes) in 125.4 s. `parameters.txt`, the dock result and checkpoint rev 6 all record `vina`.
- **Not done by me: the fresh `docker compose up`.** Stopping the live stack (project `af6ad48c…`, `mcp-ui` in use) was refused by the session's permission classifier, and it is the owner's call. The commands are in the report.

**Docs:**
- `API.md` (the `workers` key and the clamp).
- `DOCKING_PARAMETERS.md`, `MOLDINA_DOCKING.md`, `BATCH_DOCKING.md` (the clamp is Vina-only; benchmark rows record the workers that ran).
- `STATE_PERSISTENCE_STRATEGY.md` (defaults filled in one place).
- `LLM_ORCHESTRATION.md` (chat applies only the fields a message names; the intent name is normalised; "dock with" the current algorithm).
- `GUI_GUIDE.md`.
- `docs/reviews/stage_14_r1.md` (deferred #2 marked resolved).

**Verified:**
- Hermetic suite: `docker compose --profile dev run --rm --no-deps script-runner python -m pytest tests/` gave 1051 passed, 19 skipped (from 1016).
- `ui` tier: `docker compose run --rm --no-deps ui python -m pytest -m "not integration"` gave 1202 passed, 12 skipped (from 1170).
- Fail-before: 21 tests fail on `480c9a1`, each because of its bug (report → Verification).

### Changelog (Phase 15 — unplanned fixes found during development)

- **2026-10-05 — `Moldina/README.md` described a binary that is no longer committed (found in Stage 15.1).**
  - *Trigger:* checking finding 1 on the live binary showed `AutoDock Vina aea4fd5-mod`, SHA-256 `4fa7b2de…3fbd`, ~1.8 MB, dynamically linked. The README listed `207916a-mod`, `3564df63…dfc7`, ~4.3 MB, statically linked.
  - *Cause:* commit `8ed4b94` (2026-08-06, message about an unrelated UI change) replaced `Moldina/moldina` without saying so.
  - *Fix:* the provenance table now lists the current binary, keeps the `9d70efe` binary as history, and names `8ed4b94`. The text says the fork is Vina 1.2.x-based. The "Updating this binary" step lists the flags `_build_docking_command()` passes. The clone URL was fixed (finding 11).
  - *Files:* `Moldina/README.md`.
- **2026-10-05 — a new `common/` module needs the base image rebuilt first (found in Stage 15.1).**
  - *Trigger:* after `docker compose build moldina-runner` alone, the container crash-looped with `ModuleNotFoundError: No module named 'common.docking_algorithm'`.
  - *Cause:* `common/` is copied in by `docker/base.Dockerfile` (`mcp-docking-base`), not by the service images.
  - *Fix:* no code change. Rebuild the base first (`docker compose --profile dev build script-runner`, then `docker compose build moldina-runner`). Review Stage R1's fresh `docker compose up` must rebuild every image.
- **2026-10-05 — CLI legacy clarification loop would spin on an invalid `docking_algorithm` (found in Stage 15.1).**
  - *Trigger:* the parser now puts `docking_algorithm` in `missing_required` when the value is invalid. `nlp_orchestrator.py::_collect_missing_parameters()` (legacy clarification mode) had no branch for it, so its `while has_missing_parameters()` loop would never end. The hybrid loop is bounded by `max_turns` and asks the LLM per parameter, so it was unaffected.
  - *Fix:* a `docking_algorithm` branch prompts "'moldina' (PSO) or 'vina' (Monte Carlo)?" and normalises the answer until it is valid.
  - *Files:* `nlp_orchestrator.py`.

- **2026-10-06 — every pre-Phase-15 session planned a bogus redock in the GUI (found in Stage 15.3).**
  - *Trigger:* writing 15.3's "loaded old session reads as Moldina" AppTest.
  - *Cause:* since 15.1, `_params_as_checkpointed()` fills `docking_algorithm: "moldina"` into the form side of the diff. A checkpoint written before Phase 15 has no such key, and `changed_parameter_keys()` counts a key present on only one side as changed. So Run Docking on any old session planned a dock/visualize redock, and Save Session always found a change. Finding 9 had only considered the form side.
  - *Fix:* new `_latest_checkpoint_params()` fills the same defaults into the checkpoint side, used by both redock and Save Session. What an old checkpoint lacks is what ran: the default. The R1 (Phase 14) deferral to normalize inside the shared diff still stands; this keeps both GUI sides symmetric until then.
  - *Files:* `ui/app.py`, `tests/test_ui_apptest.py`.

- **2026-10-06 — a cancelled first CLI workflow broke every later rerun (found in Review Stage R1; pre-existing since `fbadff4`, 2026-04-14).**
  - *Trigger:* the review's real CLI session. A scripted `show state` answered "Execute this workflow? [Y/n]", which cancelled the run, and `dock with vina` then failed with "No prepared protein available for docking".
  - *Cause:* the cancel path activates the session (so later parameter commands keep their context) with `services_executed` set to the *planned* steps. The rerun planner therefore kept only the steps the change invalidates (`dock`), whose inputs were never produced.
  - *Fix:*
    - A cancelled run records `services_executed: []` plus `services_planned`.
    - `_execute_partial_rerun()` adds the planned steps that never ran, the CLI twin of the GUI's Phase 13 R1 rule.
    - The merged `services_executed` is the union of what really ran.
    - `_rerun_pending()` accepts a planned-only session.
  - *Files:* `nlp_orchestrator.py`, `tests/test_nlp_orchestrator.py`.
  - *Verified:* `test_dock_with_vina_after_cancelled_first_workflow_runs_every_planned_step` drives the real loop. On `480c9a1` it planned `['dock']`.
  - *Follow-up (same day):* the search-ligand "Continue now with rerun?" branch checked `services_executed` itself, so after this fix a "y" there did nothing on a cancelled session. It now shares `_rerun_pending()`. `test_search_ligand_rerun_after_cancelled_first_workflow_still_runs` fails on `480c9a1`.

### Future Work (Phase 15)

- **Validate the CLI's LLM parameter updates through the parser.** From Review Stage R1, deferred altitude finding #4 (`docs/reviews/stage_15_r1.md`, Quality deferred #1).
  - *Trigger comment:* `nlp_orchestrator.py`, `_handle_update_parameters()`.
  - *When:* the next enum- or alias-valued parameter, or the next LLM-extracted field that needs validation on the CLI `set …` path.
  - *Fix:* a parser-level `normalize_parameter_updates(updates) -> (clean, issues)` built on `get_parameter_issue`, called from `_persist_parameter_updates()`, replacing the hand-written `docking_algorithm` clause.
- **"CPUs per ligand" as a number input.** From Review Stage R1, Quality deferred #2. **NiceGUI part done in Stage 16.4 (2026-10-12).**
  - *Trigger comment:* `ui/core/form.py`, the `effective_cpu()` docstring (it moved there from `ui/session_state.py` in Stage 16.1).
  - *Done:* NiceGUI's field is a `ui.number` (min 1, whole numbers), and a cleared field is not written, so nothing it sends reaches the fallback.
  - ~~*Remaining → Stage 16.8:* Streamlit's text field ("four") still counts as 1 through the parse fallback.~~ **Done in Stage 16.8 (2026-10-26):** the fallback went with the field; `effective_cpu` takes an int or nothing.
- ~~**`--check-health` prints the Ollama endpoint for every LLM provider.**~~ **Done in Stage 19.1 (2026-11-02):** it prints `llm_client.endpoint`, the URL the adapter really uses (the variable rename had already happened). Found in Review Stage R1 (2026-10-06); pre-existing, outside Phase 15.
  - *Symptom:* with `.env`'s `LLM_PROVIDER=openai`, the line reads `✅ openai (http://ollama:11434)`. The OpenAI adapter never uses that endpoint (`llm_factory.create_llm_client` passes it to Ollama only), so the URL is misleading, and the result variable is called `ollama_ok`.
  - *Fix:* print the endpoint only for `ollama` (and `base_url` for `openai_compatible`/`metacentrum`); rename the variable. About two lines in `nlp_orchestrator.py`.
  - *Recommendation:* cosmetic; fix the next time `nlp_orchestrator.py`'s CLI setup is touched.
- **One module-level `runner` fixture in `tests/test_moldina_runner.py`.** Declined in Review Stage R1 (simplification #8, reuse #5) as outside its range.
  - *Symptom:* six copies of the same `MoldinaRunner` fixture (five predate Phase 15) and two near-identical input-file helpers.
  - *Fix:* one module-level `runner` fixture and one `_inputs(temp_dir, n, create_output_dir=True)` helper, used by all eight classes.
  - *Recommendation:* leave it; there is no defect behind it. Do it if the file is restructured, or a seventh copy is about to be added.
- **`parameters.txt` records a `cpu` that PSO ignores.** Noted in Review Stage R1.
  - *Symptom:* a non-GUI caller (CLI "set cpu to 4", a direct MCP call) running PSO gets `cpu = 4` in `parameters.txt` and `--cpu 4` on the command line, although PSO uses one core. Since R1 it no longer cuts the worker count. The GUI always sends 1 for PSO.
  - *Fix:* pass `cpus_per_ligand(algorithm, cpu)` to the command and to `parameters.txt` in `run_moldina_docking()`.
  - *Recommendation:* leave it. The file faithfully records the command line, and nothing reads it programmatically. Fix it if someone is misled by it.

- **Vina-only options** (`--scoring vina|vinardo|ad4`, `--seed`, `--min_rmsd`, `--max_evals`) — out of scope by decision (2026-10-05). Stage 15.1 found that the committed binary already has them (it is Vina 1.2.x-based, finding 1), so exposing them later needs no new binary, only more parameters. Revisit when someone needs a non-default scoring function or reproducible seeds.
- **Engine-neutral names** for `moldina-runner`, `MCP_MOLDINA_RUNNER_URL`, `*_moldina_output.log` — deferred to avoid churn across compose/config/orchestrator/installer.
- ~~**`common/schemas.py::DockingSpec`** is used only by its own test, and its `num_modes=9` default disagrees with the real default (15).~~ **Done in Stage 19.1 (2026-11-02):** the whole dead `JobSpec` family (`ProteinSpec`, `LigandSpec`, `PreparationSpec`, `DockingSpec`, `VisualizationSpec`, `JobSpec`, `get_job_spec_json_schema`) removed; `schemas.py` keeps the two MCP tool models (owner's choice).

---

## Part 9 — Phase 16: GUI migration from Streamlit to NiceGUI (with layout redesign)

> Drafted 2026-10-05 from the approved plan
> (`C:\Users\radek\.claude\plans\pasted-content-id-f00b-plan-a-vectorized-church.md`),
> summarized here per this file's "the plan file is the source of truth"
> convention. Follows `workplan_creation_guide.md`'s structure. Execution
> protocol unchanged: stop after every stage with the six-item checklist;
> never self-committed. This entry scopes the phase; the phase still gets
> its own planning pass before any of its code is written
> (`development_process_rules.md` §1).

**Context:** the Streamlit GUI re-executes the whole 2200-line script on every interaction and every 2 s while a job runs (`app.py:2196-2201`). That causes slow interactions, a viewer camera that resets on every rerun, every download held in memory, and the multi-monitor layout complaint (Phase 11 Future Work). This phase replaces it with NiceGUI, aiming at feature parity first. NiceGUI is also the base for later reports, REST endpoints and multi-user use.

**Decisions already made (2026-10-05):**
- Parity first, no new features. Feature list, technical rules and migration strategy as in the owner's requirement:
  - NiceGUI runs alongside Streamlit as a separate service, and Streamlit is removed only after the owner's live-browser parity check.
  - Out of scope: reports, auth, new analysis.
- Layout: chat in a persistent, collapsible side drawer; main-area tabs Setup / Results / Sessions; automatic switch to Results when a run finishes; resizable/responsive panels (`ui.splitter`).
- The NiceGUI container runs as non-root `appuser` from its first stage. Streamlit is left as-is until it is removed.
- Reuse unchanged: `orchestrator_bridge` (apart from finding 1), `job_history`, `results`, `worker_cap`, `settings`, `ollama_models`, `WorkflowStateManager`, `InteractiveSession`, `rerun_planner`.
- Time the Streamlit baseline before the port and compare after it.

**Critical findings:**
1. **`OrchestratorBridge` uses `contextlib.redirect_stdout`, which swaps the process-wide `sys.stdout`** (`orchestrator_bridge.py:98`). Two concurrent runs in one process cross-capture logs and can restore the wrong stdout. That already happens today when the docking bridge and the box-picker bridge run together, or with two tabs open, and it would be routine with NiceGUI's single process. *Resolution (16.1):* install one thread-routing stdout proxy once; each bridge registers its thread's queue. Test it with two concurrent fake runs.
2. **Most of the logic lives in `ui/app.py` Streamlit callbacks.** The inventory classed about 45 functions as session-state-only controller logic. *Resolution (16.1–16.2):* move them into framework-free `ui/core/` modules that operate on a plain `GuiSession` state object. Streamlit's `app.py` becomes a thin adapter over them. The existing 66 AppTest cases staying green proves the extraction preserved behaviour before any NiceGUI code exists, and NiceGUI then reuses the same controllers.
3. **Downloads are read fully into memory on every rerun** (`_read_file_bytes`, an unbounded `st.cache_data`). *Resolution (16.6):* a FastAPI `FileResponse` route, `/files/{job_id}/{path}`. It validates that the resolved path stays under `OUTPUT_BASE/<job_id>` (path traversal is a security boundary) and keeps the `127.0.0.1` binding. It also excludes `saved_results/`.
4. **The viewer rebuilds the scene and resets the camera on every render** (`index.html:64-68, 224`). *Resolution (16.5):* reuse `index.html`'s rendering code as a custom NiceGUI element that keeps one viewer. It updates only the box, center marker and ligands, and emits clicks as events straight into the box fields. Replace only the Streamlit `postMessage` layer.
5. **Non-root:** the UI writes uploads, settings (`cache/`), job dirs (orchestrator, already `ensure_shared_directory`) and `saved_results/` (plain `mkdir`). *Resolution (16.3):* audit every UI write path and switch it to `ensure_shared_directory()`. Document a one-time `chown` for Linux hosts whose existing sessions were created by the root Streamlit UI. Docker Desktop on Windows is unaffected.
6. **About 20 AppTest cases only guard Streamlit quirks** (no-rerun replies, widgets surviving early reruns, the session-state warning, `_PERSISTED_WIDGET_KEYS`). *Resolution:* `tests/test_nicegui_*.py` keeps a parity table in its module docstring. Every AppTest case maps either to a NiceGUI User-fixture test or to "N/A: Streamlit-only quirk" with a reason. None is silently dropped.
7. **Blocking calls in callbacks:** the LLM parse in `_on_chat_submit`, Ollama model listing, file reads and the `rmtree` on delete. *Resolution:* run them via `run.io_bound`; docking stays on the bridge's thread. Live progress and logs come from a per-client `ui.timer` that reads the in-process bridge and `docking_progress.json`, not from page reruns.
8. **State scope:** per-client state object(s), never module globals. A browser refresh still resets the state, as in Streamlit (Load resumes). Auto-resume through `app.storage.tab` would be a new feature, so it goes to Future Work.
9. **Health and tooling:** NiceGUI has no `/_stcore/health`. *Resolution:* add a `/health` route. At cutover, `installer/install.py:31`, `docker_build.sh:106`, `docker_build.ps1:67`, the compose healthcheck and the docs change too.
10. **Test tier:** `nicegui` exists only in the new image. *Resolution:* `pytest.importorskip("nicegui")`, run via `docker compose run --rm ui-nice python -m pytest tests/test_nicegui_*.py`. This mirrors the Streamlit tier, and the guide's testing-tier note gets updated.
11. `ui/pymol_client.py` is imported by nothing in `ui/`. Don't port it; it goes to Future Work.

**Module interchange contracts:** none change. NiceGUI reads and writes the same `orchestrator_output/job_<id>/` tree through the same modules. Compose adds the `ui-nice` service: `127.0.0.1:3001`, non-root, same volume mounts, `/health`. At cutover, `ui` moves to NiceGUI on port 3000. This is a compose change, so a Cross-Service Compatibility Review is triggered (R3).

**Part 3 additions (tooling):** pin `nicegui` to an exact version in a new `Dockerfile.ui_nice`, with plotly and pandas carried over. Tests: the `ui-nice` tier as in finding 10. The hermetic CI suite is unchanged; the `ui/core/` tests are framework-free, so they run in CI.

### Stage 16.0 — Baseline timing + NiceGUI spike — DONE (2026-10-08)
- **Baseline:** time the Streamlit GUI on a 25-ligand completed session and on a running job.
  - Interaction latency (box ±, Load, `show history` in chat), using browser devtools.
  - `ui` container CPU% while polling, sampled with the Stage 14.2 `--sample-stats` helper, reused as a function.
  - Viewer re-render time, from a `performance.mark` in `index.html` behind a `?perf` flag; the same marks carry over to NiceGUI.
  - Record the results in `docs/GUI_GUIDE.md` (a performance section).
- **Spike, no production code:** confirm in a throwaway branch that the pinned NiceGUI version supports the User fixture in the `ui-nice` image, a custom element hosting 3Dmol with Python↔JS events, `ui.aggrid`, and a FileResponse route. Record the findings in this plan.

**Exit:** baseline numbers are recorded and the spike's questions are answered.

**Planning pass (2026-10-07, plan `C:\Users\radek\.claude\plans\can-you-plan-stage-tender-hare.md`):**
- **Measurement tools:** three, each reused unchanged in 16.8.
  - `benchmark_gui.py` reuses `benchmark_docking.ContainerStatsSampler` for container CPU% and memory.
  - `benchmark_gui_latency.js` is a DevTools console snippet. It measures click to DOM-quiet (300 ms), which is repeatable where hand-reading the Performance panel isn't.
  - `?perf` marks in the viewer `index.html`.
- **`?perf` reaches the viewer by reading the parent's URL.** Streamlit serves the viewer as a same-origin iframe, so `?perf` sits on the parent page, and the viewer reads it there (inside a `try`).
- **No 25-ligand session existed** on disk, only 1–2 or 295 ligands. The reference session is therefore a fresh run on the first 25 molecules of `job_20260817_111507_854b2c`. The 295-ligand session was meant as the large data point. Recipe: `docs/GUI_GUIDE.md` "Performance".

**What was built (2026-10-07):**
- **Measurement tools,** all reused unchanged in 16.8:
  - `benchmark_gui.py`: samples a GUI container's CPU% and memory, reusing `benchmark_docking.ContainerStatsSampler`. It samples either for `--duration`, or with `--from-driver` between the `SAMPLE-START`/`SAMPLE-STOP` lines read on stdin, with a per-window `started_at`.
  - `benchmark_gui_latency.js`: measures click (or Enter in a text field) to 300 ms of DOM quiet; `__lat.summary()` gives the median, min and max.
  - `?perf` timing in `ui/components/mol_viewer/index.html`: one `[perf] render #N mode= atoms= render= frame=` console line per viewer render. It reads the parent page's URL, because Streamlit's iframe doesn't carry `?perf` itself. With the flag off nothing is recorded, and the `postMessage` layer is untouched.
  - **Not in the plan,** added at the owner's request after the spike's `/grid` check showed browser checks should be scripted: `benchmark_gui_browser.py`, a Playwright driver run in `mcr.microsoft.com/playwright/python:v1.55.0-noble` with `--network container:mcp-ui`. It runs the whole reference session (setup → Run → completed) and pipes its cues into `benchmark_gui.py --from-driver`. Selectors use Streamlit's `st-key-<key>` classes. Found while building it: a button with `help=` renders two `<button>`s, so the driver clicks the visible one.
- **Tests:** `tests/test_benchmark_gui.py`, 12 hermetic tests (sampler summary and errors, JSON append, cue windows including mismatched markers, perf-line parsing). The driver imports Playwright lazily, so its helpers run in the default suite.
- **Baseline,** recorded in `docs/GUI_GUIDE.md` "Performance", raw data in `docs/benchmarks/2026-10-07_gui_streamlit_{browser,stats}.json`:
  - Session `job_20261007_144016_08e8a4`, 25 of 25 docked, Moldina, 1 worker, about 121 s.
  - Box X ± latency: 491 ms in setup, 899 ms on the completed session. Each click is one full viewer rebuild of about 190 ms.
  - `show history`: 4,736 ms while running vs 926 ms completed. Load: 1,026 ms.
  - `mcp-ui` CPU: 10.1% mean while polling vs 2.0% idle. Memory: about 132–142 MiB.
  - No viewer renders while idle or while running.
- **Dropped scenario: completed-295.** Session History lists only the 10 newest sessions, so the 295-ligand session can't be loaded. Measuring one would need a fresh 295-ligand run (about 11 min). This is deferred to 16.8's judgement and noted in the guide.
- **Owner's hand cross-check: skipped (2026-10-08).** Chrome's DevTools paste warning stopped the owner, and the owner chose to skip the check. The baseline therefore rests on the headless numbers alone. That is enough for its purpose, a before/after comparison with 16.8 under the same script. To paste the snippet anyway, type `allow pasting` in the console first (now noted in `docs/GUI_GUIDE.md`).
- **Smoke runs:** the first 10 s smoke run of `benchmark_gui.py` was taken in power-saving mode, and the owner flagged it. It was replaced by a 30 s normal-mode run (1.4% CPU, about 77 MiB). The guide now requires mains power in normal mode for 16.0 and 16.8.

**Spike findings (16.0).** The spike lives on branch `spike/nicegui-16.0` (worktree `../docking_platform-spike-16.0`, files `spike/`, uncommitted, never merged), image `nicegui-spike:16.0`. It runs 20 User-fixture and HTTP tests in that image, all green.

| # | Question | Answer |
|---|---|---|
| S1 | User fixture in this image | **Yes**, with `nicegui==3.17.1` + `pytest-asyncio` (1.4.0). `pytest-asyncio` is *not* in the base image and must be added. Config: `pytest.ini` with `asyncio_mode = auto`, `main_file = <app>.py` and `addopts = -p nicegui.testing.user_plugin`. The plugin creates its own temporary storage path. `ui.timer` reading a file that changes, and `run.io_bound`, both work under the fixture (`should_see(..., retries=N)`). The main file is executed via `runpy` for every test, so env vars set by an autouse fixture (e.g. `OUTPUT_BASE` → `tmp_path`) are picked up. |
| S2 | 3Dmol custom element, Python↔JS | **Yes; the owner's browser check passed (2026-10-07):** after rotating, ± reported "camera kept: True", an atom click filled the centre fields, and dragging the splitter resized the viewer. Declared as `class MolViewer(ui.element, component="mol_viewer.js")` (a Vue SFC-style ES module). The vendored `3Dmol-min.js` is a UMD bundle, not ESM, so it isn't a `dependencies=` import. It is served with `app.add_static_files` and loaded by a classic `<script>` from `mounted()`. Python→JS is `run_method("setBox", center, size)`, which returns `{ms, cameraKept}`. JS→Python is `this.$emit("atom_click", …)` → `element.on("atom_click", handler)`. A `ResizeObserver` calls `viewer.resize()` when the `ui.splitter` moves. |
| S3 | `ui.aggrid` | **Yes.** It renders under the User fixture. AG Grid ships inside the `nicegui` wheel (no CDN), and the 295-ligand session gives 4,267 pose rows. Row selection reaches Python, checked 2026-10-07 by a headless Chromium (Playwright, in a container sharing the spike's network): clicking two rows updated the Python label each time. That took two fixes after the owner saw nothing happen. (1) AG Grid 32+ `rowSelection` selects only by checkbox unless `enableClickSelection: True`. (2) The selection event args carry only `source`, no row or `selected` flag, so the handler listens to `selectionChanged` and calls `await grid.get_selected_row()`. |
| S4 | `FileResponse` route | **Yes.** `@app.get("/files/{job_id}/{rel_path:path}")` coexists with the pages. `resolve()` + `is_relative_to(job_dir)` + a `job_` prefix check + excluding `saved_results/` reject `..`, `%2e%2e`, `..%2F`, absolute paths, a symlink escape and directories. A `..` that the client normalises never reaches the route and gets NiceGUI's own 307. A 20 MiB file goes out as multiple ASGI body chunks (streamed, not buffered). |
| S5 | Non-root, read-only `/workspace` | **Yes.** It runs as the base image's existing `appuser` (uid 1000), so no `useradd` is needed. It was ready about 3 s after `docker run`, and `/health` and all pages returned 200. NiceGUI writes `.nicegui/` storage only once `app.storage` is used. Without it, it starts fine on the read-only mount. If storage is ever used (e.g. the Future Work auto-resume), set `NICEGUI_STORAGE_PATH` to a writable path. |

**Amendments to later stages** (from the findings above):
- **16.3:** `Dockerfile.ui_nice` pins `nicegui==3.17.1` and adds `pytest-asyncio`. It uses `USER appuser` from the base image. A `pytest.ini` section (or a `ui_nice/pytest.ini`) carries the S1 config.
- **16.3:** the compose `ui-nice` service mounts the repo read-only at `/workspace`, as `ui` does. The spike showed that a nested mount needs its mount-point directory to exist in the read-only tree; that holds for `cache/` and `orchestrator_output/`.
- **16.5:** port the viewer as in S2 (static vendor dir + script load in `mounted()`), not as an ESM dependency.
- **16.6:** the pose grid uses `rowSelection: {mode: "singleRow", checkboxes: False, enableClickSelection: True}` and reads the row via `get_selected_row()` on `selectionChanged` (S3).
- **16.6:** tests of the download route call the ASGI app directly when they assert streaming; the httpx `ASGITransport` buffers bodies.

### Stage 16.1 — Framework-free core, part 1 (state, run/redock/stop, sessions) — DONE (2026-10-08)
- Create `ui/core/state.py` (a `GuiSession` dataclass replacing `st.session_state` keys), `ui/core/run_control.py` (run, redock plan and confirm, stop, save session, active bridge) and `ui/core/sessions.py` (resume, rename, delete, undo/restore, history).
- Fix the bridge stdout routing (finding 1).
- Rewire Streamlit `app.py` to use these modules.
- Unit tests for `ui/core` run in the hermetic suite.

**Exit:** the existing `ui` tier stays green unchanged, and the new core tests are green.

**Planning pass (2026-10-08, plan `C:\Users\radek\.claude\plans\glimmering-enchanting-cocoa.md`).** The existing tests decided most of the design:
- AppTest cases set and read raw `st.session_state` keys, and some assert a key is *absent*. Streamlit therefore keeps its state where it is, and the core works on a view of it with `GuiSession`'s attributes. Tests also patch `ui.session_state.WORKER_CAP` / `_WIDGET_DEFAULTS` and `ui.orchestrator_bridge.OrchestratorBridge`. So the core reads the cap and form defaults through the state object, and takes the bridge class as an argument.
- The `page_reruns` tests require `st.rerun()` in exactly today's cases, so core actions return an `Outcome(refresh, error)` instead of calling it.

**What was built (2026-10-08):**
- **`ui/core/`**, with no streamlit or nicegui import:
  - `state.py`: `GuiSession` covers every logic key the page keeps (job, bridges, messages, params, form, pending redock, save conflict, box-picker state, ...). Widget-local state (rename/delete toggles, the revision selector, pose pickers, upload bookkeeping) stays in each framework. Also here: `form_defaults(worker_cap)`, `GREETING_MESSAGE` and `Outcome`.
  - **`form.py`**, a fourth module not in the scope above: form ↔ params, i.e. algorithm/CPU/workers, `apply_parsed_params`, `load_session_params`, `collect_form_params`, `read_box_fields`, `clear_box_picker_state`, `start_new_session`. It is separate so that `state.py` stays the data model.
  - `run_control.py`: `run_docking`, `plan_redock`, `confirm_redock`, `cancel_redock`, `stop_run`, `save_session`, `process_docking_bridge`, `active_bridge_job_id`, `any_bridge_running`.
  - `sessions.py`: `load_workflow_results`, `load_params_into_form`, `resume_session`, `rename_session`, `delete_session`, `undo_to_revision`, `format_history_markdown`, `history_chat_reply`.
  - The code moved as it was; behaviour, comments and messages are unchanged.
- **`ui/session_state.py`** is now the Streamlit adapter:
  - `gui_session()` returns a view of `st.session_state`. Its `_STATE_KEYS` table maps each field to its key, a default, and whether assigning None removes the key.
  - `form` is `st.session_state` itself.
  - The view reads `worker_cap` and `form_defaults` live from the module, so the existing patches still apply.
  - Its old public helpers are one-line delegations.
- **`ui/app.py`:** the moved handlers are wrappers under their old names. `_show_outcome()` turns an `Outcome` into `st.error` / `st.rerun()`. Chat, geometry/box picker, save-as and the results helpers are still here, as scoped for 16.2; they call the core where they used moved code. `app.py` went from 2,304 to 1,857 lines.
- **Finding 1, fixed** (superseded by Review Stage R1, which replaced the proxy with an `on_message` sink on `WorkflowOrchestrator`): `ui/orchestrator_bridge.py` installs one `_ThreadRoutingStdout` proxy. Each bridge thread registers its queue writer in a module-level table, so a reinstall over e.g. pytest's capture keeps the registrations. Output from other threads goes to the stdout the proxy replaced. Nothing is restored afterwards, so a stale writer can no longer stay installed. Checked before relying on it: the in-process orchestrator prints only from the bridge thread. Its MCP calls are synchronous; the only `ThreadPoolExecutor` is in `common/mcp_base.py`, which is server-side.
- **Tests:** existing test files are unchanged, except for new tests appended to `tests/test_ui_orchestrator_bridge.py`.
  - Hermetic:
    - `tests/test_ui_core_state.py` (26), which includes an AST check that nothing in `ui/core` imports streamlit, nicegui, `ui.session_state` or `ui.app`
    - `tests/test_ui_core_run_control.py` (29)
    - `tests/test_ui_core_sessions.py` (18)
    - 3 routing tests in `tests/test_ui_orchestrator_bridge.py`: two concurrent runs printing in strict alternation each capture only their own lines; a print outside a run reaches the real stdout; runs ending out of order leave no capture behind. All three fail against the old `redirect_stdout` code (checked).
  - Streamlit tier: `tests/test_ui_streamlit_adapter.py` (6), which checks that the view maps every `GuiSession` field.
- **Results:** hermetic suite 1139 passed, 18 skipped. `ui` tier 275 passed: the 193 existing tests, unchanged, plus 82 new ones.
- **Docs:** `docs/GUI_GUIDE.md` has a new "Code Structure (for developers)" section. `docs/DOCKER_DEPLOYMENT.md` notes that `test_ui_core_*` and the bridge tests run in the hermetic suite too. `docs/STATE_PERSISTENCE_STRATEGY.md`, `README.md`'s tree and `rerun_planner.py`'s docstring point at the moved functions.
- **Real-data check (2026-10-08), headless:** the restart of the live `ui` named in the plan would not have tested this tree on its own, so the check ran in a side Streamlit container instead. It used this tree, the live network, and `--volumes-from mcp-ui`, with cwd `/workspace`: the orchestrator maps paths to the services from `Path.cwd()`, and a first attempt from cwd `/check` failed at `get_input_files` with "Permission denied: '/workspace'".
  - A Playwright driver (scratchpad, reusing `benchmark_gui_browser.Driver`) ran a 6-ligand Local Files job, `job_20261008_083812_18ecaf`.
  - Once the chat showed STEP 4, it clicked "Load receptor for box picking". The receptor prep finished while docking was still running, so the two bridges ran concurrently.
  - The docking run's streamed chat log has STEP 1–5 and "Protein prepared successfully" exactly once each. None of the prep job's own STEP 1 / STEP 3 / "Protein prepared" lines leaked in.
  - Also checked: the completed reply, `show history`, Save Session with no change ("No parameter changes to save.") and with a change ("Parameters saved..."), New Session (back to the greeting only), and Load bringing the saved draft back (`center_x` 21.5).
  - The five test job dirs were deleted afterwards.
- **Live `ui` restarted (2026-10-08).** The live stack's `/workspace` *is* this working tree (`diff -rq` empty). Its Streamlit process, started 2026-10-07, still held the old `ui.session_state` while re-executing the new `app.py`, which imports `gui_session`. It was restarted (`docker restart mcp-ui`, as the plan said), and a headless smoke check passed: `show history` replied, no page exceptions, 20 Load buttons. **Lesson:** any change to a module `app.py` imports needs `mcp-ui` restarted.
- **Found, pre-existing, not fixed: a run's last log lines never reach the chat.** In the check, "WORKFLOW COMPLETED SUCCESSFULLY" appears 0 times in the run's message. `process_docking_bridge` drains the bridge's queue only while it is running, so lines printed just before the thread exits are dropped. The code at `HEAD` (`_process_docking_bridge`) is the same, and the stage kept behaviour unchanged. **Recommendation:** fix in 16.4, where live progress moves to a `ui.timer`: drain once more on the finished branch. See Future Work.
- **Not done:** a `CHANGELOG.md` entry. That file covers only Phases 1–10, and Phases 11–15 were never added to it, so a lone 16.1 entry would be inconsistent. Whether to backfill it is the owner's call. **Done 2026-10-11** in Review Stage R1, at the owner's request: `CHANGELOG.md` gained a v2.0 section covering Phases 11–16.

### Stage 16.2 — Framework-free core, part 2 (chat, geometry, save-as, results helpers) — DONE (2026-10-08)
- Create `ui/core/chat.py` (intent dispatch, LLM follow-up merge, geometry and algorithm commands), `ui/core/save_results.py` and `ui/core/results_view.py` (pose map, SDF split, file listing, path resolve, progress read).
- Same rewiring and test discipline as 16.1.

**Exit:** same as 16.1.

**Planning pass (2026-10-08, plan `C:\Users\radek\.claude\plans\cheerful-crafting-goblet.md`).** As in 16.1, the existing tests decided the seams:
- `tests/test_ui_app_helpers.py` patches `parse_workflow_with_llm` / `parse_followup_with_llm` and `_start_box_picker_prep` *on `ui.app`*. The core therefore takes the LLM parse functions and the prep starter as arguments, and `app.py` passes its own names at call time, the same pattern as 16.1's `bridge_factory`.
- `_read_file_bytes` (`st.cache_data`) stays in `app.py`; the 16.0 baseline depends on it. Core helpers that read result files take a `read_bytes` callable.

**What was built (2026-10-08):**
- **`ui/core/`**, four new modules. The code moved as it was; behaviour, comments and messages are unchanged.
  - `chat.py`: `submit` posts the user's message and answers the deterministic commands (geometry, algorithm, `show history`/`undo`, `save … as`), returning False when the message needs the LLM. Also `protein_geometry_command` (immediate or deferred), `docking_algorithm_command`, and the LLM path split in three, as finding 7 needs:
    - `parse_message`: the blocking LLM call and follow-up merge. It reads and writes no state, so NiceGUI can run it in `run.io_bound` without racing the progress timer on `state.messages`.
    - `apply_parsed_message`: validate, apply the named keys only (finding 8), and the "Got it!" reply.
    - `answer_with_llm`: both of the above, with the existing broad `except` → "Sorry, I couldn't parse that".
  - **`box_picker.py`**, a module not in the scope above (like 16.1's `form.py`), so that `chat.py` stays about chat. It holds:
    - `drawable_box_size`, `apply_viewer_click`, `step_box_size` and the two picker constants
    - `start_box_picker_prep`, `find_receptor_pdb`, `apply_protein_geometry`, `process_box_picker_bridge`
  - `save_results.py`: `save_block_reason`, `save_results`, `save_chat_reply`, `resolve_save_conflict`, `cancel_save_conflict`, `SAVE_SCOPES`, `SCOPE_LABELS`.
  - `results_view.py` covers:
    - labels: `job_label`, `docked_with_caption`
    - progress and log: `read_docking_progress`, `currently_docking`, `read_job_log`
    - poses: `split_sdf_records`, `dock_results_by_ligand`, `pose_records`, `viewer_ligand`, `pose_label`
    - downloads: `pose_download_paths`, `other_download_files`
    - Path resolution reuses `common.path_utils.from_container_path` directly; no new wrapper.
- **`ui/app.py`:** the moved handlers are wrappers under their old names, and the render functions keep every widget, key and layout while drawing the core's data. Three wrappers that had no caller left were dropped (`_apply_protein_geometry`, `_split_sdf_records`, `_PICKER_MIN_BOX_SIZE`). `app.py` went from 1,857 to 1,417 lines. One deliberate difference: the geometry command reads the receptor PDB directly instead of through `st.cache_data`, once per command.
- **Tests:** existing test files are unchanged (`git status`: only new test files). 68 new hermetic tests:
  - `tests/test_ui_core_box_picker.py` (24)
  - `tests/test_ui_core_chat.py` (17), which uses fake parse functions only
  - `tests/test_ui_core_save_results.py` (14), with a real `WorkflowStateManager` and real bundles in `tmp_path`
  - `tests/test_ui_core_results_view.py` (13)
  - The 16.1 AST guard globs `ui/core/*.py`, so it covers the new modules.
- **Results:**
  - Hermetic suite: 1207 passed, 20 skipped. All skips are environmental: streamlit, pandas and plotly are absent from script-runner, and the integration services aren't reachable from a `--no-deps` run.
  - `ui` tier: 343 passed (the 275 from 16.1, unchanged, plus the 68 new tests).
- **Real-data check (2026-10-08), headless**, as in 16.1: a side Streamlit container (`ui-check-162`) on this tree, on the live network with `--volumes-from mcp-ui`. It got only the MCP URLs and a local Ollama endpoint; the paid LLM key wasn't passed in, and no LLM was called. A scratchpad Playwright driver reused `benchmark_gui_browser.Driver` with a 3-ligand Local Files job, `job_20261008_090234_2129aa`.
  - **Geometry and box:**
    - Before any receptor existed, `set box center as protein center` replied "fetching and preparing it now". Then "Protein center set to (…)" arrived and Center X filled in (the deferred path).
    - `use vina` / `use moldina` were answered.
    - Box X + / − stepped 20 → 21 → 20.
  - **Run:** the run completed and replied.
  - **Results** (also checked again after a sidebar Load):
    - `show history` was answered.
    - `save results as t162` saved. Saving it again showed the conflict with "Save as t162_HHMMSS"; Overwrite saved again and the conflict buttons cleared.
    - 3 pdbqt pose downloads and 12 other files were listed; "Docked with Moldina (PSO)" and the Session Log were shown.
    - The pose picker reads "Mode 2 (-7.90 kcal/mol)" after selection.
  - No page exception at any point.
  - The first driver run stopped at the conflict step on a driver selector bug: the text "Save results as…" also appears in the chat reply. It was fixed and rerun via Load; two more driver timing fixes followed. None was an app problem.
  - Cleaned up afterwards: the side container, both job dirs (the run and its box-picker prep job) and the `ligands3.sdf` upload. `orchestrator_output/` lists as before.
- **Live `ui` restarted** (`docker restart mcp-ui`, 16.1's lesson), and a headless smoke check passed: healthy, `show history` replied, no page exceptions, 20 Load buttons.
- **Docs:** `docs/GUI_GUIDE.md` "Code Structure" (the four modules), `README.md`'s tree, `docs/STATE_PERSISTENCE_STRATEGY.md` (save-as now in `ui/core/save_results.py`), `docs/LLM_ORCHESTRATION.md` (the GUI's geometry command), and the docstrings of `ui/core/form.py` and `interactive_session.resolve_prepared_protein_pdb_path`, which pointed at the old `ui/app.py` names (found by a repo-wide grep).

### Review Stage R1 — covers 16.0–16.2 — DONE (2026-10-08)
The extraction is now load-bearing for both GUIs. Check that it preserved behaviour, that no Streamlit import leaked into `ui/core`, and that the stdout routing is correct under concurrent runs. Report: `docs/reviews/stage_16_r1.md`.

Planning pass: `C:\Users\radek\.claude\plans\tender-wondering-kettle.md`.

**Scope:** `7751701..2df69ec`, the three stage commits plus the test-only CI fix `2df69ec`, which is reviewed here so there is no review gap. Rules §5 is not triggered by the range.

**Method:**
- `/code-review` (high effort).
- `/simplify`, report-only, with the four angle agents.
- A scripted old-vs-new diff of all 42 moved functions.
- A runtime import check, the exception pass, the 16.0 numbers checked against the JSON.
- A headless real-data run on a side container.

**The three questions:**
- (a) **Behaviour preserved:** only mechanical renames remain in the 42 pairs.
- (b) **No leak:** nothing from streamlit, nicegui, `ui.app` or `ui.session_state` loads, even transitively. A transitive guard test was added.
- (c) **The routing was correct, but at the wrong depth** (see Quality below).

**Owner decisions:**
- Replace 16.1's stdout proxy with an `on_message` sink.
- Fix the pre-existing double receptor prep now.

**Correctness (6, all fixed, each with a test that fails on `2df69ec`):**
1. A geometry chat command during a running box-picker prep started a second prep and orphaned the first. Pre-existing; see the Changelog.
2. `_ThreadRoutingStdout` recursed forever on `copy.copy(sys.stdout)`. It is now removed.
3. `benchmark_gui.py --from-driver` lost every finished window when the driver's output ended mid-window. The new `CueError` carries them, and they are saved.
4. *(2026-10-11, owner's request)* A geometry command during a running prep could use the session's older protein. It is pre-existing; the running-prep check now comes first.
5. *(2026-10-11)* Several geometry commands sent during one prep kept only the last. #1 introduced this and it was caught before commit. The field is now `pending_geometry_targets`, an ordered tuple.
6. *(2026-10-11)* A run's last log lines never reached the chat. It is pre-existing; it was Deferred #1(a), and it is the only deferral users saw on every run. The bridge is drained once more after it ends.

**Quality:**
- **8 fixed:**
  - **The per-run sink.** `WorkflowOrchestrator(on_message=print)`; the bridge passes its queue, and nothing touches `sys.stdout`.
  - **Reuse:** `ContainerStatsSampler.summary()`; one `ui.core.state.reply()` instead of three `_reply` copies; `common.file_io.load_json_dict` in two readers.
  - **Dead code:** four dead `ui/app.py` wrappers, an unused import and a misleading comment; the split docs list.
  - **The transitive import guard.**
  - **Added 2026-10-10, both first declined:**
    - the two needless "session is None" guards in `ui/core` (the helper tests' fixture now seeds a session the way `init()` does);
    - one `describe_revision()` shared by the CLI and GUI history tables. It exposed a pre-existing inconsistency: the CLI's history named `get_current_revision()`, which counts state updates. On the owner's decision it now reports the parameters revision, as the GUI does (see the Changelog).
- **6 deferred with triggers** (Future Work below): 3 to 16.4/16.6, and 3 conditional ones (16.3–16.7) that the owner moved from declined on 2026-10-09.
- **8 declined with reasons.**

**Exception pass:** clean. **16.0 tooling:** every number matches the JSON.

**Compatibility:** the new `on_message` parameter has a default, and every caller passes keywords. The orchestrator runs only in-process (CLI, `ui`), so no image is rebuilt.

**Verified:**
- Hermetic suite: 1221 passed, 20 skipped (from 1207).
- `ui` tier: 1382 passed, 12 skipped. The AppTest files changed only in the renamed pending-targets key.
- Fail-before: in a worktree on `2df69ec`.
- Real data, `job_20261008_101439_7b5049` with a concurrent prep:
  - STEP 1–5 appear exactly once each in the run's message;
  - the deferred geometry path applied the centre.
  
  The test data was removed afterwards.
- Live `mcp-ui` restarted, and the smoke check passed.

### Stage 16.3 — NiceGUI service skeleton & layout — DONE (2026-10-12)
- `ui_nice/` app; `Dockerfile.ui_nice` (`USER appuser`); compose `ui-nice` (port 3001, mounts, `/health`, healthcheck); write-path audit (finding 5).
- Layout: header with a settings dialog, a collapsible chat drawer, tabs, a splitter.
- User-fixture harness with the AppTest-equivalent fakes (FakeBridge, viewer recorder, `tmp_path` OUTPUT_BASE, stubbed Ollama).
- Draft the parity table.

**Exit:** the container is healthy as non-root, and a smoke render test passes.

**Planning pass (2026-10-12, plan `C:\Users\radek\.claude\plans\indexed-knitting-mango.md`):**
- **Test config.** NiceGUI's `user_plugin` resolves `main_file` relative to the ini file, and the root `pytest.ini` must not load a plugin the hermetic suite lacks. So the tier has its own `ui_nice/pytest.ini`, run with `-c`.
- **Write paths.** The new risk is not a non-root UI as such: the MCP services already run as uid 1000. It is two UI processes with *different* uids, root Streamlit and uid-1000 NiceGUI, sharing sessions. The audit found:
  - uploads (`ui/app.py`);
  - settings (`ui/settings.py`);
  - `saved_results/` (`interactive_session.py`);
  - the job dir and `checkpoints/` (`WorkflowStateManager`).
  The job's JSON files are all tmp + `os.replace`, which needs only directory permission.
- **Viewer recorder deferred.** It waits for 16.5, since no NiceGUI viewer exists yet to record.

**What was built (2026-10-12):**
- **Service:**
  - `Dockerfile.ui_nice`: `nicegui==3.17.1`, `pytest-asyncio==1.4.0`, `plotly==7.1.0` and `pandas==3.0.6` (the `ui` image's versions); `USER appuser`; a `HEALTHCHECK` on `/health`.
  - The compose `ui-nice` service (`mcp-ui-nice`, `127.0.0.1:3001`) copies `ui`'s mounts, environment and `depends_on`.
  - `docker_build.sh` / `.ps1` gained a `ui-nice` entry.
  - The installer still checks Streamlit's health URL until 16.8.
- **`ui_nice/`:**
  - `app.py` has the `/health` route and the `/` page. The page builds a fresh `GuiSession(worker_cap=WORKER_CAP)` per client and calls `layout.build_page(state)`. The worker cap is read once at import; it is config, not per-user state.
  - `layout.py` draws:
    - the header: title, Settings, chat toggle;
    - the settings dialog (content in 16.7);
    - `ui.right_drawer` chat, open by default, rendering `state.messages` as markdown;
    - the tabs Setup / Results / Sessions;
    - a `ui.splitter` in Setup.
  - Placeholders name the stage that fills each region. `PageParts` hands the containers to 16.4–16.7.
- **Write-path fixes (finding 5),** all best-effort like `ensure_shared_directory`:
  - `ensure_shared_directory()` for the upload dir (`ui/app.py:_save_upload`), `saved_results/` (`save_results_bundle`) and the job dir plus `checkpoints/` (`WorkflowStateManager.__init__`).
  - `ui/settings.save_settings` now uses `atomic_write_json`.
  - **Not in the plan:** `common/job_log.append_job_log` makes a new `job.log` mode 0o666. The real-fs check (below) showed that `job.log`, which is appended in place, blocked uid 1000's checkpoint *and* bundle saves even with every directory fixed. Without this, the directory fixes alone fixed only uploads.
  - Still needing the documented one-time `chown` (Linux only): files the root GUI created before 16.3, an upload overwritten under the same name, and deleting a root-created job dir. See `docs/DOCKER_DEPLOYMENT.md`.
- **Tests:**
  - `tests/ui_fakes.py`: `FakeBridge`, `prep_done_bridge` and `FIXTURE_PDB` moved out of `tests/test_ui_apptest.py` unchanged. It imports them now; that is the only change to that file.
  - `tests/nicegui_harness.py`: the autouse isolation fixture, loaded as a plugin by `ui_nice/pytest.ini`.
  - `tests/test_nicegui_layout.py` (6):
    - `/health`;
    - title, tabs and greeting;
    - the splitter;
    - the settings dialog opens and closes;
    - the drawer toggles;
    - two clients get two distinct `GuiSession`s, the first guard for finding 8.

    The dialog test asserts `dialog.value`: the User fixture's visibility check reads `element.visible`, which a once-opened dialog keeps.
  - `tests/test_nicegui_parity.py`: the **parity table** with 127 rows. Every Streamlit-tier test is a row:
    - 66 AppTest rows: 1 ported, 60 to 16.4–16.7, 5 N/A;
    - 27 helper rows: 26 `core:`, 1 to 16.4;
    - 28 `session_state` rows: 26 `core:`, 2 N/A;
    - 6 adapter rows, all N/A.

    Three hermetic checks enforce it (AST only, no GUI import, so CI runs them):
    - every Streamlit-tier test has exactly one row;
    - the list of Streamlit-tier files is complete;
    - every `core:` / `ported:` target exists, and every N/A row has a reason.

    It caught a missing row during this stage: the new `_save_upload` test.
  - Core gaps closed so the `core:` rows are true:
    - six cases added to `tests/test_ui_core_state.py`: None values kept, a box group with ≠ 3 values skipped, no algorithm keeps the selector, a Vina load keeps its workers, clear-picker no-op, Moldina default;
    - `test_viewer_click_fills_in_the_placeholder_size` now also covers an unset size.
  - Shared-dir tests (POSIX, `umask_022` fixture in `tests/conftest.py`):
    - WSM dirs 0o777 and `job.log` 0o666;
    - `saved_results/` 0o777;
    - the upload dir 0o777 (ui tier);
    - `save_settings` replaces the file (new inode, no `.tmp` left).
- **Results:**
  - Hermetic suite: 1361 passed, 21 skipped (R1: 1221 / 20). The new skip is `test_nicegui_layout.py`.
  - Whole suite in the `ui` image: 1523 passed, 15 skipped.
  - `ui-nice` tier: 135 passed.
- **Real checks:**
  - **Container:** `docker compose up -d --no-deps ui-nice` → `healthy`, `uid=1000(appuser)`, `/health` → 200 `{"status":"healthy"}`, `/` → 200.
  - **Headless Chromium** (Playwright 1.55, `--network container:mcp-ui-nice`):
    - title, tabs and greeting visible;
    - the drawer slid off-screen and back (x 980 → 1400 → 980);
    - the settings dialog opened and closed;
    - dragging the splitter widened the form side 412 → 612 px;
    - the Results tab switched;
    - no console or page errors.
  - **Linux-fs permission check** (named volume, since Docker Desktop bind mounts don't enforce bits). As root in the `ui` image: an orchestrator-style job dir, a parameters checkpoint, an upload and a bundle. Then as uid 1000 in the `ui-nice` image: a checkpoint, a new upload and a second bundle.
    - `HEAD`: all three failed with `Errno 13`: `job.log` ×2 and `uploads/`, whose dirs were 0o755.
    - This tree: all three OK; `checkpoints/`, `saved_results/` and `uploads/` are 0o777 and `job.log` is 0o666.
- **For 16.4:**
  - *(Done in 16.3, 2026-10-12, owner's call.)* `GREETING_MESSAGE` (shared `ui/core`) now says "use the form on the left", which matches NiceGUI, where the chat drawer is on the right. In Streamlit the form column sits right of the chat, so the greeting there is off until Streamlit is removed in 16.8.
  - `_save_upload` moves to `ui/core` with NiceGUI's upload, and its parity row becomes `core:`.
- **Docs:**
  - `docs/DOCKER_DEPLOYMENT.md`: a new "GUI (NiceGUI) Tests" section, the Linux `chown` note, both GUIs in the security model, and the Grafana example moved from host port 3001 to 3002, since `ui-nice` now uses 3001.
  - `docs/GUI_GUIDE.md`: the intro and `ui_nice/` in "Code Structure".
  - `docs/INSTALLATION.md`: port 3001.
  - `README.md`: the test command and tree.
  - `workplan_creation_guide.md`: the tier note.

### Stage 16.4 — Setup tab & chat drawer — DONE (2026-10-12)
- Setup tab:
  - Input modes (RCSB, local upload, folder).
  - Parameters and the Advanced section (parallel, worker caption, algorithm, CPUs per ligand).
  - Docking Box fields.
  - Run, Stop, and redock through a confirm dialog; Save Session, New Session, Reset.
- Live progress and the job log via `ui.timer`.
- Chat drawer with all commands, with the LLM running via `run.io_bound`.
- Port the matching tests from the parity table.

**Exit:** those parity tests are green.

**Planning pass (2026-10-12, plan `C:\Users\radek\.claude\plans\adaptive-questing-mitten.md`):**
- **Deferrals taken in:** R1 #1 (the run's log), #2 (a parse in flight), #6 (for the functions wired now), and Phase 15's "CPUs per ligand" number input.
- **Not triggered:** R1 #3, cached reads, because the 16.4 timer reads only `docking_progress.json` and the bridge queue, so it moves wholly to 16.6. R1 #5, `GuiDeps`, because one controller per client holds `output_base` and the bridge class.
- **Widgets ↔ `state.form`:** kept in step explicitly, not with `bind_value`. That is deterministic under the User fixture, and there's no 0.1 s binding poll per field.

**What was built (2026-10-12):**
- **`ui_nice/`:**
  - `controller.py`: `PageController`, one per client. It holds the state, `output_base` and the bridge class (looked up at call time, so test patches reach it). Each handler runs a `ui/core` action, then `sync()`, which has each view update only the widgets whose value differs.
  - **The timer:** `tick()` runs every 1 s. It processes both bridges, then redraws only while a job runs, plus once more after it ends (Streamlit's `bridge_was_running` rule). One tick runs before the first draw, so a job that already finished is handled first.
  - `setup_tab.py`:
    - input mode with three panels; RCSB IDs that post their chat reply on blur/Enter, not per keystroke;
    - `ui.upload` for protein and ligands, the bytes saved in `run.io_bound`, with Clear buttons;
    - Docking Box; the "Current parameters" summary;
    - Advanced: algorithm, pH, Exhaustiveness, "CPUs per ligand" as a `ui.number`, Parallel, workers bounded by `form.max_workers`, the cap warning and caption;
    - session name; Run / Save Session / New Session / Reset with Streamlit's enable rules and tooltips;
    - an inline action error; a run card with progress, "Currently docking", and Stop / "Stop requested";
    - a persistent redock dialog with Confirm / Cancel.
  - `chat_drawer.py`: the session label; messages drawn incrementally (only new ones are appended; a replaced list is redrawn); a **Run log** `ui.log`; the input. Commands go through `chat.submit`; anything else is parsed in `run.io_bound` with the input disabled and a "Parsing with LLM..." spinner, then applied with `parse_context`.
  - `widgets.py`: a `markdown()` with markdown2's `code-friendly` extra (see Findings).
  - `layout.py`: `build_page(state, output_base)` wires these and returns them in `PageParts`. `app.py` gives each client its settings and LLM client.
- **`ui/core`** (hermetic tests for all of it):
  - **R1 #1:** `GuiSession.run_log`. `run_docking` / `confirm_redock` start a fresh list; New Session and Load clear it; `process_docking_bridge` extends it instead of appending to `messages[-1]`.
  - **R1 #2:** `chat.parse_context()` and `apply_parsed_message(..., context=)`. The context also holds the interactive session, which catches New Session (it leaves the parser alone).
  - Moved out of `ui/app.py`, so both GUIs share them: `form.params_summary`, `form.commit_protein_id` / `commit_ligand_ids`, `form.max_workers` (bound + clamp), and the new `ui/core/uploads.py` (`save_upload` and the params/reply side of the upload callbacks, with `announce=` for Streamlit's re-fired callbacks).
  - `form.reset_session`: NiceGUI's Reset keeps the state object, settings and LLM client.
  - `ui.settings.build_llm_client` (from `ui/session_state.py`).
  - **R1 #6:** the Streamlit-only remarks on the wired functions reworded.
- **Streamlit:** `ui/app.py`'s handlers delegate to the moved helpers. It shows the new **Run log** expander under the chat history. `session_state` maps `run_log` to `_run_log` (seeded in `init()`). No widget or key changed.
- **Tests:**
  - `tests/nicegui_harness.py`:
    - the autouse `page` fixture seeds each client's `GuiSession` before drawing and records every page;
    - a 50 ms timer;
    - `element()` (sees hidden elements, unlike `user.find`), `set_value`, `open_advanced`, `send_chat`, `eventually`, `with_worker_cap`;
    - the AppTest scenarios (two revisions, completed with artifacts).
  - `tests/ui_fakes.py` gained `RunningBridge` and `FinishesWhileStreaming`.
  - `tests/test_nicegui_setup.py` (36 cases) and `tests/test_nicegui_chat.py` (15).
    - 26 AppTest rows ported under their own names.
    - New cases for: the redock dialog, Stop, progress, uploads, the blur commit, Reset / New Session, the parse-in-flight drop, the disabled input, an LLM failure, the Run log, and underscores in replies.
  - **Parity:** every 16.4 row is now `ported:` or `core:`, and `16.4` is no longer a pending target. Two Save Session rows whose second half needs **Load** were re-targeted to 16.7. One new AppTest (`test_run_log_is_shown_apart_from_the_chat`) got its row.
  - **Core:** `tests/test_ui_core_uploads.py` (11), plus 9 cases in `test_ui_core_state.py`, 3 in `test_ui_core_chat.py` and 2 in `test_ui_core_run_control.py`. Two old run-control cases that pinned the log inside the chat message were rewritten to the new contract, and two existing cases gained `run_log` asserts (New Session, Confirm redock).
- **Results:**
  - Hermetic suite: 1387 passed, 23 skipped (16.3: 1361 / 21). The two new skips are the NiceGUI test files.
  - Whole suite in the `ui` image: 1550 passed, 17 skipped (16.3: 1523 / 15).
  - `ui-nice` tier: 187 passed (16.3: 135).
- **Real-data check (2026-10-12), headless:**
  - **Setup.** The live `mcp-ui-nice` runs under another compose project on its own network and can't reach the MCP services. So the check used a side container (`ui-nice-check-164`, this tree via `--volumes-from mcp-ui`, the live network, local Ollama `gemma3:4b`, a throwaway settings path, so no paid LLM). It was driven by Playwright 1.55 with copies of `uploads/receptor.pdb`, `crystal_ligand.mol2` and `ATP.sdf` renamed `check164_*`.
  - **Run 1** (`job_20261012_073305_f32a62`, Moldina, 2 ligands, box on the crystal ligand's centre):
    - the uploads set the parameters;
    - Run Docking was disabled while the job ran;
    - the Run log streamed STEP 1–5 and "WORKFLOW COMPLETED SUCCESSFULLY";
    - the chat had "Workflow completed successfully!" exactly once and no STEP lines.
  - **Redock:** Center X + 1 → the dialog showed "1. Run docking / 2. Generate visualization" → Confirm → completed.
  - **Chat:** `use vina` and `show history` were answered. "set pH to 6.5" went to the real LLM: the input was disabled while it parsed, and the pH field read 6.5 afterwards.
  - **Stop:** the job ended `cancelled` ("stopped on request — 0 docked"). A second pass after the markdown fix (`job_20261012_073617_5a5797`) clicked Stop at STEP 4: "Session stopped." showed, Run Docking came back, and the file names kept their underscores.
  - No console or page errors in either pass.
  - **Cleaned up:** the side container, both job dirs and the `check164_*` uploads (`orchestrator_output/` back to 184 entries).
- **Live `mcp-ui` restarted** (core modules changed, 16.1's lesson). The headless smoke check passed: healthy, `show history` replied, no exceptions, 25 Load buttons.
- **Findings during the stage:**
  - **Underscores lost in NiceGUI's chat** (real-data check). markdown2 reads `check164_crystal_ligand` as `check164<em>crystal</em>ligand` and `prepare_ligands` as `prepareligands`. Streamlit's CommonMark never treats `_` inside a word as emphasis. Fixed in the new code with `code-friendly`, so only `*` marks emphasis; the replies use only `*`. Test: `test_underscores_in_chat_replies_are_not_italics`.
  - **`user.find` sees only visible elements,** including not the contents of a closed expansion. The harness's `element()` uses `ElementFilter(only_visible=False)`, and tests open Advanced before touching its fields, as a user must.
  - Run Docking during a running session: see the Changelog.
- **Docs:**
  - `docs/GUI_GUIDE.md`: the intro (what NiceGUI now has), the Run log and in-flight parse, the CPU number field, Code Structure (`uploads.py`, the new `form` helpers, `run_log`, `parse_context`, the `ui_nice` modules).
  - `docs/DOCKER_DEPLOYMENT.md`: the harness additions.
  - `README.md`: the tree.
  - `CHANGELOG.md`: v2.0 gained 16.3 (missing since that stage) and 16.4.

### Stage 16.5 — 3Dmol viewer port & box picker — DONE (2026-10-12)
Custom element (finding 4); box picker flow (load receptor, click → fields, ± steppers, geometry commands); results-mode viewer. Port the viewer and picker tests. The owner checks in a browser that the camera persists.

**Exit:** tests are green, the owner's viewer check passes, and the re-render timing is recorded.

**Planning pass (2026-10-12, plan `C:\Users\radek\.claude\plans\nifty-percolating-llama.md`):**
- **Owner decision:** the results mode is built and tested in the element only. 16.6 places it in the Results tab with the pose pickers.
- **Transport.** NiceGUI's `update()` resends *all* of an element's props (`Element._to_dict`). So:
  - the scene (receptor PDB, ligands, mode) goes in constructor props, sent once;
  - the box and the poses go by `run_method`, deduplicated in Python;
  - a new receptor gets a new element.
- **The User fixture fires custom events with arguments** (`UserInteraction.trigger(event, args)`). So a test sends `atom_click` the way the browser does, and needs no recorder. The element's attributes record what was sent.
- **R1 Deferred #4 (a Stop for the prep job): not triggered.** Parity first: Streamlit has no such Stop, so none was added.

**What was built (2026-10-12):**
- **`ui_nice/mol_viewer.py` + `mol_viewer.js`:**
  - **The element:** `MolViewer(receptor_pdb, ligands, mode=, center=, box_size=)`. `index.html`'s scene code was ported, without its `postMessage` layer: the cartoon, affinity-coloured poses and the 5 Å residues; in picker mode the inside-box residues, the 12-cylinder outline, the centre sphere, the RGB axis arrows and labels, the hint and the clicked-atom label.
  - **One viewer:** `zoomTo()` runs only in `mounted()`. `set_box()` / `set_ligands()` redraw in place, so the camera is kept.
  - **Wiring:** a `ResizeObserver` follows the splitter. 3Dmol is served by `serve_vendor_files()` at `/mol-viewer-vendor` and loaded as a classic script (S2).
  - **`?perf`:** the line format is unchanged (`mode=box_picker` / `view` / `box` / `ligands`), so `benchmark_gui_browser.py` parses it as it is.
  - **The clicked atom's label** shows while the box is centred on that atom.
- **`ui_nice/box_picker_panel.py`:** `BoxPickerView` (a controller view), on the Setup splitter's right side. Its states: preparing (spinner), Load, receptor gone (Reload), and loaded (six steppers, the viewer, the captions, the 20 Å placeholder note, Discard).
  - A failed Load's message shows inline; `box_picker_error` stays until the next Load or Discard.
  - The receptor is read in `run.io_bound`, once per receptor; a stale read is dropped.
  - Every `sync()` draws the Docking Box fields, which stay the only box state.
  - `ui/core/box_picker.py` is used unchanged.
- **Also changed:**
  - `layout.py`: `PageParts.box_picker`.
  - `app.py`: the static route.
  - `setup_tab._on_text`: typing in a Docking Box field syncs the page, so the picker box follows.
  - `controller.tick()`: see the Changelog.
- **R1 Deferred #6, the box-picker share:** the Streamlit remarks moved from `apply_viewer_click` / `step_box_size` to their `ui/app.py` wrappers. The #4 trigger comment now says 16.5 added no Stop.
- **Tests:**
  - **New: `tests/test_nicegui_box_picker.py`, 27 cases.**
    - The 15 parity rows ported under their AppTest names.
    - Panel cases: Load without a protein, Load → prep → viewer, a prep running, Discard, a receptor gone from disk, New Session.
    - Element cases: view mode, `set_ligands` / `set_box` sending only a change, an unknown mode.
  - **Harness:** `viewer()`, `viewer_shown()`, `atom_click()`, `load_picker_receptor()`.
  - **Parity:** every 16.5 row is now `ported:`, three of them with a note, and `16.5` is no longer a pending target.
- **Results:**
  - Hermetic suite: 1387 passed, 24 skipped (16.4: 1387 / 23). The new skip is the new NiceGUI file.
  - Whole suite in the `ui` image: 1550 passed, 18 skipped.
  - `ui-nice` tier: 214 passed (16.4: 187).
- **Real-data check (2026-10-12), headless:**
  - **Setup:** a side container `ui-nice-check-165` on the live network (this tree via `--volumes-from mcp-ui-nice`, local Ollama `gemma3:4b`, a throwaway settings path, `127.0.0.1:3005`). It was driven by Playwright 1.55 with `benchmark_gui_browser.Driver`.
  - **Load:** a Local Files upload of the benchmark receptor, then **Load receptor for box picking** → the viewer in about 1.8 s.
  - **Camera:** `getView()` was unchanged after a drag-rotate followed by 10 Box X ± steps (the box back at 20.000), after a typed Center X (caption "Box center: (21.00, …)"), and after a canvas atom click (Center X became the atom's).
  - No console or page errors.
  - **Cleaned up:** the side container's eight prep job dirs and the upload (`orchestrator_output/` back to 186 entries). The side container was kept for the owner's check, then removed.
- **Owner's browser check: passed (2026-10-12)** on the side container: after a rotate or zoom, the camera stayed through atom clicks, ± steps and typed values, and the viewer resized with the splitter. During the check the owner hit the upload `Errno 13`, fixed the same day (see the Changelog).
- **Timing** (in `docs/GUI_GUIDE.md`, "Stage 16.5 interim"):
  - a box step is now a box-only redraw: median 143 ms, camera kept (Streamlit: a 184 ms full rebuild that reset the camera);
  - the fields update about 94 ms after a click and the viewer about 222 ms after it;
  - the latency snippet reads 726 ms against Streamlit's 491 ms, but that is Quasar's button ripple (about 760 ms) and the next button's hover tooltip (about 390 ms), which Streamlit doesn't have;
  - **for 16.8:** decide whether the snippet should ignore `.q-ripple` / `.q-tooltip` mutations.
- **Found during the stage:**
  - **3Dmol labels are slow:** `addLabel` draws a texture and re-renders, and `removeLabel` / `removeAllLabels` re-render. The first `setBox` recreated the X/Y/Z labels and took 298 ms. The labels are now made once (`noshow`) and moved (`label.sprite.position`).
  - **The viewer had collapsed to 300 px:** `h-full` inside a parent with only a min-height gives no height. The box has a height of its own (55vh, at least 400 px).
  - The prep-finished-before-tick redraw gap: see the Changelog.
- **Docs:**
  - `docs/GUI_GUIDE.md`: the intro, the NiceGUI box picker, the `?perf` row, the 16.5 timing, Code Structure.
  - `docs/DOCKER_DEPLOYMENT.md`: the viewer harness.
  - `README.md`: the tree.
  - `CHANGELOG.md`: 16.5.

### Review Stage R2 — covers 16.3–16.5 — DONE (2026-10-12)
Report: `docs/reviews/stage_16_r2.md`. Focus: the event loop is never blocked; no module-level per-user state; the non-root write paths work.

Planning pass: `C:\Users\radek\.claude\plans\plan-and-do-review-zazzy-wozniak.md`.

**Scope:** `11b5b52..3bb9cdb` (16.3, the greeting fix, 16.4, 16.5). Rules §5 got a light check only (the new `ui-nice` service: `127.0.0.1` binding, `ui`'s mounts and env, `/health`); the full review is R3's.

**Method:**
- `/code-review` (high effort).
- `/simplify`, report-only, with the four angle agents.
- (a) Every handler and the timer traced into `ui/core`; the slow calls timed on the live stack's Docker Desktop bind mount.
- (b) A grep for module-level mutable state, followed into the clients' state.
- (c) 16.3's Linux named-volume check re-run (root, then uid 1000), now with bundle overwrite and settings.
- The exception pass, and a two-client headless run on a side container.

**The three questions:**
- **(a) Not held, now fixed where it matters.** These blocked every client:
  - `save results as`: 34–37 s for a real 17 MB session;
  - the geometry command's receptor read: 35–80 ms;
  - the timer's progress read and the box picker's `exists()`: ~10 ms and ~3 ms per client, every second and every keystroke.

  All now run in `run.io_bound`: `save_results` split into plan / `write_bundle` / finish, `box_picker.read_protein_geometry`, and views' async `poll()`. While a save runs, `controller.busy` holds the session. Run, Confirm and Save Session (150–600 ms) are deferred, at the owner's call.
- **(b) Clean.** Only constants and config at module level. `PREP_SERVICES` went into each client's parser by reference (never mutated) and is now copied.
- **(c) Two gaps, fixed** (owner's choices):
  - a bundle the other uid saved couldn't be overwritten → a bundle's directories are now shared;
  - a same-named upload replaced an earlier session's file → each upload gets its own directory.

**Correctness (7, all fixed, each with a test that fails on `3bb9cdb`):**
1. A run that ended before the first tick was never drawn. The bridge processors now return "changed", and the tick redraws on change or while running (this also replaces 16.5's `prep_pending` special case).
2. An unreadable receptor was re-read forever with nothing shown.
3. The cross-uid bundle overwrite (above).
4. The flat uploads directory (above; pre-existing in Streamlit, see the Changelog).
5. The stale-parse guard missed a Load of a session without saved parameters; the context now holds the job id.
6. A second ligand drop replaced the first (owner: append, Clear empties).
7. Reset left the box picker's Load message up.

**Quality:**
- **8 fixed:**
  - a sync no longer starts nested syncs (a `syncing` guard);
  - the `ensure_shared_directory` docstring;
  - one upload helper, saving a drop in one `io_bound` trip;
  - `viewer_box_size()`;
  - `chat.parse_failed()`;
  - the `PREP_SERVICES` copy;
  - the tick rule;
  - the "Currently docking" labels are retexted, not rebuilt.
- **12 declined, with reasons.**

**Deferred with triggers (3):**
- Run / Confirm redock / Save Session's file work on the loop;
- the 16.6 Save-as conflict buttons must copy off the loop;
- 16.7's Load / Delete / restore must check `controller.busy`.

See Future Work.

**Exception pass:** clean. The one new broad catch, the background save's, turns any failure into a "Save failed" reply.

**Verified:**
- Hermetic suite: 1398 passed, 24 skipped.
- `ui` image: 1561 passed, 16 skipped.
- `ui-nice` tier: 222 passed.
- Fail-before: 8 NiceGUI and 10 core tests, in a worktree on `3bb9cdb`.
- Real data, two clients: B's chat replies took 42–61 ms during A's real run and A's save, and B saw none of A's state. The test data was removed afterwards.
- Live `mcp-ui` and `mcp-ui-nice` restarted, and the smoke check passed.

### Stage 16.6 — Results tab — DONE (2026-10-12)
- Affinity chart (`ui.plotly`), pose pickers, and `ui.aggrid` for the ligand and pose lists.
- Downloads via the validated route (finding 3).
- Save Results As with conflict handling, the Session Log viewer, and the comparison table.
- Switch to Results automatically when a run finishes.
- Tests include path-traversal rejection on the route.

**Exit:** parity tests are green.

**Planning pass (2026-10-12, plan `C:\Users\radek\.claude\plans\mossy-tinkering-hippo.md`):**
- **Deferrals taken in:** R1 #3 (no uncached reads on the timer path) and R2 #2 (the conflict buttons copy off the loop).
- **Owner-approved choices:**
  - the tab switches on a *completed or failed* run, and a stopped one stays on Setup;
  - while a run goes, Results shows the status and the Session Log, and points to Setup's run card for progress and Stop (no second copy).

**What was built (2026-10-12):**
- **`ui/core`** (hermetic tests):
  - `results_view.read_results_data` does all of one result's reads at once: receptor, poses, pose downloads per format, other files.
  - `job_log_if_changed` re-reads `job.log` only on a changed (mtime, size); `job_log_tail`.
  - `resolve_job_file` is the route's security boundary: a plain `job_*` id, a resolved path inside that job dir, not `saved_results/`, a regular file. `job_file_url` builds the link.
  - `save_results.plan_conflict_save`; Streamlit's `resolve_save_conflict` is now built on it, and its behaviour is unchanged.
- **`ui_nice/`:**
  - `results_tab.py`: `ResultsView` with inner tabs Session Viewer / Compare Sessions.
    - **Reads:** `sync()` does no I/O. A change of what is shown (load key: viewed job, bridge, running, `job_done`) starts one `run.io_bound` read; a stale read is dropped. `poll()` refreshes the running log.
    - **Order:** status → "Docked with" → chart (400 px scroll) → splitter (viewer | Ligands + pose grids) → Save results as… → Session Log → Docked Poses / Other Files links.
    - **Save panel:** its block reason is computed in `run.io_bound`, keyed on session, state manager, running job, pending params and the load.
  - `controller.py`: `start_save()` serves the chat, the panel and the conflict buttons. `show_results` is called by `tick()` when `job_done` flips on a completed or failed run.
  - `app.py`: `GET /files/{job_id}/{rel_path:path}` → `FileResponse`, or 404.
  - `layout.py`: `PageParts.results`, and wires `show_results`.
- **Deviation from the 16.0 amendment:** the grids use `cellClicked`, not `selectionChanged` + `get_selected_row()`. Its args carry the row, and the User fixture can fire it. `rowClicked` was the first choice, but NiceGUI 3.17.1 can't send it: `stringifyEventArgs` fails in the browser, found in the real-data check and confirmed with a minimal probe page. The tests had passed, because the User fixture never serializes.
- **Tests:**
  - **Hermetic:** `test_ui_core_results_view.py` +22 (reads, log, route checks incl. traversal, NUL, symlink escape); `test_ui_core_save_results.py` +2.
  - **New `tests/test_nicegui_results.py`, 35 cases:**
    - the 8 parity rows, ported under their names;
    - the panel and conflict saves copying off the loop;
    - the auto-switch (completed, failed, crashed vs. stopped);
    - the running log growing, the pose click keeping the viewer, the chart, empty / no-results / failed / missing receptor, the save panel for the active session only, New Session, the comparison table;
    - the route: serves, 404 for 8 bad paths, streams more than one body chunk (ASGI called directly).
  - **Harness:** `results_loaded`, `open_results`, `completed_job_on_disk`, `Page.results` / `Page.tab`.
  - **Parity:** every 16.6 row is now `ported:`, and `PENDING_STAGES = {"16.7"}`.
- **Results:**
  - Hermetic suite: 1420 passed, 25 skipped (R2: 1398 / 24).
  - `ui` tier (Streamlit): 415 passed.
  - `ui-nice` tier: 257 passed (R2: 222).
- **Real-data check (2026-10-12), headless:**
  - **Setup:** a side container `ui-nice-check-166`. It ran this tree with `--volumes-from mcp-ui-nice` on the live network, the local Ollama `gemma3:4b` and a throwaway settings path. It was driven by Playwright 1.55 with `check166_*` copies of the 16.4 receptor and ligands (box at the crystal ligand's centre).
  - **Run:** a 2-ligand Moldina run (`job_20261012_191311_60b82c`), after which the page switched to Results by itself. The chart and the viewer showed: 3 models, drawn in the tab that had been hidden.
  - **Poses:** a drag-rotate, then a pose-row click. "Mode 2 (-9.40 kcal/mol)" was shown, and `getView()` was unchanged.
  - **Downloads:** 15 download links. The 3 fetched by the driver, plus `job.log` and a 59 KB pose file fetched from the host, gave 200. `..%2F`, `%2e%2e%2F`, `saved_results/…`, `uploads/…` and a directory all gave 404.
  - **Save:** a panel save, then the same name → conflict → **Save as `check166_191331`** → the same name again → **Overwrite**. Meanwhile a second client's `show history` replied in 106 ms.
  - No console or page errors.
  - Four driver bugs on the way, none in the app: strict text match, Quasar's upper-cased button text (twice), and markdown-rendered backticks.
  - **Cleaned up:** the side container, 7 job dirs and 22 upload dirs (`orchestrator_output/` back to 192 entries, `uploads/` to 19).
- **Live `mcp-ui` and `mcp-ui-nice` restarted** (core modules changed): both healthy, NiceGUI's `/` 200, and a live `/files` traversal → 404.
- **Docs:**
  - `docs/GUI_GUIDE.md`: the intro, "The NiceGUI Results tab", Code Structure;
  - `docs/DOCKER_DEPLOYMENT.md`: the harness;
  - `README.md`: the tree;
  - `CHANGELOG.md`: 16.6.

### Stage 16.7 — Sessions tab & settings — DONE (2026-10-13)
- Sessions tab: history (Load, Rename, Delete with confirm, Compare selection), failed sessions, the revisions/undo panel.
- Settings dialog: LLM provider and Ollama models (via `run.io_bound`).

**Exit:** every parity-table row is either ported and green or N/A with a reason.

**Planning pass (2026-10-13, plan `C:\Users\radek\.claude\plans\serialized-jumping-dijkstra.md`):**
- **Deferral taken in:** R2 #3 (Load, Delete and revision restore respect `PageController.busy`).
- **Owner decisions:**
  - Load switches to the **Results** tab;
  - the Sessions tab lists **every** session, not Streamlit's 10 newest (beyond parity, on purpose: 16.0 couldn't load the 295-ligand session because of the limit);
  - the revision panel goes on the **Sessions** tab, not in the form.

**What was built (2026-10-13):**
- **`ui/core`** (hermetic tests):
  - new `llm_settings.py`: `PROVIDER_LABELS`, `settings_from_form()` (strips; keeps Base URL only for `openai_compatible`), and `apply_settings()` = `persist_settings()` (build the client, then save; no state) + `use_settings()`. Streamlit's `session_state.apply_settings` delegates to it.
  - `sessions.py`: `list_sessions()`, `session_row_label()` / `completed_session_detail()` / `failed_session_detail()` (moved out of `ui/app.py`), `revision_panel_data()`, and rename/delete split into a file half (`rename_session_file`, `remove_session_dir`) and a state half (`apply_session_rename`, `forget_session`). `rename_session` / `delete_session` run both halves, so Streamlit's behaviour is unchanged.
- **`ui_nice/`:**
  - `sessions_tab.py`: `SessionsView`.
    - **Active session:** the revision table, "Parameters are currently at revision N.", a Revision select (restorable revisions, newest first) and **Restore revision**.
    - **Session History** (with Compare checkboxes) and **Failed Sessions:** Load, Rename (inline field, Save / Cancel), Delete (a confirm dialog). **Compare selected sessions** appears once two are ticked and opens Results › Compare Sessions.
    - **Reads:** `sync()` does no I/O. The lists and the revisions are read in one `run.io_bound` trip when the tab is opened, after its own actions, on **Refresh**, and, while it is open, when its change key (job, state manager, `job_done`, the messages) moves. A later read wins. Delete's `rmtree` and the comparison run in `run.io_bound` too.
    - **Enable rules:** Load off while this client runs or while `busy`; Delete off for the running job, and for all rows while `busy`; Restore off while running or `busy` (R2 #3).
  - `settings_dialog.py`: `SettingsView`. It is filled from the session's settings on every open. Ollama's models are listed in `run.io_bound` on open, on picking Ollama and on an endpoint commit (a list for an older endpoint is dropped), with free text and a caption when none are listed. Apply runs `persist_settings` in `run.io_bound`.
  - `controller.py`: `DELETING`, and `blocked_reason()`, shared by Setup and Sessions (it replaces `SetupView`'s own copy). The R2 #3 trigger comment now says where it is enforced.
  - `results_tab.py`: `inner_tabs`, `show_compare()`, `show_viewer()`. `layout.py`: `PageParts.settings` / `.sessions`; the tab switch tells the Sessions tab when it is opened.
- **Streamlit:** `ui/app.py` uses the moved labels, `settings_from_form` and providers. No widget or key changed, and it keeps its 10-row lists until 16.8.
- **Tests:**
  - New `tests/test_nicegui_sessions.py` (26): the 11 pending parity rows, ported under their AppTest names. Also: all 12 of 12 sessions listed, empty lists, Load → Results, Load off while running, Rename save/cancel, Delete confirm/cancel off the loop, deleting the active session, Delete off for the running row only, **Load/Delete/Restore off during a save** (R2 #3), Compare and its failure, the change-key re-read, a stale read dropped, and a Load after a run showing the loaded session (see the Changelog).
  - New `tests/test_nicegui_settings.py` (7): the Ollama list (off the loop), the free-text fallback, an endpoint commit, the fields per provider, Apply (saved without the key, client rebuilt, off the loop), rejected settings, reopening.
  - Hermetic: new `tests/test_ui_core_llm_settings.py` (5), +5 in `test_ui_core_sessions.py`, +1 in `test_job_comparator.py`.
  - Harness: `Page.sessions`, `open_sessions()`, `sessions_listed()`, and fixed `LLM_*` env vars (see Findings).
  - **Parity:** all 11 rows are `ported:`. `PENDING_STAGES` is empty, so `test_row_target_is_valid` now enforces the exit criterion.
- **Results:**
  - Hermetic suite: 1430 passed, 27 skipped (16.6: 1420 / 25; the two new skips are the new NiceGUI files). Run before the Load fix below; that fix added one hermetic test, which passes in the `ui` tier.
  - `ui-nice` tier: 290 passed (16.6: 257).
  - `ui` tier (Streamlit; `tests/test_ui_*.py` plus the comparator and settings tests): 447 passed.
  - The first hermetic run died when Docker Desktop's engine stopped responding (08:43 UTC; its log shows no cause). The owner restarted Docker, and the run above is from after that.
- **Real-data check (2026-10-13), headless:**
  - **Setup:** a side container `ui-nice-check-167` on the live network. It ran this tree with the Windows repo path mounted (not `--volumes-from`; see below), the live stack's Ollama (`mcp-llm`, `gemma3:4b`) and a throwaway settings path, with no API key. It was driven by Playwright 1.55 with `check167_*` copies of the receptor and the crystal ligand (box on the ligand's centre, 20 Å).
  - **Settings:** the dialog listed `gemma3:4b` from Ollama, and Apply showed "Settings applied.".
  - **Runs:** two Moldina runs, both named `check167` (about 8 s each). Both appeared in Session History.
  - **Compare:** the two same-named sessions showed as `check167 (job_…)` columns.
  - **Rename:** the second became `check167_b`.
  - **Save:** `save results as check167_bundle` from the chat. **Load, Delete and Restore were all seen disabled during the copy** (R2 #3), and enabled again after it.
  - **Load:** Load of the first session opened Results with its label in the chat.
  - **Save Session / Load:** Save Session with Center X 16.5, then Load, brought 16.5 back.
  - **Restore:** revision 1 put Center X back to the crystal centre, and the chat said "Restored revision 1.".
  - **Delete:** both sessions deleted through the dialog.
  - **Page errors:** five, all Plotly's "Resize must be passed a displayed plot div element", one each time the page left the Results tab while the chart was shown (see Findings).
  - Driver fixes on the way, none in the app: strict-mode selectors (twice), an empty box size (the app rightly answered "required parameters missing: box_size"), and a needle with backticks.
  - **Cleaned up:** the side container, the 10 job dirs and 21 upload dirs that the aborted driver passes left (`orchestrator_output/` back to 194 entries, `uploads/` as before).
- **Live `mcp-ui` and `mcp-ui-nice` not restarted: they are in a restart loop since the Docker restart.** They mount the tree through `/mnt/wsl/docker-desktop-bind-mounts/Ubuntu/…` (they were created from the WSL side), and that mount came back empty ("can't open file '/workspace/ui_nice/app.py'"). The MCP services mount the Windows path and are healthy. Recreating the two UI containers from the WSL side is the owner's call.
- **Findings during the stage:**
  - **The test containers got the real `LLM_API_KEY`.** `docker compose run` passes `.env`, and the harness set only the provider and endpoint, so the paid key reached each test's settings. It was seen in a failing settings test's element dump, in the local terminal only. The harness now fixes `LLM_MODEL` and empties `LLM_API_KEY` / `LLM_BASE_URL`. R3 should check the AppTest tier's `app` fixture the same way.
  - Comparing two sessions with the same name failed, Apply saved settings the client then rejected, and a Load after a run showed that run's result: see the Changelog.
  - **Dropping the same ligand file again lists it twice, and the run then fails** (real-data check). New Session keeps the inputs, and NiceGUI appends each drop (R2's owner choice), so a second drop of `check167_crystal_ligand.mol2` listed two files with one name. The run failed at the orchestrator's "Local ligand filename collision" check. NiceGUI-only (Streamlit's widget replaces its list). Not fixed here; the owner decides between skipping or replacing a same-named drop (see Future Work).
  - **Plotly page errors on leaving Results** (real-data check). NiceGUI 3.17.1's Plotly element runs `Plotly.Plots.resize` from a `ResizeObserver`, which fires as the tab panel hides the chart, and Plotly throws on a hidden div. It is console noise only: the observer fires again when the tab is shown. 16.6's check never left the Results tab, so it didn't see this. Left for R3 (see Future Work).
- **Docs:** `docs/GUI_GUIDE.md` (intro, NiceGUI settings, the revision panel, "The NiceGUI Sessions tab", comparison, Code Structure), `docs/DOCKER_DEPLOYMENT.md` (harness), `README.md` (tree), `CHANGELOG.md` (16.7).

### Review Stage R3 — covers 16.6–16.7 + Cross-Service Compatibility Review — DONE (2026-10-13)
Report: `docs/reviews/stage_16_r3.md`. Planning pass: `C:\Users\radek\.claude\plans\joyful-nibbling-quasar.md`.

**Scope:** `b221ca9..0fd1d9f` (16.6, 16.7), plus rules §5 in full.

**Method:** `/code-review` (high), `/simplify` report-only with four angle agents, R2's invariants re-checked on the new code (event loop, per-user state, the `/files` boundary, write paths on a Linux named volume, busy rules), the exception pass, then §5 with a fresh stack.

**Owner decisions:** a full rebuild and `down`/`up`; a same-named ligand drop replaces the listed one; Plotly: first "draw only while shown", then, when the review found the browser hides the chart before the server hears of a tab click, a resize guard in the browser.

**Correctness (13, all fixed):**
1. A same-named ligand drop was listed twice and the run failed (16.7's open finding).
2. The Sessions tab re-read every session (4.3–5.7 s for 174 sessions on the bind mount) on every chat reply. A reply now re-reads only the revisions, and one scan serves both lists.
3. A Load right after a rename resumed the old name (found in the real-data check): the rename now updates the row's listing entry at once.
4. Rename ran during a delete's `rmtree`: it is now off while `busy`.
5. A name being typed was lost on a re-list.
6. A failed sessions read spun forever.
7. A failed results read stuck the viewer.
8. A failed save check left Save off with no reason.
9. An unreadable `job.log` during a run stopped every redraw (exception pass).
10. Plotly's resize error on leaving Results: `results_tab.PLOTLY_RESIZE_GUARD`.
11. The Results status kept a renamed session's old name.
12. Reopening Settings kept an unapplied model.
13. The AppTest `app` fixture could pass the real `LLM_API_KEY`.

Each has a test that fails on `0fd1d9f`, except #10 (browser-only) and #13 (a fixture).

**Quality:** 4 fixed: `form.detach_run()` shared by New Session and Load (altitude: the drift behind 16.7's Load bug); `JOB_NAME_MAX_CHARS`; the Sessions tab idle while hidden; `_JOB_ID` `fullmatch`. 2 deferred with triggers (see Future Work). The rest declined with reasons.

**§5:** clean. No MCP signature changed, and `compare_jobs` keeps its shape for all three callers. `ui-nice` matches `ui`'s env and mounts. Every port is on `127.0.0.1`.
- **Fresh stack:** all images rebuilt, `down` (no `-v`) / `up -d` under `af6ad48c…`. This ended the UI containers' restart loop: they now mount the Windows path.
- `--check-health` and the stop integration test passed, and a CLI 6LU7/ATP workflow completed.
- A headless NiceGUI run (side container on the live network, local Ollama) passed end to end with no page or console errors.
- Test data was cleaned up (`orchestrator_output/` back to 194 entries).

**Also found:** the rebuild pulled Starlette 1.8.0, which broke `test_download_route_streams_a_large_file`'s fake ASGI `receive()` (fixed in the test; the route was fine). The CLI leaves a job folder when its confirm prompt is declined (pre-existing, clutter only, accepted).

**Verified:** see the report's Verification section (hermetic, `ui` image and `ui-nice` tiers; fail-before runs on `0fd1d9f`). Live `mcp-ui` / `mcp-ui-nice` restarted and smoke-checked.

### Stage 16.8 — Parity sign-off & Streamlit removal — DONE (2026-10-26)
- Re-time against the 16.0 baseline and record before/after in `docs/GUI_GUIDE.md`.
- The owner's live-browser parity checklist, covering every item of the feature list, must pass before any removal.
- Then the cutover:
  - The NiceGUI service takes over `ui` on port 3000.
  - Delete `ui/app.py`, the Streamlit parts of `session_state.py`, `Dockerfile.ui`'s streamlit content and the AppTest and Streamlit helper tests.
  - Update the installer health URL, the build scripts, `README`, `QUICK_START`, `GUI_GUIDE`, `DOCKER_DEPLOYMENT` (test tier) and `workplan_creation_guide.md`'s tier note, after a repo-wide grep for streamlit, `_stcore` and AppTest.

**Exit:** the owner signs off and no Streamlit references remain outside history (CHANGELOG, reviews).

**Planning pass (2026-10-24, plan `C:\Users\radek\.claude\plans\plan-and-implement-stage-cheeky-cat.md`).** The work splits in two, with a hard stop between: Part A (re-time, checklist) leaves Streamlit untouched; Part B (cutover) starts only after the owner signs off. Owner decisions:
- NiceGUI takes over the `ui` service, the `mcp-ui` container, the image and port 3000. `ui-nice` goes, and the package keeps its name `ui_nice/`.
- `tests/test_nicegui_parity.py` is deleted. Its table moves to `docs/reviews/stage_16_8_parity.md`.
- The latency snippet gets an opt-in ripple/tooltip filter, and both medians are reported (the 16.5 open decision).
- Also in scope:
  - the core paths only Streamlit used (including `effective_cpu`'s text fallback);
  - `ui/pymol_client.py`;
  - the unused PyMOL env vars and the `pymol-interactive` dependency on `ui`.

**Part A, what was built (2026-10-25):**
- **Benchmark tooling.** The planning pass found that "reused unchanged" (16.0) didn't hold: the driver's selectors were Streamlit's only.
  - **`benchmark_gui_browser.py`:**
    - `--gui streamlit|nicegui` (default nicegui), with the default URL per GUI.
    - The `Driver` base keeps the timing. `StreamlitDriver` holds the old selectors unchanged; `NiceGuiDriver` works by role, label and text, because `.mark()` markers aren't in the DOM.
    - `timed(prepare=...)` leaves out an untimed tab click before each action (NiceGUI's Load is on the Sessions tab).
    - `format_timed` prints the filtered median when it differs.
  - **`benchmark_gui_latency.js`:**
    - `__lat.ignore`, a list of selectors. The sample still closes on full quiet, and `median_filtered_ms` ends at the last change outside them.
    - Empty by default, so hand use is unchanged.
- **Re-time,** on mains power, against the live `mcp-ui-nice`. Session `job_20261025_070358_cbca43`; data in `docs/benchmarks/2026-10-25_gui_nicegui_{browser,stats}.json`; table and reading in `docs/GUI_GUIDE.md` "Performance". Against Streamlit:
  - `show history` while running: 4.7 s → 62 ms;
  - CPU while running: 10.1% → 1.2%;
  - box step: a box-only redraw of 117 ms with the camera kept (was a 184 ms rebuild). Raw latency is 679 ms, filtered 30 ms (corrected in Review Stage R4 to 310 ms: the filter had dropped the button's own changes); the rest is Quasar's ripple and tooltip.
  - Load: 1.29 s against 1.03 s. A mutation-timeline probe showed the work done by 0.4–0.6 s, followed by Quasar's tab-panel slide transition.
  - Memory: about 50 MiB higher.
  - No 295-ligand run.
- **Parity checklist:** `docs/reviews/stage_16_8_parity.md`. It records the feature list, which existed only in the 2026-10-05 transcript, and has 36 browser rows.
  - A headless pre-run passed 34 of 34 automated rows with no page errors. Its first runs found only script bugs, and two checklist expectations that were wrong: an SDF is listed as one file, and the bad-key wording.
  - Rows 11, 35 (apply) and 36 are left to the owner.
  - Observed, the same in both GUIs, not a parity gap: a redock stopped with Stop marks the session cancelled, so Results no longer shows the earlier run.
- **Tests:** `tests/test_benchmark_gui.py`, plus 6 tests (`--gui` defaults and rejection, the filter only for NiceGUI, `format_timed`). The hermetic suite: 1441 passed, 25 skipped.
- **Cleanup:** every dry and pre-run session, prep job and upload was deleted. `orchestrator_output/` holds the same entries as before, plus the kept reference session.

**Owner's sign-off (2026-10-26):** "looks ok", after their browser check of the checklist. Their one question, raised during the check: the chat extracts the parameters but doesn't start docking. That is by design in both GUIs: docking starts from **Run Docking**. The question went to Future Work, and `docs/GUI_GUIDE.md` now says it up front.

**Part B, the cutover (2026-10-26):**
- **Compose / build / installer:**
  - The `ui` service now builds `Dockerfile.ui`, which is the former `Dockerfile.ui_nice` (`git mv`), at port 3000, with the healthcheck on `/health`.
  - The `ui-nice` service is gone, and so are the `PYMOL_INTERACTIVE_URL` / `PYMOL_NOVNC_URL` env vars and the `pymol-interactive` dependency.
  - `ui_nice/app.py` `PORT = 3000`. The installer's `HEALTH_URL` is now `/health`.
  - `docker_build.sh` / `.ps1` have a single `ui` entry, and `ui_nice/pytest.ini`'s command uses `ui`.
- **Deleted:**
  - `ui/app.py`, `ui/session_state.py`, `ui/mol_viewer.py`, `ui/components/mol_viewer/index.html` (the vendored `3Dmol-min.js` stays; NiceGUI serves it) and `ui/pymol_client.py`;
  - the four Streamlit test files, `tests/test_ui_pymol_client.py` and `tests/test_nicegui_parity.py`. Its 128-row table is now section 3 of `docs/reviews/stage_16_8_parity.md`.
- **Core paths only Streamlit used, removed:**
  - `effective_cpu`'s text fallback; it now handles an int or nothing;
  - `save_results.resolve_save_conflict`. Its tests now run the conflict through the NiceGUI path, plan → `write_bundle` → `finish_save`;
  - `uploads`' `announce=`. `apply_ligand_uploads(state, paths, *, folder_mode)` always appends, so `append=` and `names` are gone too;
  - `job_history.list_completed_jobs` / `list_failed_jobs`. Their tests use `list_completed_and_failed_jobs`.
- **The benchmark driver** keeps only `NiceGuiDriver`; `--gui` and `--url`'s per-GUI default are gone (the default is now port 3000).
- **Comments:** every Streamlit mention in code was reworded. Mentions of the former GUI stay only where they give the reason for something:
  - the shared-write permissions, which exist for sessions the old root GUI created;
  - the benchmark baseline;
  - the camera and 10-newest notes.

  The import guard in `tests/test_ui_core_state.py` still forbids `streamlit`, and now `ui_nice` too.
- **Docs:**
  - `docs/GUI_GUIDE.md` was rewritten for the NiceGUI layout; the former "NiceGUI differs" subsections are merged in. It also states that chat only fills the form.
  - `docs/DOCKER_DEPLOYMENT.md`: one "GUI Tests" section, and the chown note reworded.
  - Also: `README.md` (tiers, tree), `INSTALLATION.md`, `STATE_PERSISTENCE_STRATEGY.md`, `LLM_ORCHESTRATION.md`, `DOCKING_PARAMETERS.md`, `CHANGELOG.md` (v2.0, 16.8), `workplan_creation_guide.md`'s tier note and `development_process_rules.md` (header, §5 callers).
  - `QUICK_START.md` needed nothing.
  - The exit grep leaves only history: CHANGELOG, reviews, benchmarks, this plan, and the "until Phase 16" notes.
- **Live stack:** the stack runs under compose project `af6ad48c…` (the installer's). With the owner's go-ahead:
  - `docker compose -p af6ad48c… up -d --no-deps ui` recreated `mcp-ui` from the new image;
  - `docker rm -f mcp-ui-nice` removed the old container;
  - nothing else was touched.

**Verified (2026-10-26):**
- **Hermetic suite:** 1300 passed, 21 skipped. That is 1441 − 130 parity rows/guards − 7 pymol_client tests − 1 re-announce test − 1 CPU text case − 2 `--gui` tests.
- **GUI tier on the renamed service:** `docker compose run --rm --no-deps ui python -m pytest -c ui_nice/pytest.ini tests/test_nicegui_*.py`, 169 passed. The touched core tests also passed in the `ui` image (108).
- **§5:**
  - `docker compose config` is valid;
  - all 9 published ports are on `127.0.0.1`;
  - `mcp-ui` is healthy as uid 1000 (`appuser`), and `/health` answers inside and from the host;
  - its env is the five `MCP_*` URLs, `OUTPUT_BASE` and the settings file, with no PyMOL interactive vars;
  - `--check-health` is all green;
  - a CLI 6LU7/ATP workflow (local Ollama `gemma3:4b`) completed.
- **Real data, headless:** the checklist script against the cut-over GUI on `http://localhost:3000` passed 33 of 34 rows, with no page errors.
  - Row 34's second Delete click opened no dialog within 30 s.
  - The same row run on its own passed: the dialog opened in 0.3–0.7 s, Cancel kept the session, and Confirm deleted it through the GUI.
  - So it was most likely a click that landed while the Sessions list was being re-read and redrawn. The list re-reads after a run finishes or the session changes. Recorded as an observation, not reproduced.
- **Cleanup:** every test job, prep job and upload was deleted, and `orchestrator_output/` is as before.
- **Not done:** a full `down`/`up` of the stack. It wasn't needed (only `ui` changed), and it is the owner's call.

### Review Stage R4 — Phase 16 Tier-3 final review — DONE (2026-10-26)
Re-verify that R1–R3's fixes still hold against the finished, Streamlit-free GUI. Then a full end-to-end run: new session → redock → algorithm switch → save-as → resume → delete.

Report: `docs/reviews/stage_16_r4.md`. Planning pass: `C:\Users\radek\.claude\plans\plan-and-implement-stage-cheeky-cat.md`.

**Scope:**
- `7c4f5f6..a273ad8`: all of Stage 16.8, never reviewed before, so R4 closes that gap first (rules §4).
- A phase-wide, fresh-eyes pass over `ui/core`, `ui_nice` and the shared-write paths.
- §5.

**Method:**
- `/code-review` (high);
- `/simplify`, report-only, with four angle agents;
- the R1–R3 regression table and the trigger comments;
- the exception pass and the R2/R3 invariants;
- §5 on a fresh stack;
- a headless end-to-end run.

**Owner decisions:**
- a full rebuild and a fresh `down`/`up`;
- the chat hint stays in Future Work;
- remove the dead sync glue;
- add `--remove-orphans` to the installer;
- cache the Sessions listing.

**Correctness (7, all fixed, each with a test; the new code's tests fail on `a273ad8`):**
1. **A chat cpu of `4.0` or `"all"` raised on every redraw** (introduced by 16.8's fallback removal). Fixed where the value enters:
   - a shared `common.utils.whole_number()`;
   - `WorkflowParser` normalizes `cpu`, which also guards the CLI → `run_docking` path;
   - the form holds an int.
2. **The latency filter dropped the clicked button's own changes** (16.8 Part A), so the filtered medians were too low. The fixed re-measurement gives box ± 310 ms filtered (16.8 said 30). `GUI_GUIDE` is corrected.
3. **Two same-named files in one drop were both kept** (since R3). They are now deduplicated in one O(n) pass. The first version of this fix was quadratic, and the efficiency review caught it.
4. **Existing installs kept `mcp-ui-nice` running as an orphan** (16.8). The installer and its launchers now use `--remove-orphans`, and the docs and CHANGELOG give the manual step.
5. **`docker_build.sh` stopped after `base`** (since the first commit). See the Changelog.
6. **A settings file holding a JSON list raised** (since Phase 3). See the Changelog.
7. **A Delete clicked right after a rename was lost** (since R3). See the Changelog. This reproduced 16.8's row-34 dead click.

**Quality:**
- **Removed, as dead sync glue with only test callers** (owner's choice):
  - `Outcome.refresh`;
  - two dead `GuiSession` fields;
  - `chat.submit`'s inline save (`run_save` is now required) and `answer_with_llm`;
  - `save_results()` / `save_chat_reply()`;
  - the `results_view` `read_bytes` hook and `read_job_log`;
  - `rename_session` / `delete_session`;
  - `apply_settings`.

  The tests now drive the halves the GUI calls (`tests/ui_fakes.finish_inline` / `inline_run_save`).
- **The Sessions listing** caches parsed entries by `(mtime_ns, size)`, so opening the tab parses only changed sessions (it took 4–6 s before). `_scan_jobs` is folded away, and it uses `load_json_dict`.
- **Also:** one Ollama endpoint constant, and the remaining two-GUI wording.
- **2 deferrals with triggers:** full Sessions-row rebuilds on a changed listing, and the summary listing every ligand.
- **Closed:** R1 #5 (`GuiDeps`), not triggered, comment removed; R1 #6 (Streamlit-shaped comments), done.

**Exception pass:** clean.

**Invariants:**
- no I/O in `sync()`;
- per-client state; the listing cache returns copies and is locked;
- the `/files` probes on live port 3000 all gave 404, and the real file 200;
- shared writes on a named volume: root first, then uid 1000, both succeeded.

**§5:**
- all 8 images rebuilt; `down` / `up -d --remove-orphans` with the Ollama volume kept; all containers healthy;
- `ui` runs as `appuser`, without the `pymol-interactive` dependency;
- all ports on `127.0.0.1`;
- `--check-health` green;
- the stop integration test passed;
- a CLI 6LU7/ATP run with "4.0 cpus" printed `CPUs: 4` and completed.

**End-to-end, on port 3000:**
- new session → redock (plan: dock + visualize) → `use vina` + redock ("Docked with Vina") → save-as with Overwrite → Load resume (name, Vina, Box 22, picker box) → Restore revision 1 → rename + Delete ×3 (the dialog opened in 0.33–0.55 s each time) → Delete.
- No page errors. All test data deleted.

**Verified:**
- hermetic suite 1330 passed, 21 skipped;
- GUI tier 170 passed;
- fail-before on `a273ad8` in a worktree.

### Changelog (Phase 16 — unplanned fixes found during development)

*(Empty at plan approval; appended to per `development_process_rules.md` §2.)*

- **2026-10-07, found while running Stage 16.0's `ui` tier: an AppTest drove a disabled widget.** `test_chat_algorithm_command_moves_the_selector_and_resets_workers` (added in Stage 15.3) set the workers field while Parallel was unticked, so the field was disabled.
  - **Symptom:** the `ui` image's Streamlit 1.65.0 raises `AppTestError: Cannot update a disabled number_input widget`.
  - **Scope:** it fails at both `480c9a1` and `7751701`, run alone and in the full suite. Phase 15 R1 had reported the tier green, most likely on an image built before `Dockerfile.ui`'s unpinned `streamlit>=1.35` pulled 1.65.
  - **Fix:** the test ticks Parallel first, as a user must.
  - **Files:** `tests/test_ui_apptest.py`.
  - **Verified:** `ui` tier 193 passed.
  - **Not done:** pinning Streamlit. It is removed in Stage 16.8.

- **2026-10-08 — a geometry chat command during a running receptor prep started a second prep (found in Review Stage R1; pre-existing since Phase 12's geometry command).**
  - **Trigger:** `/code-review` of the range.
  - **Cause:** `start_box_picker_prep` clears the loaded receptor before it starts, so a "set box center as protein center" typed while "Load receptor for box picking" was still running found no receptor and started another prep. That replaced `box_picker_bridge`, and the first job's result was never processed.
  - **Fix:** while the prep bridge is running, the command records its pending target and replies "I'm still preparing the protein — I'll set this once it's ready."
  - **Files:** `ui/core/chat.py`, `tests/test_ui_core_chat.py`.
  - **Verified:** the test fails on `2df69ec`; the real-data run hit the new path.

- **2026-10-11 — a geometry command during a running receptor prep could use another protein (found in Review Stage R1; pre-existing since the 2026-09-30 geometry auto-fetch).**
  - **Trigger:** the owner asked what was left; found while fixing the double prep.
  - **Cause:** starting the prep clears the picker's receptor, so `find_receptor_pdb()` fell back to the active session's last prepared protein, which may not be the one being prepared. The geometry was applied at once, without a warning.
  - **Fix:** `protein_geometry_command` checks for a running prep first and queues the command.
  - **Files:** `ui/core/chat.py`, `tests/test_ui_core_chat.py`.
  - **Verified:** the test fails on `2df69ec`.

- **2026-10-11 — a run's last log lines never reached the chat (found in Stage 16.1's real-data check; pre-existing).**
  - **Cause:** `process_docking_bridge` drained the bridge's queue only while it was running.
  - **Fix:** read `is_running()` first, then always drain; the finish handling follows.
  - **Files:** `ui/core/run_control.py`, `tests/test_ui_core_run_control.py`.
  - **Verified:** the test fails on `2df69ec`. In the fresh-stack GUI run, "WORKFLOW COMPLETED SUCCESSFULLY" shows once in the run's message.

- **2026-10-10 — the CLI's `show history` named a different revision than the GUI's (found in Review Stage R1; pre-existing since the CLI history table).**
  - **Trigger:** sharing the two tables' per-revision code (Quality #8).
  - **Cause:** the CLI printed "Current revision: N" from `get_current_revision()`, which also counts `state_update` events. The GUI printed the parameters' revision. After a run, the CLI said 2 while the parameters, which is what `undo` restores, were at 1.
  - **Fix (owner's decision):** the CLI prints "Parameters are currently at revision N.", from `get_parameters_revision()`. Both tables build each row's details with the shared `describe_revision()`.
  - **Files:** `nlp_orchestrator.py`, `services/llm_orchestrator/workflow_state_manager.py`, `ui/core/sessions.py`, `docs/LLM_ORCHESTRATION.md`, `tests/test_nlp_orchestrator.py`, `tests/test_workflow_state_manager.py`.
  - **Verified:** the CLI test fails on `2df69ec` ("Current revision: 2").

- **2026-10-12 — Run Docking while a run was going could orphan it (found while planning Stage 16.4; pre-existing in Streamlit).**
  - **Cause:** Streamlit never disables **Run Docking**. With a session active, a click mid-run stages a redock, and **Confirm redock** starts a second bridge over `state.bridge`. The first job keeps running with nothing left able to show or stop it.
  - **Fix (NiceGUI only):** Run Docking is disabled while this client's run is going, with the tooltip "A session is running — Stop it before docking again." `_on_run` checks it too. Streamlit is left as it is; it goes in 16.8.
  - **Files:** `ui_nice/setup_tab.py`, `tests/test_nicegui_setup.py` (`test_run_docking_starts_a_job_and_shows_its_progress`).
  - **Verified:** in the real-data check, Run Docking was disabled while the job ran.

- **2026-10-12 — a receptor prep that had finished before the first timer tick was never drawn (found in Stage 16.5; in 16.4's new code).**
  - **Cause:** `PageController.tick()` redrew only when a bridge had been *running* at the last tick. A prep job that was already finished at its first tick was processed (the receptor recorded, a pending geometry command applied), but the page stayed as it was until the next action. It only happens with a job that ends within a second.
  - **Fix:** a prep bridge still present at the tick also triggers a redraw. It is dropped once processed, so this redraws once.
  - **Files:** `ui_nice/controller.py`; test `test_load_prepares_the_receptor_and_shows_the_viewer` (fails without the fix).

- **2026-10-12 — uploading a file under a name the root Streamlit GUI had used failed in NiceGUI (found by the owner after Stage 16.5; pre-existing since 16.3).**
  - **Symptom:** "Could not save the ligand files: [Errno 13] Permission denied: '/workspace/orchestrator_output/uploads/crystal_ligand.mol2'". The file was root-owned with mode 0644, from a Streamlit upload on 2026-10-02.
  - **Cause:** `save_upload` wrote over the existing file in place. That needs write permission on the file, which uid 1000 lacks. 16.3 had left this case to the manual `chown`.
  - **Fix:** write a temp file in the upload dir, `chmod 0o666`, then `os.replace` it over the target. Replacing needs only the directory, which is 0o777. A failed write leaves no temp file. **Superseded by Review Stage R2 (2026-10-12):** each upload now gets a directory of its own, so no file is ever replaced (see the R2 entry below).
  - **Also:** `docs/DOCKER_DEPLOYMENT.md` said Docker Desktop doesn't enforce the bits on bind mounts. Files that already carry root ownership *are* enforced; corrected.
  - **Files:** `ui/core/uploads.py`, `tests/test_ui_core_uploads.py` (3 new tests, all failing on the old code), `docs/DOCKER_DEPLOYMENT.md`.
  - **Verified:** in `mcp-ui-nice` as uid 1000, opening the owner's root-owned file for writing raised `Errno 13`, while `save_upload` with the same bytes replaced it (same SHA-1, now appuser 0o777). Hermetic upload tests 14 passed; `ui` tier helpers and uploads 44 passed; `ui-nice` setup and parity 166 passed.

- **2026-10-12 — a same-named upload replaced the file an earlier session docks (found in Review Stage R2; pre-existing since the Streamlit upload widgets).**
  - **Trigger:** `/code-review` of 16.3–16.5. NiceGUI serves every tab from one process, which makes this easier to hit.
  - **Cause:** every upload, from every tab and both GUIs, went to one flat `uploads/<basename>`. A second `ligand.sdf` from another tab replaced the first, so the first session's next run, or a much later redock, docked the other molecule without warning.
  - **Fix (owner's choice):** `save_upload` writes each upload into a new directory of its own, `uploads/upload_<random>/<name>`, so no upload is written over. Streamlit's re-fired callbacks keep the copies already saved.
  - **Files:** `ui/core/uploads.py`, `ui/app.py`, `tests/test_ui_core_uploads.py`, `tests/test_ui_app_helpers.py`, `tests/test_nicegui_setup.py`, `docs/GUI_GUIDE.md`, `docs/DOCKER_DEPLOYMENT.md`.
  - **Verified:** `test_a_same_named_upload_leaves_the_earlier_file_alone` fails on `3bb9cdb`. In the Linux volume check, uid 1000's `ligand.sdf` landed beside root's, and root's stayed untouched.

- **2026-10-13 — comparing two sessions with the same name failed (found in Stage 16.7; pre-existing since session names in comparisons).**
  - **Cause:** `compare_jobs` labels each column with the session's name, so two sessions both named e.g. `trial_a` gave the table two columns with one label. `build_comparison_html` then read a pair of values as one cell and raised "The truth value of a Series is ambiguous" (in Streamlit a page exception; in NiceGUI the table never drew). `best_per_ligand` couldn't tell the two apart either.
  - **Fix:** a name shared by several of the compared sessions gets each one's job ID appended: `trial_a (job_…)`.
  - **Files:** `services/llm_orchestrator/job_comparator.py`, `tests/test_job_comparator.py`.
  - **Verified:** `test_compare_jobs_tells_apart_jobs_with_the_same_name`; the NiceGUI compare test failed on it before the fix.

- **2026-10-13 — Apply saved LLM settings the client then rejected (found in Stage 16.7; pre-existing in Streamlit).**
  - **Cause:** `session_state.apply_settings` stored and saved the settings first, then built the client. A provider the factory rejects was left on disk and in the session, with the old client still in use.
  - **Fix:** `ui.core.llm_settings.persist_settings` builds the client first, so a rejection changes nothing; the error is shown.
  - **Files:** `ui/core/llm_settings.py`, `ui/session_state.py`, `tests/test_ui_core_llm_settings.py`.

- **2026-10-13 — after a run, a Load drew the run's result as the loaded session's (found in Stage 16.7's real-data check; pre-existing in both GUIs).**
  - **Cause:** `resume_session` left the previous run's finished bridge in `state.bridge`. Both GUIs pair that bridge with the active `job_id`, which Load had just changed, so the Results panel drew the old run's result as the loaded session's ("Session … completed" rather than "Viewing session …"). New Session already drops the bridge.
  - **Fix:** `resume_session` sets `state.bridge = None` (its caller already guarantees nothing is running).
  - **Files:** `ui/core/sessions.py`, `tests/test_ui_core_sessions.py`, `tests/test_nicegui_sessions.py`.
  - **Verified:** `test_load_after_a_run_shows_the_loaded_session_not_the_run` failed before the fix with "Session **trial\_a** (…) completed"; `test_resume_drops_the_previous_runs_finished_bridge` too.

- **2026-10-26 — `docker_build.sh` built only the base image (found in Review Stage R4; pre-existing since the first commit).**
  - **Trigger:** R4's full rebuild printed only "Successfully built base" and no summary.
  - **Cause:** the script runs under `set -e`, and `((success_count++))` returns status 1 when the counter is 0. So it exited silently after the first image. Every rebuild through the bash script (as opposed to `docker_build.ps1` or `docker compose build`) left the service images stale.
  - **Fix:** `success_count=$((success_count + 1))`, and the same for `fail_count`.
  - **Files:** `docker_build.sh`.
  - **Verified:** the rerun built all 8 images ("Successful: 8").

- **2026-10-26 — a settings file holding a JSON list raised (found in Review Stage R4's reuse pass; pre-existing since Phase 3).**
  - **Cause:** `ui/settings.load_settings` parsed the file itself and called `.get` on the result.
  - **Fix:** use `common.file_io.load_json_dict`, which treats a non-object as nothing saved. `ui/job_history` uses it too now, so it reads UTF-8 rather than the locale's encoding.
  - **Files:** `ui/settings.py`, `ui/job_history.py`.

- **2026-10-26 — two files of one name in one ligand drop were both kept (found in Review Stage R4's `/code-review`; pre-existing since Review Stage R3).**
  - **Symptom:** the run then failed its filename-collision check.
  - **Fix:** `apply_ligand_uploads` keys the list by name, so a later file of the same name replaces the earlier one, in one pass.
  - **Files:** `ui/core/uploads.py`, `tests/test_ui_core_uploads.py`.
  - **Verified:** the test fails on `a273ad8`.

- **2026-10-26 — a Delete clicked right after a rename was lost (found in Review Stage R4's end-to-end run; pre-existing since Review Stage R3; seen once in 16.8 as row 34).**
  - **Cause:** a rename forced the next re-list to rebuild every row, and the click landed on a button that was being deleted.
  - **Fix:** the renamed row's label is updated in place, and the rows are kept.
  - **Files:** `ui_nice/sessions_tab.py`, `tests/test_nicegui_sessions.py`.
  - **Verified:** the test fails on `a273ad8`. In the live rerun, the dialog opened 3 of 3 times.

### Future Work (Phase 16)

- ~~**A same-named ligand drop is listed twice → owner's decision, before 16.8**~~ **Done in Review Stage R3 (2026-10-13):** the newest drop replaces the listed file, with a chat note (owner's choice; R3 Correctness #1).
- ~~**Plotly throws when the Results tab is hidden → Review Stage R3**~~ **Done in Review Stage R3 (2026-10-13):** a resize guard in the browser, `ui_nice/results_tab.py::PLOTLY_RESIZE_GUARD` (owner's choice; R3 Correctness #10). Re-check it on a NiceGUI upgrade.
- **A pose click re-sends every ligand's pose to the viewer → when a click on a large batch is noticeably slow** (Review Stage R3, Deferred #2, `docs/reviews/stage_16_r3.md`; trigger comment on `ui_nice/results_tab.py::ResultsView._redraw_poses`).
  - **Symptom:** `MolViewer.set_ligands` sends every ligand's shown pose, a few KB each, so about 1 MB per click on a 300-ligand batch.
  - **Fix:** a `MolViewer.set_ligand(ligand, entry)` (and JS method) that sends only the ligand whose pose changed.
  - **Recommendation:** leave it until then.

- **Auto-resume after a browser refresh** via `app.storage.tab` — a new feature, deliberately out of the parity-first scope (finding 8).
- ~~**The run's log needs its own home: wrong message, quadratic append → Stage 16.4.**~~ **Done in Stage 16.4 (2026-10-12):** `GuiSession.run_log`, a fresh list per run, shown in a **Run log** expander under the chat in both GUIs; NiceGUI's `ui.log` pushes only the new lines.
  - **History:** found in Stage 16.1's real-data check (pre-existing) and widened by Review Stage R1 (`docs/reviews/stage_16_r1.md`, Deferred #1). The trigger comment is in `ui/core/run_control.py::process_docking_bridge`.
  - **Symptoms:**
    - (a) ~~`get_log_lines()` is drained only while the bridge runs~~. **Fixed 2026-10-11** in Review Stage R1 (Correctness #6).
    - (b) Lines go to `messages[-1]`, so a chat message sent mid-run gets the log appended to it.
    - (c) `+=` rebuilds a growing string every tick.
  - **Fix:** a run-owned log, set by `run_docking`/`confirm_redock` and rendered next to the chat, with core tests.
- ~~**A chat parse in flight can apply to a session that has since changed → Stage 16.4**~~ **Done in Stage 16.4 (2026-10-12):** `chat.parse_context()` is taken before the `run.io_bound` call, and `apply_parsed_message(..., context=)` drops a result whose parser workflow *or* interactive session has changed (the session identity also catches New Session, which leaves the parser alone). The reply says so. (Review Stage R1, Deferred #2.)
  - **Symptom:** once `parse_message` runs in `run.io_bound`, a Load, New Session or `undo` during the LLM call lets `apply_parsed_message` overwrite the new session's parser state.
  - **Fix:** drop the reply if `state.parser.parsed_workflow is not prior_workflow`. Test it with a NiceGUI User-fixture case.
- ~~**Uncached result reads on the timer path → Stage 16.6**~~ **Done in Stage 16.6 (2026-10-12):** the Results tab reads a result once, off the event loop, when what it shows changes (`results_view.read_results_data`), and re-reads `job.log` on a timer tick only if its size or mtime changed (`job_log_if_changed`). `_read_path` stays uncached, and its trigger comment was removed. (Review Stage R1, Deferred #3.) Not triggered in 16.4: its timer reads only the bridge queue and `docking_progress.json`.
  - **Symptom:** the core's default `read_bytes` is uncached, so a `ui.timer` calling `pose_records()` / `read_job_log()` would re-read every SDF file and the whole `job.log` per client per tick.
  - **Fix:** pass a reader cached on (path, mtime), and redo these reads only when the result or the file's size changes.
- **A prep job ending any other way drops a pending geometry command silently → whichever stage adds a Stop for the prep job** (Review Stage R1, Deferred #4; trigger in `ui/core/box_picker.py::process_box_picker_bridge`). **Not triggered in 16.5:** parity first, so no Stop was added (Streamlit has none).
  - **Symptom:** only completed and failed get a chat reply. Unreachable today, because nothing stops the prep job.
  - **Fix:** an `else` branch with a failure reply, plus a test, in the same change that adds the Stop.
- ~~**Bundle `output_base`/`bridge_factory` into one `GuiDeps`**~~ **Closed in Review Stage R4 (2026-10-26): not triggered** (the 16.3–16.7 window passed with both on one `PageController`); comment removed. Original: **→ Stages 16.3–16.7, only if the NiceGUI wiring repeats them at many call sites** (Review Stage R1, Deferred #5; trigger under `BridgeFactory` in `ui/core/run_control.py`). Recommendation: leave it unless that happens. **Not triggered in 16.4:** NiceGUI keeps both on one `PageController` per client, so each call site reads them from there.
- ~~**Move Streamlit-shaped comments out of `ui/core`**~~ **Done in Stages 16.8 / R4 (2026-10-26).** Original: **→ Stages 16.3–16.7, as each function gets a NiceGUI caller** (Review Stage R1, Deferred #6; trigger in the `ui/core/__init__.py` docstring). **16.4 did its share:** the `form.py`, `run_control.py` and `chat.py` docstrings, `box_picker.process_box_picker_bridge`, and `sessions.load_params_into_form` / `undo_to_revision`. **16.5 did the box-picker share:** the click/step remarks moved to their `ui/app.py` wrappers.
  - **Symptom:** remarks such as "runs before the layout" describe the Streamlit caller, not the core.
  - **Fix:** move each one to its `ui/app.py` call site or reword it. 16.8's grep for "streamlit" catches the rest.
- ~~**Remove `ui/pymol_client.py`**~~ **Done in Stage 16.8 (2026-10-26),** with its test (finding 11).
- ~~**GUI chat could start docking → owner's decision, as its own stage**~~ **Done in Stage 17.1 (2026-10-26):** both options, run commands only (owner's choice). (Owner's question, 2026-10-26, during the 16.8 parity check.)
  - *Now:* a chat message only fills the form; docking starts from **Run Docking**. That is by design since the Streamlit GUI. The CLI instead runs a "dock …" request after a `[Y/n]`.
  - *Options:* (1) end the "Got it!" reply with "Click **Run Docking** to start" when nothing is missing, which is wording only; (2) a "dock / run" chat intent that starts the run, or opens the Confirm redock dialog in an active session. That is a new feature.
  - *Recommendation:* (1) soon; (2) only if the owner wants chat-driven runs.
- **A Load reads 1.29 s against Streamlit's 1.03 s, mostly Quasar's tab-panel slide → only if it feels slow** (Stage 16.8 re-time, `docs/GUI_GUIDE.md` "Performance"). The work is done by 0.4–0.6 s. *Fix:* turn the Results tab panels' `animated` prop off. *Recommendation:* leave it.
- **Every Sessions row is rebuilt on any listing change → if a click is lost during a redraw, or a stall is noticed** (Review Stage R4, Deferred #1, `docs/reviews/stage_16_r4.md`; trigger comment on `ui_nice/sessions_tab.py::SessionsView._draw_rows`; absorbs 16.8's "a click during a redraw may be lost" note).
  - *Cost:* ~13 elements per row, ~2,500 for 190 sessions, an estimated 0.1–0.3 s on the event loop per rename, delete or finished run while the tab is shown.
  - *Fix:* keep rows by `job_id`; update a renamed row's label in place; add or remove only changed rows; build the rename editor on demand.
  - *Recommendation:* leave it until seen by hand (R4's end-to-end run repeated the 16.8 sequence; see the report).
- **The parameters summary lists every ligand file and redraws per Docking Box keystroke → when a large Batch Processing drop makes typing lag** (Review Stage R4, Deferred #2; trigger comment in `ui/core/form.py::params_summary`). *Fix:* the first few names and "(+N more)". *Recommendation:* leave it until then.
- **A redock stopped with Stop hides the earlier run's results** (Stage 16.8 pre-run; the same in the Streamlit GUI, so not a parity gap). The session is marked cancelled, and `workflow_results.json` is rewritten. *Recommendation:* the owner decides whether a stopped redock should keep the previous completed results in view.
- **Run Docking / Confirm redock / Save Session do their file work on the shared event loop → when the GUI serves more than one user, or a stall is noticed** (Review Stage R2, Deferred #1, `docs/reviews/stage_16_r2.md`; trigger comment in `ui/core/run_control.py::run_docking`).
  - **Symptom:** 150–600 ms per click on a Docker Desktop bind mount (validation, `WorkflowStateManager` init, checkpoint, `job.log`), during which every NiceGUI client waits. `undo` / `show history` are the same kind, smaller.
  - **Fix:** split each like `ui/core/save_results.py` (plan on the loop → file work in `run.io_bound` → apply on the loop), with `PageController.busy` holding the session.
  - **Recommendation:** leave it while the GUI is single-user on `127.0.0.1` (owner's decision, 2026-10-12).
  - **Widened by Review Stage R3** (Deferred #1): NiceGUI's Load (`sessions.resume_session`) and its Save results bundle click (`plan_save` → `save_block_reason`) do the same reads inline, about 55 ms for the largest (1.2 MB) session. Same fix, same trigger; the comment in `run_docking` names them.
- ~~**The Save-as conflict buttons must copy off the event loop → Stage 16.6**~~ **Done in Stage 16.6 (2026-10-12):** the panel and the conflict buttons go through `save_results.plan_save` / the new `plan_conflict_save`, then `PageController.start_save`, which copies in `run.io_bound` (test `test_panel_and_conflict_saves_copy_off_the_event_loop`). Streamlit's `resolve_save_conflict` stays inline, built on `plan_conflict_save`. (Review Stage R2, Deferred #2.)
  - **Symptom:** `resolve_save_conflict` → `save_results` copies inline. The chat command's copy took 34–37 s with every client frozen until R2 moved it.
  - **Fix:** wire the panel and the conflict buttons through `plan_save` / `write_bundle` (in `run.io_bound`) / `finish_save`, as `PageController.run_save` does.
- ~~**Load, Delete and revision restore must respect `PageController.busy` → Stage 16.7**~~ **Done in Stage 16.7 (2026-10-13):** `PageController.blocked_reason()` turns them off while a save or a delete runs (test `test_load_delete_and_restore_wait_for_a_save`). (Review Stage R2, Deferred #3; trigger comment on `PageController.busy`.)
  - **Symptom:** during a background save, a Delete removes the job dir under the copy, and a Load swaps the session the save reports to.
  - **Fix:** disable them while `busy`, as `SetupView._blocked()` does for Run, New Session and Reset.

---

## Part 10 — Phase 17: Chat-started docking

**Context:** the owner's question from the 16.8 parity check: the GUI chat fills in the form but never starts docking (Phase 16 Future Work, "GUI chat could start docking"). Planning pass: `C:\Users\radek\.claude\plans\plan-and-implement-that-lovely-crystal.md`.

**Owner decisions (2026-10-26):**
- **Trigger:** short run commands that make up the whole message, recognised without an LLM call. A message that describes the work still only fills the form. The two other options were declined: "… and run" tails, and any complete docking request starting the run.
- **Confirmation:** a new run starts at once, like the button. A redock goes through the existing Confirm redock dialog.

### Stage 17.1 — Start docking from the GUI chat — DONE (2026-10-26)

**Built:**
- **`workflow_llm_parser.detect_run_command()`:** a regex anchored over the whole message. The verb is `run|rerun|dock|redock|start|launch|execute|go (ahead)`; only filler words (`it|the|docking|job|workflow|session|again|now|please`) and punctuation may follow, and a leading "please"/"ok"/"now"/"so" may precede. So "dock ATP into 6lu7", "run 6lu7", "start a new session" and "how do I run docking?" don't match. The CLI's broader `rerun_steps` prefix is unchanged.
- **`ui/core/chat.submit(..., run_docking=)`:** a new required callback, like `run_save`.
  - A run command calls it.
  - "dock with vina" (`detect_docking_algorithm_command`'s `rerun`) switches and then calls it, as the CLI does. "use vina" only switches, and its hint now names the chat command too.
  - `apply_parsed_message` ends a complete parse with "Say **run** or click **Run Docking** to start." In an active session it reads "…to redock." This is option 1 of the Future Work item.
- **`PageController.run_docking()`:** what `SetupView._on_run` does, with refusals as the chat's reply rather than the label next to the buttons.
  - `blocked_reason()` gives "… before docking again.", the Run tooltip's wording.
  - `Outcome.error` goes to the chat.
  - A staged redock replies `REDOCK_STAGED` ("Redock plan ready — confirm it in the dialog."), so the chat message gets an answer. The button has the dialog alone. Found by the first NiceGUI test run.
- **Tests:**
  - `test_session_intents.py`: 15 positives and 11 negatives;
  - `test_ui_core_chat.py`: the run command, "dock with" switching then running, and the run hint, new and active;
  - `test_nicegui_chat.py`: a chat run starts a job, missing parameters, a redock opens the dialog and Confirm runs it, "dock with vina" redocks, and a run mid-run is refused without a second bridge.
  - On `647dc8a` (worktree) the new tests fail: `detect_run_command` doesn't exist.
- **Docs:** `docs/GUI_GUIDE.md` (the "Chat" section and the algorithm paragraph), `docs/LLM_ORCHESTRATION.md` (GUI run command), `CHANGELOG.md` (Unreleased, Phase 17).

**Verified (2026-10-26):**
- **Hermetic suite** (in the `ui` image, GUI files excluded): 1373 passed, 14 skipped. **GUI tier:** 175 passed, 5 of them new.
- **Real data, headless** (Playwright in Docker, sharing `mcp-ui`'s network). `mcp-ui` was restarted to load the bind-mounted code; nothing else was touched. The run used the benchmark receptor plus 1 ligand from `actives_first25.sdf`, uploaded through Local Files:
  - "run docking" → "Starting docking session `job_20261026_134639_b81abb`", and the run card showed with Run Docking off;
  - "run" mid-run → "A session is running — Stop it before docking again.";
  - the run completed;
  - "run" → "No parameter changes detected — nothing to redock.";
  - "dock with vina" → "Redock plan ready — confirm it in the dialog." with the dialog's "Rerun plan:", and Confirm redock completed with `docking_algorithm: vina` on disk;
  - no page errors.
- **Not run live:** the LLM parse's run hint. The live GUI's saved settings use a paid provider, and switching them would rewrite the owner's settings file, so the hint is covered by the core tests only.
- **Cleanup:** the test session and its two upload dirs were deleted, and `orchestrator_output/` matches its listing from before.

---

## Part 11 — Phase 18: Lean default install (no PyMOL, opt-in local LLM)

**Context:** the owner asked for a double-click installation (2026-10-26). Measured on disk (`docker system df -v`), a default install was about 16 GB:

| Part | Size | Used by |
|---|---|---|
| Shared base + 5 platform images | ~2.2 GB | everything |
| `pymol-visualizer` + `pymol-interactive` | ~4.2 GB | nothing in the GUI. The `visualize` step only calls `ligand-preparer.convert_docked_poses`, and the viewer is 3Dmol.js. Only the CLI's legacy box picker used `pymol-interactive`. |
| `ollama/ollama` image + model | ~8–9.5 GB | only users who want a local LLM |

`ui` also waited for `pymol-visualizer` and `ollama` to be healthy, so services the GUI never calls could stop it from starting. Planning pass: `C:\Users\radek\.claude\plans\ok-since-the-pymol-soft-hennessy.md`.

**Owner decisions (2026-10-26):**
- **PyMOL:** removed.
- **Default LLM provider:** none until configured. Forms work; the chat asks the user to set an LLM up.
- **Local LLM:** Ollama becomes an opt-in compose profile (`local-llm`). The GUI detects a running Ollama (the bundled container or the native app on the host) and downloads models with progress through Ollama's API. The ui container gets no Docker socket.
- **API key:** optionally remembered in the settings file, mode 0600.

**Stages** (each gets its own planning pass, per `development_process_rules.md` §1):
- **18.1 — Remove PyMOL.** Services, Dockerfiles, compose entries, ports, the CLI box-source/PyMOL intents, docs and tests. *Exit:* `grep -ri pymol` finds only history, the suite passes, and the stack starts without PyMOL.
- **18.2 — LLM optional; Ollama opt-in.** Provider `none` (factory, settings, the GUI chat hint, the CLI message, `--check-health`), the `local-llm` profile, `extra_hosts: host-gateway` for `ui`, and the build scripts and installer. *Exit:* `docker compose up -d` starts no Ollama, the forms dock with provider none, and the profile brings Ollama back.
- **18.3 — GUI local-LLM manager + remembered key.** Ollama detection, model download with progress and cancel, recommended models with sizes, and "Remember API key" (0600). *Exit:* from a stack without Ollama the GUI explains how to start it, finds it after it starts, downloads a model and chats; a remembered key survives a restart.
- **Review Stage R5 — DONE (2026-10-29)** after 18.3: §4 and a §5 Cross-Service Compatibility Review (compose profile vs build scripts and installer, GUI and CLI agreeing on `none`, settings-file permissions).
  - **Also in R5's scope: test coverage gaps** (found 2026-10-27).
    - CI (`.github/workflows/tests.yml`) installs only `requirements.txt`, which has neither NiceGUI nor pandas/plotly, so about 207 tests always skip on GitHub and a green CI says nothing about the GUI. These are the 7 `tests/test_nicegui_*.py` files (189 tests) plus `tests/test_ui_comparison.py` and `tests/test_ui_results_rendering.py` (18 tests).
    - Locally, those two files skip in the hermetic run (`script-runner` lacks pandas/plotly) and are missing from the GUI-tier command, so neither run covers them. Run in the `ui` image they pass (18, 2026-10-27).
    - Fix: add the two files to the GUI-tier command (dev_plan, docs, the R5 checklist), and add a CI job that runs the GUI tier in the built `ui` image (or installs its requirements). **Done in R5** (the owner chose the built image).

### Stage 18.1 — Remove PyMOL — DONE (2026-10-26)

**Planning-pass findings:**
- In the CLI's hybrid clarification, every path except a successful PyMOL pick already set `manual_box_mode = True`, so its "use default [10, 20, 30]?" prompts never ran. Without PyMOL the hybrid flow asks for the box through the LLM follow-up straight away, which is what every non-PyMOL answer already led to. The legacy flow keeps its default prompts, minus the "1) manual / 2) PyMOL" menu. `--clarification-mode` stays: hybrid still does the LLM parsing of free-text coordinates.
- `visualize_in_pymol` was never in `_SESSION_INTENTS`, so its dispatch branch was dead.
- `build_service_arg_parser(include_cache_dir=False)` only existed for `pymol_visualizer`; the parameter and its test are removed rather than kept unused.

**Built:**
- **Deleted:** `services/pymol_visualizer/`, `services/pymol_interactive/`, the four `docker/pymol_*` files, `docs/PYMOL_VISUALIZATION.md`, `docs/PYMOL_INTERACTIVE.md`, `tests/test_pymol_visualizer.py`, `tests/test_pymol_interactive.py`.
- **Compose:** both services, `MCP_PYMOL_*_URL`, and `pymol-visualizer` in the `ui` and `script-runner` `depends_on` lists.
- **CLI (`nlp_orchestrator.py`):** the live-PyMOL box provider, the box-source question and menu, the `use_pymol_box`/`visualize_in_pymol` branches, the auto-load after a run, `_is_running_in_container`, and the now-unused `subprocess`/`time`/`requests`/`Callable` imports.
- **Parser:** `extract_box_source_choice_with_llm` (and its export), the `use_pymol_box` intent, regex and prompt lines.
- **Config:** port 8005 in `common/config.py`, `.env.example` and the service URL maps.
- **`example_complete_workflow.py`:** step 5 calls `convert_docked_poses` on `ligand-preparer`.
- **Build scripts and installer docstring:** no PyMOL images.
- **Tests:** PyMOL-only tests deleted; the CLI clarification tests updated to the direct box question; `test_path_handling`'s `os.path.relpath` class (written for PyMOL scripts) deleted.
- **Docs:** README, QUICK_START, INSTALLATION, DOCKER_DEPLOYMENT, API, GUI_GUIDE, DOCKING_PARAMETERS, LLM_ORCHESTRATION, SERVICE_SELECTION…, VERBOSITY_LEVELS; CHANGELOG (Unreleased, Phase 18) with the manual cleanup step for existing installs.

**Exit criterion, as met:** `grep -ri pymol` outside history (`dev_plan.md`, `CHANGELOG.md`, `docs/reviews/`) finds only advice to use PyMOL as outside desktop software (e.g. "verify the output visually in PyMOL"), which stays.

**Verified (2026-10-26):**
- **Hermetic suite** (in the `ui` image, GUI files excluded): 1306 passed, 11 skipped. 1373 before; the difference is the deleted PyMOL tests. **GUI tier:** 175 passed.
- `docker compose config --quiet` passes.
- **Not run:** starting a fresh stack without PyMOL. The live stack (another compose project) holds the fixed container names, and taking it down is the owner's call. The fresh-stack check moves to Stage 18.2's verification, which needs one anyway.

### Stage 18.2 — LLM optional; Ollama opt-in — DONE (2026-10-26; owner's checks passed 2026-10-27)

**Planning-pass findings:**
- The GUI chat already answers its commands (run, algorithm, geometry, history, save) before the LLM. So "none" is one check at the end of `ui/core/chat.submit`, with no change to the drawer.
- The CLI's `compare` and `cleanup-jobs` subcommands are dispatched before the LLM client is built, so they're unaffected.
- The build scripts never pulled Ollama or waited on it; only compose, the installer's docstring and comment, and `.env.example` mention it.
- Compose rejects a `depends_on` on a service in an inactive profile, so `ollama` leaves both `ui`'s and `script-runner`'s lists.

**Built:**
- **`llm_factory`:** `NO_LLM_PROVIDER = "none"` and `is_llm_configured()`, exported from the package. `create_llm_client` is unchanged: callers skip it for `none` rather than receiving a dummy client.
- **GUI:**
  - `ui/settings.load_settings` defaults to `none` with an empty model; an empty `LLM_PROVIDER` also means `none`.
  - `build_llm_client` returns `None` for it.
  - `PROVIDER_LABELS` offers "None (forms only)" first, and the dialog shows only the provider field for it.
  - `chat.submit` answers free text with `NO_LLM_REPLY` when there's no client.
- **CLI:**
  - `--llm-provider` defaults to `LLM_PROVIDER`, else `none`; `--llm-model` defaults to `LLM_MODEL`.
  - With no LLM, a command, `--interactive` or `--list-models` prints `NO_LLM_MESSAGE` and exits 1.
  - `--check-health` moved into `_check_health()`. It reports "not configured" and doesn't fail on it, but a configured LLM that doesn't answer still fails it.
- **Compose:**
  - `ollama` gets `profiles: ["local-llm"]` and leaves both `depends_on` lists;
  - `LLM_PROVIDER` defaults to `none` and `LLM_MODEL` to empty;
  - `ui` gets `extra_hosts: host.docker.internal:host-gateway`.
- **Config and installer:** `.env.example` defaults to `none`, with the Ollama block commented and pointing to the profile. The installer docstring and comment are updated.
- **Tests:**
  - `test_settings` (default, empty env, `build_llm_client`);
  - `test_ui_core_llm_settings` (applying `none`, its place in the list);
  - `test_ui_core_chat` (the setup reply; commands still run). The fixture now carries a client, as a configured provider would.
  - `test_nlp_orchestrator`: the setup message for a command, `--interactive` and `--list-models`; health with no LLM, with a down service, and with a configured LLM that fails; `is_llm_configured`.
  - `test_nicegui_settings` (the default shows only the provider; applying `none`);
  - `test_nicegui_chat` (the setup reply, and the parse is never called).
- **Docs:**
  - README: the quick start is GUI-first, with a new "Choose an LLM (optional)" section (cloud, Ollama container, Ollama app on the host, OpenAI-compatible) that replaces the Ollama-first sections;
  - QUICK_START, INSTALLATION (requirements: about 10 GB free disk, and RAM), DOCKER_DEPLOYMENT (the profiles section, `.env` sample, `ps` output, GPU check), GUI_GUIDE (Settings), LLM_ORCHESTRATION (Quick Start, CLI options, models, troubleshooting, a "None (default)" provider section);
  - CHANGELOG.

**Verified (2026-10-26):**
- **Hermetic suite:** 1324 passed, 11 skipped (18 new). **GUI tier:** 178 passed (3 new).
- `docker compose config --services` lists the five platform services without `ollama`; `--profile local-llm` adds it. The owner's `.env` (`LLM_PROVIDER=openai`) still resolves to `openai`.
- **2026-10-27, owner's go-ahead:** the live stack (project `af6ad48c…`, kept so its `ollama-data` volume is reused) was recreated with `up -d --remove-orphans`. The PyMOL containers were removed as orphans, `mcp-ui` was recreated (new env and `extra_hosts`), and all services are healthy without PyMOL. The PyMOL images were deleted (~4.2 GB). `mcp-llm` keeps running: a profiled service isn't an orphan. This closes Stage 18.1's stack check.
- **2026-10-27, owner's checks passed:**
  - **Commit:** `40b0a55` (18.1 + 18.2) is pushed, and GitHub Actions **Tests** is green.
  - **GUI with "None (forms only)":** a form-driven docking run completed; free text got the setup hint; `run`/`history` still worked. Switching back to OpenAI restored the chat.
  - **Ollama:** stopping it via the profile took it out of the stack, and `--profile local-llm up -d ollama` brought it back. The GUI listed the existing models, so the volume was reused. `docker compose up -d` without Ollama, the GUI docking from its forms with provider `none`, the chat hint in a real browser, then `--profile local-llm` bringing Ollama back. The services have fixed `container_name`s, so this needs the live stack (another compose project) taken down. It also covers Stage 18.1's pending stack check.

### Stage 18.3 — GUI local-LLM manager + remembered API key — DONE (2026-10-27)

Planning pass: `C:\Users\radek\.claude\plans\plan-and-implement-stage-functional-wozniak.md`.

**Planning-pass findings:**
- `list_ollama_models` returned `[]` both for an unreachable Ollama and for one with no models, so the dialog couldn't tell "isn't running" from "nothing downloaded". It now returns `None` for unreachable.
- **Pre-existing bug:** `OllamaAdapter._pull_model` treated only `{"status": "error"}` lines as errors, and only logged them. Ollama reports a failed pull as an `{"error": ...}` line (confirmed live: `pull model manifest: … TLS handshake timeout`). So a CLI pull-on-first-use failure was silent, and the retried request failed with a bare 404.
- The shared pull helper has to live in `services/llm_orchestrator/`, since services may not import `ui/`.
- `SettingsView` is built before the chat drawer, so the drawer can take `settings.open`. Apply didn't call `controller.sync()`, so a view depending on the client (the new hint) wouldn't redraw.
- Only `ui` reads the settings file. The other `atomic_write_json` callers keep the default mode.

**Built:**
- **`llm_adapters.pull_ollama_model`:** streams `/api/pull` and reports `(status, completed, total)`. It checks a cancel callback per line, closes the stream, and raises on an `error` line or an HTTP error (carrying Ollama's message). `_pull_model` uses it.
- **`ui/ollama_models`:**
  - `list_ollama_models` returns `None` for unreachable.
  - `find_ollama` tries the endpoint, then (only while the endpoint is a default one) the bundled container, `host.docker.internal` and `localhost`. A typed-in server is never swapped for another.
  - `pull_model` adds a per-process lock (one download at a time).
  - `_resolves` bounds the host-name lookup by the probe timeout. Found in the real-data check: Docker's DNS took 6.7–8 s to report that `ollama` doesn't exist, which is the default stack without the profile, so every dialog open waited that long. Opening the dialog to the "isn't running" panel now takes about 3 s, clicks included.
- **`ui/core/llm_settings`:**
  - `RECOMMENDED_OLLAMA_MODELS` (`gemma3:4b` 3.3 GB, `qwen2.5-coder:7b-instruct-q4_K_M` 4.7 GB; the reasons are in a comment);
  - `download_options`;
  - `settings_from_form(..., remember_api_key)`.
- **`ui/settings`:** `remember_api_key` is loaded and saved, and the key is saved only when it is set; a saved key overrides `LLM_API_KEY`. The file is always written with mode 0600 (`SETTINGS_FILE_MODE`). `common/file_io.atomic_write_json` gains `mode=` (it creates and chmods the temp file before `os.replace`).
- **Settings dialog:**
  - the status line "Ollama found at X" (the field takes X if it was found elsewhere);
  - the "isn't running" panel: the profile command with a copy button, the Ollama app link, **Re-check**;
  - **Download a model**: the recommended models not yet downloaded, or a typed name;
  - while downloading: a progress bar, drawn by a timer from what the worker thread stored, and **Cancel**. Apply is disabled; the download survives closing the dialog; a finished model becomes the pick;
  - the **Remember API key on this computer** checkbox;
  - Apply now syncs the controller.
- **Chat drawer:** a **Set up an LLM to chat** button, shown while there's no client, opens Settings.
- **Tests:**
  - `test_ollama_models`: the `None` contract, `find_ollama` order and no-swap, the lookup bound, the pull lock;
  - `test_llm_adapters`: the helper's progress, cancel, error line and HTTP error; the adapter raising;
  - `test_settings` and `test_ui_core_llm_settings`: remember and forget, env precedence, a stale key without the flag ignored, 0600, `download_options`;
  - `test_common_file_and_path_utils`: `mode=`, including a leftover 0644 temp file;
  - `test_nicegui_settings` (9 new): the missing panel, Re-check, found elsewhere, no models, download progress / Apply blocked / cancel / failure / typed name / survives close, the remembered key across a new page;
  - `test_nicegui_chat`: the hint;
  - the harness patches `list_ollama_models` to `None` and blocks real pulls.
- **Fixed during the stage:**
  - a typed model name was dropped by the next `_sync`, which rebuilt the download options every time; they are now rebuilt only when the listed models change;
  - after a download, a still-listed earlier pick stayed selected;
  - **found by the owner, not fixed (Future Work):** a name typed into **Download a model** without pressing Enter does nothing. Quasar commits a typed name only on Enter, and the tests and the headless check had always pressed Enter. A workaround (keeping the text from the select's `input-value` events) passed the tests and a headless Chromium check, but changed nothing in the owner's browser, so it was removed. The Enter step is documented instead.
- **Docs:**
  - GUI_GUIDE (Ollama status, download, the remembered key; the settings-file path inside the container was pre-existing drift);
  - README "Choose an LLM";
  - DOCKER_DEPLOYMENT (the plain-text key note in the Security Model; the profile block);
  - INSTALLATION troubleshooting, LLM_ORCHESTRATION, QUICK_START;
  - CHANGELOG.

**Verified (2026-10-27):**
- **Hermetic suite** (`docker compose --profile dev run --rm --no-deps script-runner python -m pytest tests/ -m "not integration"`): 1332 passed, 20 skipped. **GUI tier:** 189 passed (178 at 18.2). `docker compose config --quiet` passes.
- **Real data, headless** (Playwright in Docker). The live stack was not touched. The check used:
  - a throwaway `mcp-docking-ui` container on its own network, with its own settings volume and `host.docker.internal` pointed at nothing;
  - later, a throwaway `ollama/ollama` with network alias `ollama` and an empty volume.

  Results:
  - provider `none` → the chat shows **Set up an LLM to chat**, which opens Settings;
  - Ollama → "Ollama isn't running at http://ollama:11434", the command, and the app link to ollama.com/download;
  - with the throwaway Ollama started while the panel was open, **Re-check** found it within 3 s: "Ollama found at http://ollama:11434. No models downloaded yet";
  - `gemma3:4b`, copied read-only from the live volume, was then listed and picked, and only the Qwen model was offered for download;
  - Apply hid the hint, and "Download 6lu7 and ATP, prepare and dock" parsed with `gemma3:4b` ("Protein: 6lu7 - Ligands: ATP … Still needed: center, box_size");
  - a remembered dummy key → the file was `600 appuser` with `api_key`. After `docker restart`, the dialog showed the key, ticked. Unticking and applying removed it from the file;
  - no page errors. All throwaway containers, volumes and networks were removed afterwards.
- **Not verified live: a real download's progress bar and Cancel.** From Docker on this machine `registry.ollama.ai` times out over IPv4 and IPv6, while the host reaches it, and pypi.org, files.rcsb.org and ollama.com work from containers. So every pull failed with Ollama's own `TLS handshake timeout`. That did verify the error path live: the dialog showed "Download failed: … TLS handshake timeout", and Apply came back on. Progress, Cancel and resume are covered by the GUI tests against a fake pull. They are worth one owner check from a network where `docker exec mcp-llm ollama pull` works.

### Review Stage R5 — Phase 18 review (§4 + §5) — DONE (2026-10-29)

Planning pass: `C:\Users\radek\.claude\plans\snug-orbiting-gadget.md`. Report: `docs/reviews/stage_18_r5.md`.

**Owner decisions (2026-10-29):** CI runs the GUI tier in a `ui` image it builds; R5 may rebuild and recreate the live stack.

**Built:**
- **9 correctness fixes**, all introduced in Phase 18. Each has a test that fails on `6e0ffc4`, except 6 and 9 (config and docs):
  1. Apply refuses a provider without a model (`llm_settings.MODEL_REQUIRED`), and the CLI says so for a command or `--interactive` (`NO_MODEL_MESSAGE`). `LLM_MODEL` defaults to empty since 18.2, so a client with model `""` was applied.
  2. `NO_LLM_REPLY`'s `<name>` is in a code span. In bold, markdown2 passed it through as an HTML tag and it vanished.
  3. `settings_from_form` drops a hidden API key and "Remember" for Ollama/None.
  4. A download finishing after a provider switch no longer overwrites the other provider's model.
  5. A malformed endpoint (`urlsplit`'s `ValueError`) or a non-Ollama reply counts as unreachable instead of killing the search.
  6. `.env.example` and `docs/LLM_ORCHESTRATION.md` suggest `LLM_ENDPOINT=http://ollama:11434`, not `localhost`.
  7. Closing the page cancels its download (`client.on_delete`), so it doesn't hold the one-download lock.
  8. `load_settings` reads `LLM_PROVIDER` as the factory does (`OpenAI` showed as None).
  9. `script-runner` gets `extra_hosts: host.docker.internal:host-gateway`, like `ui`.
- **Quality:**
  - one Ollama listing, `llm_adapters.list_ollama_models`, for the GUI and `OllamaAdapter.list_models`;
  - removed `OllamaAdapter.pull_url`, `find_ollama(default_endpoint=)` and the CLI clarification helpers' unused `output_base`;
  - `SettingsView._ollama_found` is derived;
  - the dialog uses `NO_LLM_PROVIDER`.
- **Coverage gap closed:**
  - a `gui-tier` CI job (`.github/workflows/tests.yml`) builds `mcp-docking-base` and `mcp-docking-ui`, and runs `tests/test_nicegui_*.py`, `tests/test_ui_comparison.py` and `tests/test_ui_results_rendering.py` in the image;
  - the same three are now the GUI-tier command everywhere (README, DOCKER_DEPLOYMENT, `ui_nice/pytest.ini`, `workplan_creation_guide.md`).
- **1 deferral with a trigger:** Cancel is checked per streamed line (`pull_ollama_model`; Future Work).
- **Docs:**
  - DOCKER_DEPLOYMENT (the 0600 mode as measured on Docker Desktop; GUI Tests);
  - GUI_GUIDE (a model is required; closing the tab cancels a download; a key-less provider drops the key);
  - LLM_ORCHESTRATION, `.env.example`, CHANGELOG.

**Verified (2026-10-29):**
- **Hermetic suite:** 1344 passed, 20 skipped (1332 at 18.3). **GUI tier** (extended command): 212 passed (189 + the 18 that ran nowhere + 5 new).
- **The CI job's `docker run` command,** run locally against a freshly built `mcp-docking-ui`: 212 passed.
- **§5:**
  - all 6 images rebuilt;
  - the live stack recreated with the profile (no `-v`, Ollama volume kept);
  - ports on `127.0.0.1`;
  - `--check-health` green with `none` and with Ollama;
  - the stop integration test passed;
  - a CLI workflow with `gemma3:4b` completed (`job_20261029_070450_7a1a17`).
- **Headless end-to-end on port 3000:** provider None → the setup reply with `<name>` shown; a forms-only 1-ligand run completed; OpenAI without a model refused; a remembered dummy key saved `600 appuser` and dropped by None; Ollama found, `gemma3:4b` applied, and a chat parse on a fresh page; no page errors. Test jobs and uploads deleted, the owner's settings file restored.
- **Settings-file mode:** 0600 holds inside Docker on Docker Desktop's Windows mount (another uid gets "Permission denied").

---

## Part 12 — Phase 19: Cleanup pass, docs audit, `.pdbqt` ligands

**Context:** on 2026-11-02 the owner asked which Future Work items were worth doing now, and picked a small cleanup pass plus a check that every doc is current. Two read-only audits of all 17 tracked docs, each checked against the code, found about 50 definitely stale and 35 possibly stale items. Only GUI_GUIDE, `Moldina/README.md` and CHANGELOG came back fully current. The audit also found a code bug: the GUI upload (`ui_nice/setup_tab.py`), the folder scan (`common/file_utils.py`) and the CLI parser all accept `.pdbqt` ligands, but `LigandPreparer.read_ligand` rejects them, so such a ligand fails at preparation. Planning pass: `C:\Users\radek\.claude\plans\ok-plan-and-do-cached-lecun.md`.

**Owner decisions (2026-11-02):**
- remove the whole dead `JobSpec` family, not just fix `DockingSpec`'s default;
- support already-prepared `.pdbqt` ligands (Stage 19.2);
- fix every definitely stale doc item, plus each possibly stale one that holds up against the code.

### Stage 19.1 — Cleanup pass + docs audit — **done (2026-11-02)**

- **`--check-health`:** `_check_health` prints `llm_client.endpoint`, the URL each adapter really uses. Before, it printed `--llm-endpoint` (the Ollama URL) for every provider. New test `test_check_health_prints_the_url_the_client_uses` (real OpenAI adapter, health check patched).
- **`common/schemas.py`:** `ProteinSpec`, `LigandSpec`, `PreparationSpec`, `DockingSpec`, `VisualizationSpec`, `JobSpec` and `get_job_spec_json_schema` removed, with their 7 tests. Nothing outside `tests/test_schemas.py` used them. `MCPToolParameter` and `MCPToolDefinition` stay.
- **`docker-compose.yml`:** the unused `OLLAMA_URL` env var (script-runner) removed. No Python code read it.
- **Docs**, each item re-checked against the code while editing:
  - README: the GUI-test command (a literal `\n`), the prebuilt Moldina binary, test count, Python 3.10+, the sample CLI output, Vina mode;
  - QUICK_START: the job-ID format and the job directory's real contents;
  - INSTALLATION: no `rdkit` marker exists; an LLM is needed for the NL quick start; all four services; `waitress`;
  - DOCKER_DEPLOYMENT:
    - the `/health` payload;
    - an LLM for the CLI examples;
    - no `MOLDINA_*_LIMIT` variables;
    - the three bind mounts and the one named volume;
    - no `vina` binary;
    - non-root already done;
    - `--scale` can't work as is;
    - the GPU block is commented out;
    - results in `orchestrator_output`;
  - LLM_ORCHESTRATION:
    - Sessions-tab Rename;
    - `center.txt` / `parameters.txt`;
    - job IDs;
    - the docking parameters list;
    - measured timings instead of minutes per ligand;
    - `--llm-provider` on the CLI examples;
    - current models instead of llama2;
    - hardware and FAQ rewritten without the personal notes;
  - API:
    - the `search_ligands` tool added;
    - `protein_id` optional and `enable_name_resolution` documented;
    - `prepare_proteins`' required `output_dir`, `remove_heteroatoms=false`, `keep_residues`, and its real response fields and charges;
    - `config_file`;
    - WSL only for native runs;
    - `total_ligands`;
  - VERBOSITY_LEVELS: the real step lines, logger name and request-ID format; MCP demo silences logging rather than enabling DEBUG;
  - SERVICE_SELECTION_AND_DEPENDENCIES:
    - optional download inputs and the real output keys of every tool;
    - `_out.pdbqt`;
    - ranges and PSO/Vina applicability;
    - visualize depends on dock, and the false "uses prepared ligands" line is gone;
    - `JobSpec` replaced by `workflow_definition.py`;
  - DOCKING_PARAMETERS: num_modes 1–50, energy_range 0.1–1000, presets per algorithm with measured times, no PyMOL figure tips;
  - BATCH_DOCKING: an LLM for the CLI, live progress, `script-runner`'s mount path;
  - MOLDINA_DOCKING: the generated files and result keys, PSO examples without `cpu`/exhaustiveness, a "pick the search" tip that matches the measured data;
  - PROTEIN_PREPARATION: zero charges (`manual_rigid`), the `pdb_path` example, `python -m`;
  - LIGAND_PREPARATION: Python 3.10+;
  - STATE_PERSISTENCE_STRATEGY: `file_io` helpers, the `save_results.py` plan/write/finish functions, the Sessions tab;
  - `workplan_creation_guide.md`, `development_process_rules.md`: four MCP services, `docs/reviews/` exists, no `*_INTERACTIVE_URL`, the §5 closing run may be the GUI's Run Docking.

  BATCH_DOCKING's `.pdbqt` claim waits for 19.2, which makes it true. The remaining "Streamlit" mentions are intentional history.
- **Future Work:** the PyMOL non-root half of the security bullet struck; Phase 15's `--check-health` and `DockingSpec` items marked done.
- **Found, pre-existing, not fixed: `search_ligands` fails when nothing matches.** RCSB's search API answers HTTP 204 with an empty body for no hits, and `RCSBDownloader.search_ligands` calls `response.json()` on it, so the tool returns "Failed to search ligands for 'aspirin': Expecting value…" instead of an empty candidate list. Checked against the live service: "adenosine" returns 3 candidates; "aspirin" (the CCD name is systematic) fails. *Fix:* treat 204 / an empty body as no candidates, plus a test. *Recommendation:* fix it in Stage 19.2, which rebuilds a service image anyway. **Owner's decision (2026-11-02): fix it in 19.2.**

**Verified (2026-11-02):**
- **Hermetic suite** (`mcp-docking-base`, as CI): 1338 passed, 20 skipped (R5: 1344, minus the 7 removed schema tests, plus the new health test). **GUI tier**, with the README's corrected one-line command: 212 passed.
- **Real data,** `--check-health` against the live stack (`script-runner` joined to its compose project): "➖ not configured" with no LLM, and "✅ ollama (http://ollama:11434)" with Ollama; all four MCP services healthy.
- **Corrected doc commands run:** `curl :8001/health` → `{"service":"rcsb_downloader","status":"ok"}`; the in-container `curl` connectivity check; `search_ligands` (which surfaced the bug above).
- **Grep:** no `JobSpec` / `DockingSpec` / `get_job_spec` outside `build/`, `dist/`, reviews and plan history.

### Stage 19.2 — Already-prepared `.pdbqt` ligands + `search_ligands` no-match fix — **done (2026-11-02)**

- **`.pdbqt` ligands** (`services/ligand_preparer/__init__.py`):
  - `prepare_ligands_from_file` sends a `.pdbqt` to the new `_use_prepared_pdbqt()`. It checks for one ligand (`ROOT` + `TORSDOF` + atoms, no `MODEL`), copies the file into the prepared directory (not onto itself), and returns the usual result keys: `conversion_method: "provided"`, `pdb_path: None`, `rotatable_bonds` from `TORSDOF`, and a `note` that pH/hydrogens/3D/optimize were not applied.
  - A receptor PDBQT is refused with "not a ligand PDBQT"; docking output with "contains N poses".
  - Pose conversion is unchanged. A Meeko-made PDBQT round-trips through Meeko; one without `REMARK SMILES` falls back to OpenBabel.
- **Same-named inputs** (needed now, pre-existing for `x.sdf` + `x.mol`):
  - The problem: prepared files are named after the input's stem, so `x.sdf` and `x.pdbqt` in one batch would both write `prepared/x.pdbqt`.
  - The fix: `prepare_ligands` passes a `claimed` dict (prepared path → input) down through `prepare_ligands_from_file`, `prepare_ligand` and `_prepare_mol` / `_use_prepared_pdbqt`. `_check_output_free()` refuses the later input **before anything is written** ("would overwrite the prepared ligand from …; rename one").
  - Found while writing the test: a check after the call would have run too late, because the copy had already overwritten the first file.
- **`search_ligands`** (`services/rcsb_downloader/__init__.py`): RCSB's 204 / empty body means no hits, so it returns `[]`, cached like a hit. The CLI callers already print "No ligands found for '…'".
- **Tool text and GUI:** the `prepare_ligands` `ligand_paths` description and the GUI's ligand upload hint say a `.pdbqt` is used as-is.
- **Docs:**
  - LIGAND_PREPARATION: inputs, plus a new "Already-Prepared PDBQT Ligands" section;
  - BATCH_DOCKING: closes 19.1's deferred `.pdbqt` claim, with the same-name note;
  - API: `ligand_paths`; an empty `candidates` on no match;
  - GUI_GUIDE: the upload note.
- **§5:**
  - `prepare_ligands` output keys are unchanged, and the orchestrator reads only `pdbqt_path` (`orchestrator.py:490-495`);
  - the runner's `ligand_id` is still the file stem;
  - `search_ligands`' shape is unchanged;
  - no env var or compose change.
- **Tests:** 6 in `tests/test_ligand_preparer.py`:
  - pass-through with no RDKit step;
  - the same-path input;
  - multi-model refused;
  - receptor refused;
  - `.sdf` + `.pdbqt` together;
  - same-named inputs keep the first file.

  5 in `tests/test_rcsb_downloader.py`:
  - 204 → `[]`, cached;
  - a match parsed;
  - an HTTP error still raises;
  - `resolve_ligand_name` → None;
  - the tool answers `{"query", "candidates": []}`.

**Verified (2026-11-02):**
- **Hermetic suite** (`mcp-docking-base`, as CI): 1349 passed, 20 skipped (19.1: 1338, plus 11). **GUI tier:** 212 passed.
- **Live stack:** `ligand-preparer` and `rcsb-downloader` were rebuilt and recreated only (`-p af6ad… up -d --no-deps`, after checking that no docking was running); `ui` and the rest were untouched.
- **Real data:**
  - **`search_ligands`:** "aspirin" → `candidates: []`; "adenosine" → A1II9, ADN, AMP.
  - **`prepare_ligands`** over a Meeko-made PDBQT, the same without `REMARK` lines, `receptor.pdbqt` and a two-model file: 2 `provided`, plus the two expected errors.
  - **CLI workflow** (Ollama `gemma3:4b`, 6lu7, the two ligand PDBQTs via `--ligand-files`): completed; docked at −4.5 / −4.4 kcal/mol (15 / 14 poses). Pose conversion used `meeko` for the first and `openbabel` for the second, with SDF/PDB/MOL2 written for both.
    - A first attempt failed because gemma3:4b left `prepare_ligands` out of the services for "prepare and dock". That's LLM step selection, not this stage; naming the steps fixed it.
  - **Headless Chromium on port 3000:** Local Files with `6LU7.pdb` and a `.pdbqt` ligand → Run Docking completed; the Results tab shows `meeko_lig` with 15 poses in the viewer; no page errors.
    - The upload hint still shows the old text, because the live `ui` hasn't been restarted (the owner's call).
  - The test jobs, uploads and scratch files were deleted.

### Stage 19.3 — Test-suite audit fixes, real docking test, MCP contract test — **done (2026-11-06)**

**Context:** on 2026-11-06 the owner asked whether all tests are still relevant. The audit ran both tiers, the live integration tests, a clean-archive run and a random-order run. No regressions, but one flaky GUI test, about ten weak or outdated tests, and two gaps that protect the most: no test finishes a real dock, and every test mocks the orchestrator-to-service boundary. **Owner's decision (2026-11-06):** fix those now, and treat the remaining gaps as a separate stage (19.4).

- **The flaky GUI test** (`tests/test_nicegui_results.py`): `test_an_unreadable_log_keeps_the_last_one_and_the_tick_going` asserted `synced == [1]`, but the page's own `ui.timer` (`ui_nice/layout.py:69`, 0.05s in the harness) also ticks during the awaited `controller.tick()`. Instrumented on a private copy: the extra syncs come from a second task, not from the code under test. It failed 12 of 25 runs under full CPU load before, and passes 25 of 25 after. Now asserts `synced` is non-empty — the point of the test is that the tick survives an `OSError`, not how many redraws happen.
- **`tests/test_docker_integration.py`:**
  - **Marked `integration`.** It wasn't, so every hermetic run and CI job waited the full 60s for services before skipping, despite `tests.yml`'s "hermetic unit tests only" comment. The hermetic suite went from 109s to 21s.
  - The two `pass` bodies (one naming an `/app/output` mount that doesn't exist) and `test_all_services_on_same_network` (a repeat of the health check) are gone.
  - `test_complete_docking_workflow_in_docker` only downloaded a protein. It now runs the whole chain through the live services — download → prepare ligand → prepare protein → dock → convert poses — each step reading the previous one's real output, in about 3s.
  - The download/preparation tests asserted only that a `result` key existed. They now assert the real files were written, through the `/app/cache` bind mount.
  - The hand-built JSON-RPC payloads are gone: it calls `common.mcp_client.call_mcp_tool`, the same client the orchestrator uses.
  - **No threshold on the score.** ATP in 6LU7's box at a small population scored anywhere from −2.4 to +108.0 across 11 live runs (measured 2026-11-06), so the test asserts the modes are ranked and `best_affinity` is the first of them.
- **`TestAffinitySort`** (`tests/test_moldina_runner.py`) re-implemented the sort lambda in the test, so it would have passed with the real sort broken. It now docks four ligands whose stdout gives a strong, weak, zero and absent score, and asserts the order `run_moldina_docking` really returns. Verified by reversing the real sort: the old test passed, the new one fails.
- **`_parse_moldina_stdout` had no test at all** — the mocks return stdout with no table, so every affinity in the suite came from the log-file fallback. Added three tests over stdout recorded from the real binary (both searches, which print different column widths), plus one that the stdout table wins over a log file. Verified by making the parser read the RMSD column instead of the affinity: 9 tests fail, previously 0.
- **`tests/test_path_handling.py`** imported `normalize_path_for_docker` through `example_complete_workflow` (a demo script, with a `sys.path` insert) rather than `common.path_utils`, where it lives. `test_path_types_accepted` converted its `Path` to a string before passing it, so it never tested a `Path`; it now passes one.
- **`tests/test_protein_preparer.py`:** `test_pdbqt_format_validation`'s assert sat behind `if len(line) >= 78`, so it could silently check nothing. The length is now asserted, and the charge column is parsed as a float rather than only stripped.
- **`tests/test_llm_adapters.py`:** the smoke test defaulted to the long-gone `llama2` and treated `LLM_PROVIDER=none` as configured. It now requires a real model and uses `is_llm_configured`. Its trailing duplicate `check_health()` assert (already the skip condition) is gone.
- **`tests/test_ui_core_sessions.py`:** the invalid `\*` escape (a `SyntaxWarning` that `pytest.ini`'s `--disable-warnings` hid) is now a raw string.
- **`tests/test_integration.py`'s** docstring called it an end-to-end integration test; the RCSB call is mocked and no service runs. It now says what it covers and points at the real one.

**New: `tests/test_real_docking.py`** (gap 1) — the real Moldina binary, from the repo's own fixtures, in the `moldina-runner` image that has it. No network, no service. Both searches are docked, the poses converted, and the parsed table checked against the `REMARK VINA RESULT` scores in the pose file. `_parse_vina_log` is patched to assert the *stdout* path was used, since the log fallback would otherwise hide a parser break. Self-skips with no binary, so the hermetic suite is unaffected. CI runs it in a new `real-docking` job. Verified by renaming a flag the runner passes: both tests fail.

**New: `tests/test_mcp_contract.py`** (gap 2) — the three `server.py` files were at 0% coverage and every orchestrator test stubs `call_mcp_tool`, so a renamed MCP parameter would pass the whole suite and fail only in production. The real orchestrator now posts through the real client into each real `MCPServer`'s Flask route, with only the service classes faked — `create_autospec`, so any argument the real method doesn't take fails the call. Covers the full five-step workflow's real parameter values, a local protein file, the CLI's ligand search, each tool's schema against its handler signature, required-only calls, and a refused missing parameter. A guard test asserts every registered tool is listed, so a new tool can't quietly go uncovered. Verified against six separate breaks (a renamed dock argument, a dropped `ph`, a handler kwarg the service lacks, a schema/handler mismatch, a dropped `keep_residues`, a wrong CLI argument): each is caught.

**Verified (2026-11-06):**
- **Hermetic suite:** 1379 passed, 11 skipped, 11 deselected in 21s (19.2: 1349 passed, 20 skipped, 109s). The one new skip is `download_structures has no required parameters`, which is true and intended — every input is optional, since a local file may replace the PDB ID.
- **GUI tier:** 212 passed.
- **Real docking:** 2 passed in the `moldina-runner` image, as CI runs it.
- **Live stack:** the rewritten `test_docker_integration.py` passed three times (7 tests, ~6s), plus the stop test and the LLM smoke test. Nothing was left in `cache/` or `orchestrator_output/`; no service was rebuilt or restarted.
- **Break-it checks:** 9 single-line breaks in the real code, each reverted after; all 9 were caught by the named tests.
- **Not covered:** the audit's remaining gaps are Stage 19.4. Coverage was 89% across both tiers before this stage; `server.py` files move from 0%.

### Stage 19.4 — Remaining coverage gaps — **done (2026-11-10)**

Owner's decision (2026-11-06): a separate stage, after 19.3, with its own planning pass (`C:\Users\radek\.claude\plans\plan-and-do-lovely-glacier.md`). Covering the gaps found four real defects. **Owner's decision (2026-11-10):** fix all four in this stage, and rebuild and recreate `protein-preparer` and `ui` on the live stack at the end.

**Fixes** (each test was seen failing on the old code first):
1. **The interactive CLI spun forever at the end of input.** `_run_interactive_loop` caught `EOFError` in its general `except Exception`, printed `❌ Error:` and asked again. Measured on the old code: piped input with no `end` printed `❌ Error: EOF when reading a line` 4,263 times in 10 s, until `timeout` killed it (exit 124). `EOFError` now ends the session like Ctrl+C ("Goodbye!", exit 0).
2. **A missing docking box failed the job with just `'center'`** (a `KeyError` in the dock step's logging). The dock step now checks the box with its other preconditions: "No docking box (center and box_size) set for docking", before the runner is called.
3. **`prepare_protein` with no receptor counted as done.** If the service returned no `pdbqt_path` (it fails per protein, with `status: "failed"` and `errors`), the step was still added to `services_executed` and checkpointed, and the job failed one step later with "No prepared protein available for docking". It now fails at that step: "Protein preparation returned no prepared receptor: <the service's reason>".
4. **`list_models` raised on an unexpected JSON shape** (OpenAI, Anthropic and OpenAI-compatible, which MetaCentrum's adapter inherits). The planned case (an unparseable body) was in fact already handled: in requests 2.34, `JSONDecodeError` is a `RequestException`. The real gap was valid JSON of another shape: a list body, entries without `id`, `data` not a list. Those raised `AttributeError`/`KeyError`/`TypeError` out of the call. A shared `_model_ids()` now checks the shape, and they return `[]`.

**New tests, by area (+106 tests):**
- **CLI** (`tests/test_nlp_orchestrator.py`):
  - **`undo`:** no job, both directly and as a command; a parameter revision (values printed, `pending_changed_params == CORE_PARAMS`); a state-only revision; a prompted number; a non-numeric number, Ctrl+D or Ctrl+C at the prompt; an unknown revision.
  - **The legacy prompts:** an invalid protein ID, a missing one, empty ligands, typed box coordinates with bad triplets, a non-y/n answer, an unknown algorithm. **The hybrid prompt:** "could not extract".
  - **`process_workflow`:** the local-file flags (the folder supersedes the files), a missing local file → 1, job errors → 1, an exception → 1.
  - **`main()`:** `compare`/`cleanup-jobs`, interactive and command mode forwarding their arguments, no command → help and 1, an empty `--list-models`, `--verbose`, `--debug`.
  - **The loop:** Ctrl+C, end of input, piped input without `end`, and a failing command that the loop survives.
  - A scripted-`input()` helper raises a `BaseException` once its answers run out, so a regression fails instead of hanging the suite. A used-up `iter()` raises `StopIteration`, which the loop swallows, so it would hang.
- **Stale lock** (`tests/test_common_file_and_path_utils.py`, the real `FileLock`): a backdated lock is broken at once; a live one is left alone and times out; a lock released between the failed open and the age check; the context manager.
- **OpenBabel fallback** (`tests/test_ligand_preparer.py`): no mocks. A real docked-pose PDBQT with its `REMARK SMILES` removed makes Meeko really fail, and the real `obabel` writes all three formats with both poses. Also: obabel exiting 0 without writing a file is a failure.
- **Docking timeout** (`tests/test_moldina_runner.py::TestDockingTimeout`): the real `_run_cancellable` with a zero timeout and a never-ending process. One of two ligands times out: it is killed, has no log and is reported, while the other docks. All ligands time out → `RuntimeError`. Parallel mode.
- **Orchestrator** (`tests/test_orchestrator_integration.py`): each step precondition (ligands, protein, dock, visualize, prepared ligands), fixes 2 and 3, and visualize with no poses (`status: "skipped"`, no `convert_docked_poses` call, job `completed`).
- **RCSB** (`tests/test_rcsb_downloader.py`): `download_ligand` on a 404, a 503, a connection error and a timeout (nothing written, nothing cached); a failed download is retried, not served from cache; a batch where every ligand fails.
- **LLM adapters** (`tests/test_llm_adapters.py::TestHostedProviderModelListing`), on real `requests.Response` objects, for OpenAI, Anthropic and OpenAI-compatible: health on 200, 401/403/500 and unreachable; listing ids, an auth error, unreachable, and 5 unexpected bodies; URL, auth headers and `timeout=10` asserted.

**Coverage**, hermetic suite (before → after): `nlp_orchestrator.py` 72% → 88%, `common/file_io.py` 86% → 94%, `llm_adapters.py` 87% → 94%, `orchestrator.py` 93% → 95%, `moldina_runner` 92% → 94%, `ligand_preparer` 86% → 88%, `rcsb_downloader` 90% → 91%.

**Found, not fixed** (in Future Work below): a ligand RCSB can't serve is dropped silently from a batch, and two waiters can both break the same stale lock.

**Verified (2026-11-10):**
- **Hermetic suite:** 1496 passed, 11 skipped (from 1390). **GUI tier:** 212 passed. **Real docking** (`moldina-runner` image, as CI runs it): 2 passed.
- **Break-it checks:** 13 single-line mutations, each reverted after (files md5-checked): the 4 fixes undone; the lock's staleness comparison and timeout; the obabel return value and its file check; the timeout message; the RCSB error swallowed; the undo's rerun flag; the folder-over-files `elif`; the skipped-visualize status. Each was caught by the named tests.
- **Live stack**, via a one-off `script-runner` on its network:
  - `--check-health` all ✅;
  - a job with no box through the live services: download and both preparations really ran (receptor `6LU7.pdbqt`), then the job failed with the new box message, and `run_docking` was never called;
  - the piped-input check above, before and after the fix;
  - the job directories were removed afterwards.
- **Live stack update** (as approved): `mcp-docking-base`, `protein-preparer` and `ui` were rebuilt, and only `protein-preparer` and `ui` were recreated (no `down`). Both are healthy.
  - 6LU7 downloaded as `.cif` from RCSB and prepared by the live `protein-preparer`: 4,798 receptor atoms, matching the 2026-11-09 offline check.
  - Headless Chromium on the live `ui`: 200, the "Protein file (.pdb, .cif, .mmcif)" upload with `accept=".pdb,.cif,.mmcif"`, no page errors.
  - `rcsb-downloader`, `ligand-preparer` (2026-11-02) and `moldina-runner` (2026-10-29) still run images built on an older base. Their baked-in `common/` differs from the current one only in comments, plus the unused `JobSpec` classes that `schemas.py` dropped in 19.1, which they don't import. The new base also drops `python-dotenv`, which nothing imports. So they behave the same, and rebuilding them is optional.

### Changelog (Phase 19 — unplanned work, 2026-11-09)

**1. Docs re-audit.** *Trigger:* the owner asked for a deep check that every doc is current. *Changed:* 15 files, each claim checked against the code and against real job output (`orchestrator_output/`). The main findings:
- `.env` is read only by Docker Compose (no `load_dotenv()` anywhere). It passes on the four host ports and `LLM_*`; the other variables in `.env.example` were read by nothing;
- no `<ligand>_out.log` is ever written: `log_path` was `null` in all 7,661 docked results on disk. The log is `<ligand>_moldina_output.log`;
- API.md: an invalid PDB ID returns -32000, not -32602; the error table listed codes no service returns;
- the test commands in QUICK_START, INSTALLATION and DOCKER_DEPLOYMENT (the CI section was a made-up example);
- smaller items: the `mcp_demo` sample's format, Vina's 106 s, a broken anchor, the README's doc list.

*Verified:* all links/anchors resolve; `docker compose config` with `.env.example` as `.env`; hermetic suite 1379 passed / 11 skipped.

**2. A coverage check, and the ligand search documented.** *Trigger:* the owner asked whether the docs cover every capability. Every MCP tool, CLI flag, GUI control and chat intent was checked against the docs. *Gap:* the CLI's search-by-name (Phase 9) was documented only as the raw tool. Its two flows (a name in a new request; a follow-up `search <name>`) weren't, and `search_ligand` and `set_docking_algorithm` were missing from the intent table. *Changed:*
- LLM_ORCHESTRATION: a "Search a ligand by name" section and the two rows;
- GUI_GUIDE: the GUI has no search, and a name there fails as an ID;
- README, API.md: pointers to that section;
- `nlp_orchestrator.py`'s `help`: its example `search ligand aspirin` always finds nothing (the CCD name is "2-(ACETYLOXY)BENZOIC ACID"), so it now says `adenosine`.

*Verified live against RCSB:* "aspirin" → `[]`; "adenosine" → 10 candidates (A1II9, ADN, AMP, …); AIN's name as above.

**3. mmCIF proteins work** (was a pre-existing bug). *Trigger:* found in the audit and fixed at the owner's request. The CLI (`workflow_parser.py`) and the GUI upload accepted `.cif`, and `download_structures` could fetch one, but `ProteinPreparer.read_protein` refused anything except `.pdb`, so the run failed at `prepare_protein`. *Changed* (`services/protein_preparer/__init__.py`):
- new `cif_to_pdb_text()`: gemmi (already a requirement, for Meeko) converts `.cif`/`.mmcif` to PDB text, which goes through the same RDKit reader. It keeps the first model and shortens chain names over one character;
- `.mmcif` accepted by the CLI validator, `--protein-file` help and the GUI upload too;
- the tool description and docstrings updated.

*Found while testing, pre-existing:* a multi-model `.pdb` (NMR entry) read as one conformer per model, and all were written out. The receptor PDBQT got every model's atoms (a 2-model fixture gave 14 `ATOM` lines, not 7). `read_protein` now keeps the first conformer for both formats.

*Tests:* 8 in `tests/test_protein_preparer.py`, on a hand-written mmCIF (not gemmi output):
- the CIF reads like the same PDB (residues, HETATM flags, cleaning, `keep_residues`);
- `.mmcif` and upper-case extensions;
- `prepare_proteins` from CIF;
- multi-model CIF, and multi-model `.pdb`: one conformer and 7 receptor atoms;
- long chain names;
- unreadable CIF → ValueError.

Plus 3 in `tests/test_local_file_input.py` (`.cif`/`.mmcif`/`.CIF` pass validation). All 7 preparer tests that touch the change fail on `HEAD`'s code; mutations removing the conformer trim or the chain shortening are each caught. (Removing gemmi's own model trim is not caught: the conformer trim covers it too.)

*Verified (real data, `moldina-runner` image with the new code mounted; the live stack untouched):*
- 6LU7 downloaded from RCSB as `.cif` and `.pdb` and prepared: 2,500 → 4,798 atoms each, `manual_rigid`. The receptor PDBQTs are identical except 3 of 4,798 lines: hydrogens on the covalently bound inhibitor N3 (HETATM, kept by default). The `.pdb`'s 32 `CONECT` records give its bonds; from the CIF, RDKit perceives them from distances (gemmi writes no `CONECT` for them). Protein atoms are identical;
- ATP docked into the CIF-prepared receptor: `ok`, best −4.3 kcal/mol, 15 modes; poses converted with Meeko to SDF/PDB/MOL2;
- 1D3Z (NMR, 10 models) as `.pdb` and `.cif`: 1,231 atoms each, one model, in the receptor;
- scratch outputs only, deleted.

**Live stack:** `protein-preparer` still runs the old code until it is rebuilt (`mcp-docking-base` first, for the requirements change) and recreated — the owner's call.

**4. Leftovers removed.** `LOG_LEVEL=INFO` (two places in `docker-compose.yml`, read by no code) and `python-dotenv` (`requirements.txt`, never imported) are gone, along with their doc mentions.

*Verified:* hermetic suite 1390 passed / 11 skipped (1379 + 11 new); GUI tier 212 passed.

### Future Work (Phase 19)

- ~~**A ligand download failure is silent.**~~ **Done (2026-11-11), unplanned, after a trigger audit:** `download_structures` returns `failed_ligands` (ID + reason); the run docks the rest and names them in the step output, `job.log`, the CLI summary, the GUI's completion message and the Results tab. Kept in the step's own result, not the job's `errors`, so a CLI run still exits 0 and a later redock or Load still shows them. When no ligand downloads, the job fails at `get_input_files` naming each one. Not pulled from the trigger: the new GETTING_STARTED guide has non-programmers typing RCSB codes by hand, which made a silent typo the likely failure. Verified live 2026-11-11 after rebuilding `rcsb-downloader` and recreating `ui`: CLI `HEM, ATPP` docked HEM, named ATPP, exit 0; CLI `ATPP` alone failed at step 1 naming it; a headless GUI run showed both in the chat reply and on the Results tab. Test sessions removed.
- **Two waiters can both break one stale lock** (`common/file_io.py`, `FileLock`). Both see the old lock as stale; the first unlinks it and creates its own; the second then unlinks *that* one and creates another, so both hold it. `release()` also unlinks whatever lock file is there. This needs a crashed holder (a lock over 30 s old) and two writers waiting at once. *Fix:* break a stale lock by renaming it to a unique name (atomic, so only one waiter succeeds), and keep a token in the file for `release()` to check. *Trigger:* a lost update to a shared manifest seen after a crash. Trigger comment: `common/file_io.py`, `FileLock.acquire()`'s stale-lock branch (added 2026-11-11).

---

## Next step

Phases 11, 12 and **13** are done — see Parts 4–6 above. Phase 13 closed
2026-10-02: Stages 13.1, 13.1b, 13.2, 13.3, Review Stage R1 (its Tier-3
final review), Stages 13.4 and 13.5 (R1's chat-history and box-geometry
deferrals) and the Save Session "no changes" fix (13.4's open finding) are
all committed, and the owner's live-browser check of every Phase 13
control passed.

Phases 14–16 were planned 2026-10-05 (Parts 7–9 above), to run in that
order: parallel docking defaults & transparency → selectable docking
algorithm (Moldina PSO | Vina) → NiceGUI migration. **Phase 14 is done**
(2026-10-05). Its Stages 14.1, 14.2 and 14.3 are done, and so is Review
Stage R1 (`docs/reviews/stage_14_r1.md`), which also closed the review gap
for Stages 13.4/13.5. The owner's browser check of the 14.x caption and
default passed.

**Phase 15 is done** (2026-10-07). Stages 15.1 (runner, MCP tool,
orchestrator, definitions), 15.2 (chat & CLI) and 15.3 (GUI controls & Vina
benchmark) are done, and so is Review Stage R1 with the Cross-Service
Compatibility Review (`docs/reviews/stage_15_r1.md`, commit `7751701`):
9 correctness fixes (one pre-existing CLI bug), and the defaults filled in
one place (Phase 14 R1 deferred #2, closed).
- **2026-10-07, owner's checks:** after rebuilding `mcp-docking-base` and
  `moldina-runner` and restarting `ui`, the live-browser check passed. That
  covered 15.3's controls, R1's chat fix, and Phase 14 R1's two pending
  clicks.
- **Rebuilt runner verified on real data:** `benchmark_docking.py --num-ligands 2
  --worker-counts 4 --docking-algorithm vina --cpu 4` against the live runner
  printed "NOTE: the server ran 2 worker(s), not 4". The new `workers` key
  and the `quota // cpu` clamp both work; both dockings succeeded. The
  outputs were deleted.
- ~~**Not done:** the full fresh-stack rebuild~~. **Done 2026-10-11** in
  Phase 16's Review Stage R1, at the owner's request.
  - All images were rebuilt, and the stack went `down`/`up` under the same
    project name (keeping the Ollama volume).
  - `--check-health` and the stop integration test passed.
  - A GUI-driven 2-ligand Vina run recorded `workers: 2`.
  - Details: `docs/reviews/stage_16_r1.md`, Verification.

**Phase 16 (NiceGUI migration) has started.** Stage 16.0 was planned and
done, and all five spike questions are answered: S2 by the owner's browser
check, S3 in headless Chromium.

**Stage 16.0 is done** (2026-10-08). **Stage 16.1 is done** (2026-10-08): `ui/core` (state, form, run control, sessions), Streamlit rewired onto it, and the bridge's per-thread stdout routing (finding 1). **Stage 16.2 is done** (2026-10-08): `ui/core` chat, box picker, save-as and results view, with Streamlit rewired onto them. **Review Stage R1 is done** (2026-10-08, `docs/reviews/stage_16_r1.md`):
- 3 correctness fixes, one of them pre-existing;
- the stdout proxy replaced by a per-run `on_message` sink;
- 3 deferrals, with triggers, to 16.4/16.6.

**Stage 16.3 is done** (2026-10-12): the `ui-nice` service (port 3001, non-root), the page layout, the `ui-nice` test tier and the parity table. **Stage 16.4 is done** (2026-10-12): NiceGUI's Setup tab and chat drawer, live progress on a `ui.timer`, R1 deferrals #1 and #2 closed (the run's own log; a parse in flight dropped after a session change), and 26 AppTest rows ported. **Stage 16.5 is done** (2026-10-12): the 3Dmol viewer element and the box picker; the owner's camera check passed. **Review Stage R2 is done** (2026-10-12, `docs/reviews/stage_16_r2.md`):
- the slow file work moved off the shared event loop (save-as, geometry, progress);
- 7 correctness fixes, one pre-existing (uploads now each get a directory);
- 3 deferrals with triggers, 2 of them for 16.6/16.7.

**Stage 16.6 is done** (2026-10-12): NiceGUI's Results tab (viewer with ligand/pose grids, chart, save-as with conflict buttons off the loop, Session Log, downloads through the validated `/files` route, Compare Sessions, auto-switch on a finished run), closing R1 Deferred #3 and R2 Deferred #2.

**Stage 16.7 is done** (2026-10-13): NiceGUI's Sessions tab and Settings dialog, closing R2 Deferred #3, with every parity row now ported or classified. Its real-data check found and fixed a pre-existing Load bug (both GUIs), and raised two items for Future Work.

**Review Stage R3 is done** (2026-10-13, `docs/reviews/stage_16_r3.md`):
- 13 correctness fixes, among them both of 16.7's open items (the same-named ligand drop, Plotly's resize error) and a Load-after-rename race found in its own real-data check;
- the Sessions tab no longer re-reads every session (4–6 s) on each chat reply;
- 2 deferrals with triggers;
- §5 clean, closed by a fresh stack (which also ended the UI containers' restart loop), a CLI workflow and a NiceGUI-driven run.

**Stage 16.8 is done** (2026-10-26). Part A, on 2026-10-25, re-timed NiceGUI against the 16.0 baseline and wrote the parity checklist, pre-run headless. The owner signed off. Part B made the cutover: NiceGUI is the `ui` service on port 3000; Streamlit, `ui-nice` and the core paths only Streamlit used are gone; §5 and a headless real-data run on port 3000 were verified.

**Review Stage R4 is done** (2026-10-26, `docs/reviews/stage_16_r4.md`). It covered all of 16.8 plus a phase-wide pass:
- 7 correctness fixes: 3 in 16.8's code (the cpu parse, the latency filter, the installer orphans) and 4 pre-existing (`docker_build.sh`, a JSON-list settings file, the same-named drop, the lost Delete click);
- the dead Streamlit-era sync glue removed;
- a Sessions listing cache;
- 2 deferrals with triggers;
- §5 closed by a full rebuild and a fresh stack, a CLI workflow and a headless end-to-end run.

**Phase 16 is closed.**

**Phase 17 (chat-started docking) is done** (2026-10-26). Its one stage, 17.1, closes the owner's question from the 16.8 parity check: a bare run command in the GUI chat ("run", "redock", "dock with vina") does what Run Docking does, and a complete parse ends with a run hint (Part 10).

**Phase 18 (lean default install) has started** (2026-10-26, Part 11). **Stage 18.1 is done:** PyMOL is removed. **Stage 18.2 is done:** no LLM by default, and Ollama is behind the `local-llm` profile. Commit `40b0a55` is pushed with CI green, and the owner's GUI and Ollama checks passed on 2026-10-27. **Stage 18.3 is done** (2026-10-27): the Settings dialog finds Ollama, says how to start it, and downloads models with progress and Cancel; it can remember the API key (mode 0600); and the chat links to Settings while no LLM is set up. The live download progress is still unverified on this machine (Docker can't reach `registry.ollama.ai`).

**Review Stage R5 is done** (2026-10-29, `docs/reviews/stage_18_r5.md`):
- 9 correctness fixes, all from Phase 18. Among them: a provider without a model, the `<name>` lost from the no-LLM reply, and a remembered key re-saved for a key-less provider;
- one shared Ollama listing;
- CI now runs the GUI tier;
- §5 closed on a rebuilt, recreated stack, with a CLI workflow and a headless GUI run.

**Phase 19 has started** (2026-11-02, Part 12). **Stage 19.1 is done:** the cleanup pass and the docs audit. It found a pre-existing `search_ligands` bug (no matches → error), fixed in 19.2.

**Stage 19.2 is done** (2026-11-02): already-prepared `.pdbqt` ligands are docked as-is, same-named inputs no longer overwrite each other's prepared file, and `search_ligands` answers no match with an empty list. `ligand-preparer` and `rcsb-downloader` run the new code on the live stack.

**Stage 19.3 is done** (2026-11-06): the test-suite audit the owner asked for, and its fixes. A real dock and the orchestrator-to-service boundary are now tested, a flaky GUI test is fixed, the hermetic suite runs in 21s instead of 109s, and several tests that could not fail were repaired. The audit's remaining gaps are Stage 19.4, not started.

**Unplanned work, 2026-11-09** (Part 12 changelog): a docs re-audit and coverage check, mmCIF proteins (plus a pre-existing multi-model receptor bug), and the `LOG_LEVEL`/`python-dotenv` leftovers removed. Committed in `fabcda1`.

**CI:** all three jobs (`test`, `gui-tier`, `real-docking`) passed on `1dd8862`, `fabcda1`, `340a176` and `2c6d9f1`, so the first runs R5 left open are done.

**Stage 19.4 is done** (2026-11-10): the remaining coverage gaps, and 4 fixes they found: the CLI spinning at the end of input, a bare `'center'` error for a missing box, a silent `prepare_protein` failure, and `list_models` raising on an unexpected body. +106 tests; `nlp_orchestrator.py` 72% → 88%. `protein-preparer` and `ui` on the live stack were rebuilt and recreated, and run the mmCIF support and the upload hints. Two items found went to Future Work (Phase 19). Committed in `e1ecd6d`.

**Unplanned work, 2026-11-11:** a trigger audit of every Future Work item and code trigger comment found none fired. Fixed the silent ligand-download failure anyway (see Future Work (Phase 19)), and filled in four trigger comments (`FileLock`, the Settings Enter-to-download issue, `parameters_ran()`'s caller count).

**Phase 19 is complete.** **Next action:** no further phase is planned yet; the owner picks the next work, from Future Work or new requests. Phase 18's open items are in Future Work:
- the Enter-to-download issue;
- R5's Cancel deferral;
- a live download's progress bar, checked from a network that reaches `registry.ollama.ai`.

Other open items still live in Future Work: Phase 15's two R1 deferrals
(CLI update validation; CPUs as a number input, now done), Phase 14's two
remaining R1 deferrals (server-reported worker cap, exact `memory.peak`,
each on its trigger), Phase 13's one R1 deferral
(`pending_changed_params` vs `parameters_ran()`, on its trigger), Phase
12's LLM-classifier-tier item, and from Phase 11: cross-container log
aggregation, the deferred `_maybe_cancel()` duplication, security
hardening remnants.
