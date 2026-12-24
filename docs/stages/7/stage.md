# Stage 7 — B2: GUI form and run guards

Status: DONE (2026-12-05)
Acceptance amended 2026-12-24: five user-visible messages that call a stored Job a "session" (the delete marker, the run's start reply, the stale-plan refusal, the cancelled-run reply and `undo`'s no-active-Job reply) are pinned as "names the Job, holds no 'session'" together with the behaviour each carried, because Stage 23 EC7 bans the word but fixes no replacement wording (R10-18). **Loosened:** A19 compares `PageController.busy` with `ui.core.state.DELETING` instead of its text, the constant's identity being what EC8 promises. Nothing removed (owner, `/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`). Status stays DONE.
Acceptance re-frozen 2026-12-24 (`/approve-stage 6b 7 8 9 10 11 12 12b 17 22`)

Kind: **defect** · Module: M3 · Closes: R0-5, R0-6, R0-7, R0-31, R0-32, R0-36, R0-68, R0-69, R0-70,
R0-71
(`.scratch/r0-baseline/issues/03-stage-b-session-and-state-integrity.md`)

## Goal
What the GUI shows is what runs: the input mode decides the source, a cleared field cannot keep
its old value, a run cannot start on top of a running one, and a failed run always ends visibly.

## Scope
- In: `ui/core/form`: the input mode deciding the source keys (`protein_id`, `protein_file`,
  `ligand_ids`, `ligand_files`, `ligand_folder`), and a fourth input mode, **Mixed**, for a local
  file combined with RCSB IDs (owner, 2026-12-05); `sync_form_into_params` removing cleared keys or
  raising an error naming the field; the summary built from the same source keys as the run; the
  `max_workers` None compare. `ui/orchestrator_bridge` and `ui/core/run_control`: `logger.exception`,
  an error message that is never empty, "not running and no result" treated as failure,
  `BaseException`, run state assigned only after a successful start, the run-in-progress guard
  moved into core. `ui/core/sessions`: loading a Job without saved Parameters. `ui/core/box_picker`:
  validating prep with its own parser. `ui_nice/setup_tab`: the Mixed panel, and Save Session
  disabled while a delete runs. The broad catches that hide programming errors.
- Out: the CLI (Stage 8); one shared Session module (Stage 10); `ui_nice` ratchet lines (Stage 10);
  the LLM client's typed errors (Stage 11).

## Exit criteria
Each named defect is reproduced first (a failing test against today's code), then fixed.

Source (R0-6, owner's option C):
- EC1. The Parameters a run, a redock plan or Save Session uses carry only the source keys the
  input mode uses (`MODE_SOURCES`). After a protein upload, switching to RCSB IDs and entering
  6LU7 runs with `protein_id` 6LU7 and no `protein_file`. After New Session, switching back to Local
  Files runs with the upload again, without a new upload. The summary's Protein and Ligands lines come from the
  same keys, and a ligand folder appears there. GUI-tier test, plus the headless probe at close.
- EC2. A fourth input mode, Mixed, shows the Protein ID field, the protein upload, the Ligand IDs
  field and the ligand upload. An uploaded protein with ligand IDs and uploaded ligands runs with
  `protein_file`, `ligand_ids` and `ligand_files`. A Protein ID together with a protein upload is
  refused with an error naming the protein, and no run starts.
- EC3. A chat message that names a source the current mode does not use switches the mode to
  `mode_for_source(...)`, and the reply says so. A named `protein_id` replaces a protein upload,
  a named `ligand_folder` replaces uploaded ligand files, and named `ligand_ids` replace a ligand
  folder. A Load sets the mode from the loaded Parameters.

Cleared fields (R0-7, R0-70):
- EC4. If all three Center fields (or all three Box size fields) are empty, `center` (or
  `box_size`) is removed from the Parameters, and Run is refused naming `center` (`box_size`) as
  missing. A partly filled or unparsable Docking box field, or an empty or unparsable pH or
  Exhaustiveness field, returns an `Outcome.error` that names the field's label (`Center Y`,
  `pH`, `Exhaustiveness`). This holds for Run, the redock plan and Save Session. A refusal
  starts no bridge, writes no checkpoint or draft, and leaves `state.params` unchanged. That
  includes an all-empty group in a redock: the plan checks for missing Parameters before it
  checkpoints. No cleared
  field silently keeps its previous value.
- EC5. `max_workers(state)` with `param_max_workers` set to None or `""` returns the bound without
  raising.

Run ending (R0-5):
- EC6. A run raising an exception with an empty message ends as failed:
  `OrchestratorBridge.get_error()` is non-empty, the traceback is logged (logger
  `ui.orchestrator_bridge`), and `process_docking_bridge` sets `job_done` and posts a
  "Workflow failed: …" reply. The same holds for a `BaseException` that is not an `Exception`.
  A finished bridge with no result and no error, or a result whose status is not `completed`,
  `cancelled` or `failed`, also ends as failed with a reply. No run stays "running" without an
  outcome.
- EC7. The box picker's prep job ends visibly too: any ending other than `completed`
  (including `cancelled`, or no result and no error) sets the panel error, and a geometry command
  waiting for it gets a chat reply.

Guards (R0-31, R0-36, R0-68):
- EC8. While this client's docking bridge runs, or a save or a delete is in progress
  (`state.busy`), `run_control.run_docking`, `confirm_redock` and `save_session` return an
  `Outcome.error` with the reason. They start no bridge, write no checkpoint or draft, and keep a
  staged redock plan. The guard is `ui.core.run_control.blocked_reason(state)`, tested through
  core rather than the view. In the GUI, Save Session is disabled while a delete runs.
- EC9. If starting the run fails (the bridge's `start_workflow` raises `RuntimeError` or
  `OSError`), the result is an `Outcome.error` and a logged traceback. `job_id`, `job_name`,
  `viewed_job_id`, `bridge`, `job_done`, `run_log` and the interactive session keep their values
  from before the click.

Load (R0-32, owner's "view only"):
- EC10. Some Jobs are loaded **view only**: a Job without saved Parameters (no draft and no
  checkpoint), and a Job whose Parameters no input mode can show (`mode_for_source` returns
  None). For these, `resume_session` returns False. The state is left as after New Session
  (`job_id` None, no active session, form unchanged), `viewed_job_id` is the loaded Job, and a
  reply says why it cannot be redocked. A following Run starts a new Job and writes nothing into
  the loaded Job's folder.

Prep and catches (R0-69, R0-71):
- EC11. Starting the box picker's prep leaves `state.parser.parsed_workflow` and `state.params`
  unchanged, so a chat follow-up still reports a missing Docking box. Prep needs only a protein
  source: an invalid pH or Docking box field does not refuse it.
- EC12. In `run_docking` and `start_box_picker_prep`, a `ValueError` from validation shows
  "Validation error: …", but a programming error (for example a `TypeError`) propagates and is not
  reported as a validation error. In `rename_session_file`, an `OSError` or `ValueError` gives
  "Rename failed: …", and any other exception propagates. `chat.parse_failed` logs the exception
  with its traceback.

Throughout:
- EC13. The characterisation tests in `tests/characterization/7` stay green, and so do the host
  tier and the GUI tier.

## Real-data example
In the live GUI, run as a headless-browser check against a throwaway stack (and by the owner in
the live stack):
1. Upload a protein in Local Files.
2. Switch to RCSB IDs, enter 6LU7 and ligand ATP, then clear the Docking box Center Y.
3. Press Run. The run is refused, naming Center Y.
4. Fill the box and press Run. It docks 6LU7, not the upload; the first parameter checkpoint
   (`checkpoints/rev_000001_parameters.json`) has `protein_id` 6LU7 and no `protein_file`; the summary showed 6LU7.
5. Switch to Mixed with the same upload and ligand IDs ATP. The summary names the upload and ATP,
   and a run docks the uploaded protein with ATP.

## Design
### Approach
Six slices, each test-first and committed separately. The defects are independent of each other,
apart from the source rule, which the summary, the run and Load all share.

1. **Run ending (EC6, EC7).** In `OrchestratorBridge._run`, the `except Exception` is replaced by
   `except BaseException as exc`. The handler logs the failure with `logger.exception` and records
   `str(exc) or type(exc).__name__`, so the error is never empty. It re-raises an exception that is
   not an `Exception` (`SystemExit`, `KeyboardInterrupt`) once the error is recorded. In
   `process_docking_bridge`, the final `else` branch, which today returns without an outcome,
   becomes a failure: "Workflow failed: the run ended without a result" (or "…with status <s>").
   In `process_box_picker_bridge`, the `NOTE (known gap)` comment goes: every ending other than
   `completed` sets the panel error, and pending geometry commands get a reply ("Receptor
   preparation was stopped" for `cancelled`, "ended without a result" for nothing at all).
2. **Guards in core (EC8, EC9).** `busy` moves from `PageController` to `GuiSession.busy`, and the
   `SAVING`/`DELETING` constants and their reasons move to `ui/core/state.py`.
   `PageController.busy` becomes a property over `state.busy`, and `ui_nice.controller` re-exports
   the constants, so the views and their tests keep their names. `run_control.blocked_reason(state)`
   holds the rule that `PageController.blocked_reason` delegates to. `run_docking`,
   `confirm_redock` and `save_session` check it first. `run_docking` and `confirm_redock` assign
   `job_id`, `job_name`, `viewed_job_id`, `job_done`, `run_log`, `bridge` and the session's
   activation only after `start_workflow` returns. A `RuntimeError`/`OSError` from it is logged and
   becomes an `Outcome.error`. In `setup_tab`, the Save Session button is enabled only when there
   is an active Job and nothing blocks it.
3. **Cleared fields (EC4, EC5).** `collect_form_params` raises `FormError(field, message)`, a
   `ValueError`, for a partly filled or unparsable Docking box group or an empty or unparsable pH or
   Exhaustiveness field. An all-empty Center or Box group is left out of the result.
   `sync_form_into_params` computes everything first. Only on success does it write
   `state.params`, popping `center`/`box_size` for an all-empty group. It returns the run
   Parameters. `run_docking`, `plan_redock` (via `run_docking`) and `save_session` turn a
   `FormError` into `Outcome(error=str(exc))`. The other `sync_form_into_params` caller is the box
   picker prep; slice 6 moves it to `run_source`. `plan_redock` checks `missing_required_params`
   before `save_parameters_checkpoint`, so a refused redock writes no revision. `max_workers` compares
   `whole_number(...) or 1`.
4. **Source per mode, and Mixed (EC1–EC3).** One table decides the source:

   | Mode (`input_mode`) | Label | Source keys used |
   |---|---|---|
   | `rcsb` | RCSB IDs | `protein_id`, `ligand_ids` (from the two ID fields) |
   | `local_files` | Local Files | `protein_file`, `ligand_files` (uploads) |
   | `folder` | Batch Processing | `protein_id` (field), `ligand_files` (uploads) or `ligand_folder` (from chat) |
   | `mixed` | Mixed | `protein_id` (field) or `protein_file` (upload); `ligand_ids` (field) and `ligand_files` (uploads), combined |

   `run_source(state)` returns the set keys of the current mode. `protein_id` and `ligand_ids`
   come from the form fields, the others from `state.params`. It raises `FormError("Protein", …)`
   when Mixed has both a Protein ID and an upload, and `FormError("Ligands", …)` when Batch has
   both a folder and uploads (which a chat or upload rule below prevents). The run Parameters are
   `state.params` without the five source keys, plus `run_source(state)`. Uploads therefore stay in
   `state.params` across a mode switch. `params_summary` reads `run_source`; on a conflict it shows
   the conflict instead of a name. `mode_for_source(params)` returns the first mode, in table
   order, whose keys cover every set source key and that has no conflict, or None.
   The chat rule is `follow_named_source(state, named) -> Optional[str]`, called by
   `chat.apply_parsed_message` after `apply_parsed_params`:
   - a named `protein_id` pops `protein_file`;
   - a named `ligand_folder` pops `ligand_files`;
   - named `ligand_ids` pop `ligand_folder`.

   If a named source key is not one the mode uses, the mode becomes `mode_for_source` of the keys
   now in use plus the named ones. The function returns a line for the reply ("Switched the input
   to **Mixed** to use …"). The upload rules mirror it: a protein upload already pops `protein_id`
   from `state.params`, and in Mixed it also needs the Protein ID field cleared, so
   `apply_protein_upload` clears `param_protein_id` only when the mode is `mixed`. A ligand upload
   already pops `ligand_folder`. `setup_tab` gets the fourth radio option and a Mixed panel built
   from the existing widget helpers (the form keys may appear in several panels, as Protein ID
   already does).
5. **Load (EC10, EC3's Load half).** `resume_session` reads the draft or the latest checkpoint.
   If there is none, or `mode_for_source(loaded)` is None, it loads the Job view only: it calls
   `start_new_session(state)`, sets `viewed_job_id`, posts the reply and returns False. Otherwise
   it sets `input_mode` from `mode_for_source(loaded)` before `load_params_into_form` and returns
   True. It reads everything before changing any state, as today, so a refused Load still leaves
   the GUI as it was. The Sessions tab's Load handler is unchanged apart from ignoring the
   return value. The reply goes through `reply()` and the views redraw from the state.
6. **Prep and catches (EC11, EC12).** `start_box_picker_prep` validates
   `{"services": PREP_SERVICES, "parameters": run_source(state)}` with a new `WorkflowParser()`.
   It neither syncs the form nor writes `state.params`, and catches only `ValueError` (which
   includes `FormError`). `run_docking` catches only `ValueError` around `validate_workflow`.
   `rename_session_file` catches `(OSError, ValueError)`; `rename_job` raises `JsonFileError`
   subclasses, which are one or the other, and `FileNotFoundError`. `chat.parse_failed` logs the
   exception with its traceback: WARNING for `ValueError`/`OSError`, ERROR for anything else. It
   keeps today's reply. This parse is the GUI's LLM boundary, and the LLM client's typed errors
   arrive in Stage 11. The chat drawer's `except Exception` stays as that boundary. The Sessions
   tab's two `except Exception` handlers (listing, compare) already log with `exc_info` and stay.

### Public interface (used by the acceptance checks)
```python
# ui/core/state.py
INPUT_MODES = ("rcsb", "local_files", "folder", "mixed")   # DEFAULT_INPUT_MODE stays "local_files"
SAVING = "Saving results..."; DELETING = "Deleting session..."   # moved from ui_nice.controller
BUSY_REASONS: dict[str, str]                                     # SAVING/DELETING -> reason text
class GuiSession:
    busy: Optional[str] = None                                   # new field: SAVING, DELETING or None

# ui/core/form.py
class FormError(ValueError):
    field: str                     # the field's label: "Center X".."Box Z", "pH", "Exhaustiveness",
                                   # "Protein", "Ligands"; str(e) starts with the label
SOURCE_KEYS = ("protein_id", "protein_file", "ligand_ids", "ligand_files", "ligand_folder")
MODE_SOURCES: Mapping[str, frozenset[str]]       # the table above
def run_source(state) -> dict                    # raises FormError on a Mixed/Batch conflict
def mode_for_source(params: Mapping) -> Optional[str]
def follow_named_source(state, named: set[str]) -> Optional[str]   # reply line, or None
def collect_form_params(state) -> dict           # raises FormError; source per mode
def sync_form_into_params(state) -> dict         # raises FormError before writing state.params;
                                                 # returns the run Parameters
def max_workers(state) -> int                    # tolerates None / "" in param_max_workers
def params_summary(state) -> Optional[str]       # Protein/Ligands from run_source; folder shown

# ui/core/run_control.py
def blocked_reason(state) -> Optional[str]       # running bridge first, then state.busy
def run_docking(state, output_base, bridge_factory) -> Outcome    # error when blocked, on a
                                                 # FormError, a ValueError from validation, or a
                                                 # failed start; otherwise as today
def confirm_redock(state, output_base, bridge_factory) -> Outcome # error when blocked (plan kept)
def save_session(state) -> Outcome               # error when blocked or on a FormError
def process_docking_bridge(state) -> bool        # every finished run gets an outcome

# ui/orchestrator_bridge.py
OrchestratorBridge.get_error() -> Optional[str]  # non-empty whenever the run raised
                                                 # (str(exc) or the exception's type name)

# ui/core/sessions.py
def resume_session(state, job: dict, output_base: Path) -> bool   # False = loaded view only
def rename_session_file(job: dict, new_name: str) -> Optional[str]  # catches OSError/ValueError only

# ui/core/box_picker.py
def start_box_picker_prep(state, output_base, bridge_factory) -> tuple[bool, Optional[str], str]
                                                 # own parser; state.params and state.parser untouched
def process_box_picker_bridge(state, output_base, *, apply_geometry=...) -> bool

# ui/core/chat.py
def parse_failed(state, exc: Exception) -> None  # logs with traceback (logger "ui.core.chat")

# ui_nice/setup_tab.py — radio "input_mode" gains "mixed" ("Mixed"); its panel's upload widgets
#   are marked "upload-mixed-protein" and "upload-mixed-ligands"; Save Session ("save-session")
#   is disabled while blocked
# ui_nice/controller.py — PageController.busy is a property over state.busy; SAVING, DELETING
#   re-exported
```
The bridge protocol that `bridge_factory` returns (`start_workflow`, `is_running`,
`get_log_lines`, `get_result`, `get_error`, `request_stop`, `stop_requested`) is unchanged, so
`tests/ui_fakes.FakeBridge` still fits.

### Slices, ports and adapters touched (A4 category for each dependency)
- M3 only: `ui/core` (the logic) and its two adapters, `ui/orchestrator_bridge` (the bridge
  thread) and `ui_nice` (the views). No port changes. The bridge class is still injected as
  `bridge_factory` (an in-process stand-in in tests). `WorkflowStateManager` runs on a temp
  directory (local stand-in, used directly). `WorkflowParser` is in-process.
- No true-external or remote dependency is touched: the LLM is behind `parse_message`, which this
  stage does not change.

### Level check (does this stage fire an A0 trigger?)
No. The stage adds no inbound adapter, no docking engine and no use-case family. The fourth input
mode is a form state in the existing GUI. CF-11's Future Work trigger does not fire.

### Data shapes and contract changes
- No interchange contract changes. Checkpoint and draft Parameters keep their keys. A run can no
  longer carry a source key its mode does not use, and that narrows the values written, not the
  shape. Job folder, saved bundle and tool contracts are untouched.
- `GuiSession` gains `busy` and `input_mode` gains the value `mixed`. Both are in-memory GUI
  state and are never persisted.

### Files
- `ui/core/state.py`, `ui/core/form.py`, `ui/core/run_control.py`, `ui/core/sessions.py`,
  `ui/core/box_picker.py`, `ui/core/chat.py`, `ui/core/uploads.py` (Mixed clears the Protein ID
  field on a protein upload), `ui/orchestrator_bridge.py`
- `ui_nice/setup_tab.py` (Mixed panel, Save Session enabling), `ui_nice/controller.py` (`busy`
  property, re-exports), `ui_nice/sessions_tab.py` (Load's return value, `busy` through the
  controller as today)
- Tests: `tests/test_ui_core_form.py` (new; R0-83 names `ui/core/form` as untested directly),
  `tests/test_ui_core_run_control.py`, `tests/test_ui_core_sessions.py`,
  `tests/test_ui_core_box_picker.py`, `tests/test_ui_core_chat.py`,
  `tests/test_ui_orchestrator_bridge.py`, `tests/test_nicegui_setup.py`,
  `tests/test_nicegui_sessions.py`
- CI and commands: `tests/acceptance/7/test_stage7_gui.py` joins the CI `gui-tier` job's file
  list (`.github/workflows/tests.yml`) and the GUI-tier command in `CLAUDE.md`
- Docs: `docs/architecture.md` if it names the controller's `busy`; `GLOSSARY.md` gains
  **Input mode** (and its four values) if absent; the R0 issue file's `Status:` line at close.

### Test seams (unit, contract/integration, live, evals)
- **`ui/core` with a `GuiSession`, `tests/ui_fakes` bridges and a tmp `output_base`** (host
  tier). Catches the source rule, the field errors, the guards, the run-ending outcomes, Load
  view-only and the parser isolation, all through the public functions. Misses the widget
  wiring and the real thread timing.
- **`OrchestratorBridge` with `WorkflowOrchestrator` patched to raise** (host tier, a real
  thread). Catches the empty-message and `BaseException` paths and the logged traceback
  (`caplog`). Misses a real orchestrator failure.
- **NiceGUI `user` fixture** (GUI tier, in the UI image; `tests/nicegui_harness.py`). Catches the
  Mixed panel, the mode switch reaching the fake bridge's `start_workflow` arguments, and Save
  Session disabled during a delete. Misses a real browser and the real services.
- **Headless browser against a throwaway stack** (close, the real-data example). Catches the whole
  path to a real `workflow_manifest.json`. Misses nothing the owner's live check would see, except
  the owner's own browser.
- No contract or eval tier: no port or prompt changes.

### Dependencies added (with reasons)
None.

### Risks and open questions
- **Existing tests that pin a named defect.** Some current unit and GUI tests may assert today's
  behaviour, for example a local upload winning in another mode, or "Validation error" for any
  exception. Each such test is changed in the same slice as the fix, named in the commit message
  and listed in the close report. Approving this design approves those changes and nothing wider
  (G2).
- **Mixed sources from the CLI.** A Job whose Parameters hold both `protein_id` and
  `protein_file`, or a folder with files or IDs, matches no mode and loads view only. Only the CLI
  writes such Jobs (it keeps the orchestrator's precedence until Stage 8 and 10), and the reply
  says why.
- **Box-picker prep Jobs are listed in Sessions**, because they write `workflow_results.json`.
  Today a Load resumes them with the previous Session's Parameters (R0-32). From this stage they
  load view only. Hiding them from the listing is not in scope.
- **A failed start leaves its new Job folder** with one checkpoint and no `workflow_results.json`.
  The listing does not show it. Cleaning it up would need a delete inside an error path; it is left
  and noted in the close report.
- **Unverified:** how NiceGUI reports an exception that propagates out of an event handler (EC12
  lets programming errors propagate from core). The GUI tier checks that one is logged, not shown
  as "Validation error". If NiceGUI swallows it silently, the controller's handlers get a logging
  wrapper in slice 6.
- Open questions: none. The owner decided the source rule (option C, with Mixed), view-only Load,
  and refusal for a cleared field (2026-12-05).

Design approved 2026-12-05 (owner, no requested changes). Accepted 2026-12-05 (owner).
Acceptance amended 2026-12-11: the run-ending checks (A15) build the GUI bridge through `tests/harness/` (`harness.bridge(harness.fake_tools())`, "Harness needed" in acceptance.md), and the GUI fixture's bridge stand-in takes any constructor arguments, so Stage 13's `OrchestratorBridge(tools)` touches only the harness; no check changed meaning (owner, /amend-acceptance 7).
Acceptance re-frozen 2026-12-14 (owner, /approve-stage 7).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/7/`
- Characterisation: needed — `tests/characterization/7/` over `ui/core` form, run control, uploads
  and sessions, excluding the named defects
- Port contract suite: not needed (no port changes)
- Eval set: not needed (no prompt, ranking or agent behaviour changes)

## Close report (2026-12-05)

**Delivered:** see "Delivered" below.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `2947 passed, 126 skipped, 102 deselected in 363.87s` (final run, all Stage 7 commits). The repo-write guard flagged one new file, `.scratch/stage7-findings/issues/01-failed-start-leaves-a-job-folder.md`. I wrote that issue file during the run myself; no test created it. The run before it had 2912 passed and 1 failed, the locked-section test in item 2 · GUI tier (the
`CLAUDE.md` command, now with `tests/acceptance/7/test_stage7_gui.py`, `--fail-on-skip`, image
`mcp-docking-ui:stage7`) → 239 passed · spec tests: `tests/acceptance/7` and
`tests/characterization/7` pass on the host, together with the GUI file in the GUI tier.
Characterisation: 55 passed · `pre-commit run --all-files` → all hooks pass · ratchet
`check --base stage-7-start`: ruff 106 → 106, importlinter 6 → 6 · `tools/check_contracts.py` →
valid · mypy: not run. It is not installed on the host, and its scope (`common/`,
`services/llm_orchestrator/`) has no changes this stage. Chemistry and receptor tiers: not run,
because no file they cover changed (`git diff --name-only stage-7-start..HEAD` touches only
`ui/`, `ui_nice/`, tests and docs). Spec files: `git diff stage-7-start..HEAD --
tests/acceptance/7 tests/characterization/7 docs/stages/7/acceptance.md` is empty.

**Mutation testing:** I used a scratch copy of `tools/mutate.sh --tag stage6b` that also runs
`tests/acceptance/7`, because `mcp-docking-base:latest` does not exist on this machine. It
covered 8 changed files: `ui/core/{form,state,run_control,box_picker,sessions,chat,uploads}.py`
and `ui/orchestrator_bridge.py`. The `ui_nice/` files need NiceGUI, which the base image lacks.
- First run: 1890/2235 killed (84.6%).
- After the tests in f04f7e1: 2022/2235 killed (90.5%), with 208 survived, 4 not covered and
  1 timeout.
- 8ce0898 adds four tests aimed at 12 more survivors in `follow_named_source` and
  `run_source`. I did not re-measure after it.

The remaining survivors in code this stage wrote or changed are equivalent:
- `zip(..., strict=True)` → `strict=False`/removed. The key tuples have equal length by
  construction.
- `.get(key, default)` default swaps where the key is always present. `state.form` always holds
  the Docking box keys and `MODE_SOURCES` holds every mode `INPUT_MODES` offers.
- `""` ↔ `None` swaps on values that are only tested for truth.
- `form_ph`'s fallback string "XXXX" mutants. Any unparsable text gives None.
- `_has_revision_history`'s manifest-name mutants. A manifest without checkpoints holds no
  Parameters, so both answers load view only.
- `_source_conflict`'s `ligand_ids` term. No mode's source contains both `ligand_ids` and a
  folder.

The rest, about 150, sit in lines this stage did not change. The largest groups:
- `chat.apply_parsed_message` (28)
- `run_control.plan_redock`'s unchanged lines (21)
- `chat.parse_message` (14)
- `uploads.save_upload` (8)
- `state.form_defaults` (8)

They are recorded in Future Work. Survivors in `orchestrator_bridge` are in log-queue draining
(`break` → `return` at the end of the loop, which is equivalent).

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| Stage 6's locked-section acceptance test failed once in the final host run (2912 passed, 1 failed), while a GUI-tier container loaded the CPU. Alone, right after, it passed. The assertion text was lost | `tests/acceptance/6/test_stage6_one_locked_section.py::test_concurrent_writers_allocate_gapless_revisions_with_their_files` | Close run, item 1 | Reproduce under load with full output (`-rA`). It is the first failure on the Windows host. Stage 7 did not touch the state manager | `.scratch/r2-findings/issues/01-locked-section-test-failed-once-on-linux.md` (comment) |
| A run whose start fails leaves a new Job folder with one parameter checkpoint. The Sessions listing does not show it | `ui/core/run_control.py` `run_docking` (checkpoint before `_start`) | Reading the code for EC9; A20 checks only the GUI state | Defer to Stage 8: remove the folder or write a failed result | `.scratch/stage7-findings/issues/01-failed-start-leaves-a-job-folder.md` |
| Design deviation: `chat.parse_failed` logs at WARNING for every exception type, not ERROR for those other than `ValueError`/`OSError` | `ui/core/chat.py` `parse_failed` | GUI tier: the LLM adapters raise `RuntimeError` for an outage (`services/llm_orchestrator/llm_adapters.py:64-67`), so ERROR failed NiceGUI's error-log check and would report every outage as an error | Keep. The traceback is still logged. Stage 11's typed LLM errors can split the levels | da8cc1c; this report |
| Design deviation: the box picker's prep also passes the form's pH when it parses. The design said "the source only" | `ui/core/box_picker.py` `start_box_picker_prep` | Slice 3: protonation needs the pH the user set, and an unparsable pH is dropped, not refused (EC11 holds) | Keep | this report |
| `mcp-docking-base:latest` is missing on this machine, so `tools/mutate.sh` without `--tag` fails | local images | `docker image ls` | Rebuild the `:latest` images (open item in the plan's Next step) | plan Next step (existing) |
| `tools/mutate.sh` still cannot add a stage's acceptance folder. This close used a scratch copy again | `tools/mutate.sh` | Item 1 | Add `--acceptance <id>` the next time the tool changes | Future Work row "576 surviving mutants…" (updated) |
| About 150 mutation survivors in `ui/core` lines this stage did not change | `ui/core/chat.py`, `run_control.py`, `uploads.py`, `state.py` | Item 1 | Work them when Stage 10 moves those functions | Future Work row "208 surviving mutants in Stage 7…" |

One risk from the design is settled without code. NiceGUI 3.17.1 hands handler exceptions,
sync and async, to `app.handle_exception`, which logs them with `log.exception`. I verified
this in the UI image. A programming error that now propagates from `run_docking` or the prep is
therefore logged with its traceback, and no wrapper was needed.

**3. Docs updated:**
- `GLOSSARY.md`: "Input mode".
- `docs/GUI_GUIDE.md`: the four modes, the mode decides what is docked, Mixed, refused fields
  by name, view-only Load, `busy` in `GuiSession`.
- `docs/GETTING_STARTED.md`: Mixed.
- `CLAUDE.md` and `.github/workflows/tests.yml`: the GUI-tier file list.
- Comments in `ui_nice/controller.py` and `ui/core/run_control.py`.
- `docs/plan.md`: stage table, Q2 row, Next step, Future Work.

Pre-existing drift fixed: `ui_nice/controller.py`'s docstring described `busy` as the
controller's own flag. GLOSSARY: Input mode.

**4. Acceptance run sheet** (the manual rows of acceptance.md, run by the agent first; the owner
repeats them):

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A6 | As in the real-data run | Done as Playwright-in-Docker against throwaway stack `dockingtest-0079fef7` (`:stage7` images), steps 1–4; see item 5 |
| A26 | Both green (the GUI tier with `--fail-on-skip`) | GUI tier: 239 passed. Host tier: 2947 passed (final run; see item 1) |
| A27 | Each slice's checks fail before its fix and pass after (the verified baseline is the paragraph at the top) | The pre-fix failures are those of acceptance.md's baseline paragraph, verified on `stage-7-start` when the spec tests were written. I relied on that paragraph and did not re-run each slice's checks on the tag. Deviation: the commit messages name the R0 items each fix closes (296c1b2 R0-5; c119f78 R0-31/36/68; 5832338 R0-7/69/70; cab5abb R0-6; 7c1a87e R0-32; 15a0726 R0-71), not the failing test names. All checks pass after |
| Real-data run | (owner, live stack) | Done in a throwaway stack instead (item 5). The owner repeats it in the live stack |

Executable acceptance tests: `python3 -m pytest tests/acceptance/7 tests/characterization/7`
(host) plus `tests/acceptance/7/test_stage7_gui.py` (GUI tier). All pass. Acceptance files
unchanged since approval: yes.

**5. Real-data example:** two Playwright-in-Docker scripts (`--network container:<ui
container>`) against throwaway stack `dockingtest-0079fef7`, built from `:stage7` images, with
the LLM overridden to local Ollama. The stack was torn down afterwards (0 containers left).
```
Steps 1-4 (Local Files upload → RCSB IDs 6LU7 / ATP, Center Y cleared):
  summary after the switch: Protein 6LU7, Ligands ATP (not the upload)
  Run → refused: "Center Y: empty while the other fields of its group are set."
  Center Y filled, Run → job_20261205_171248_878281
  checkpoints: rev_000001_parameters.json … rev_000006_state.json
  rev_000001: {'protein_id': '6LU7', 'protein_file': None, 'ligand_ids': ['ATP'],
               'ligand_files': None, 'ligand_folder': None,
               'center': [-10.7, 12.4, 68.9], 'box_size': [20.0, 20.0, 20.0]}
  completed ['get_input_files', 'prepare_ligands', 'prepare_protein', 'dock', 'visualize']
  [('ATP', -4.5)]   inputs: 6LU7.pdb, 6LU7_download_meta.json, ATP.sdf
Step 5 (Mixed, uploaded 6LU7 as upload_6lu7.pdb, Ligand IDs ATP):
  summary: Protein upload_6lu7.pdb, Ligands ATP
  Run → job_20261205_172400_4c4fe6
  rev_000001: protein_file …/upload_6lu7.pdb, ligand_ids ['ATP'], no protein_id
  inputs: local/protein/upload_6lu7.pdb; only ATP downloaded
  completed (all five steps), [('ATP', -4.4)]
```

**6. Secrets scan:** `gitleaks detect --log-opts="stage-7-start..HEAD"` (8.18) → no leaks found.
`git diff stage-7-start..HEAD | grep -nE 'key|token|secret|…'` → only dict-key names in code
and tests. `.gitignore` covers `.env`.

**7. Commits in this stage:** see the hand-over message; `git log --oneline stage-7-start..HEAD`.

## Acceptance findings

## Delivered
Stage 7 made the Setup form say what is docked and made every run end visibly.
- **Source.** The input mode decides the source. `MODE_SOURCES` lists the source keys each mode
  uses, and Run, the redock plan, Save Session, the box picker's prep and the summary all read
  `run_source`. A hidden upload no longer beats the Protein ID the form shows. A fourth mode,
  Mixed, combines a Protein ID or protein upload with ligand IDs and ligand uploads. A
  contradiction is refused by name.
- **Chat.** A chat message that names a source the mode does not use switches the mode and says
  so. A Load sets the mode from the Job's Parameters.
- **Form fields.** A cleared or invalid field is refused with its label (`FormError`) and never
  keeps its old value. An all-empty Docking box group is removed, so Run reports it missing.
- **Run endings.** A run ending with an empty-message exception, a `BaseException`, no result
  or an unknown status ends as failed with a reply. So does the box picker's prep.
- **Guards.** Run, Confirm redock and Save Session are refused in core while a run, save or
  delete is in progress (`blocked_reason`, `GuiSession.busy`). A failed start changes no GUI
  state.
- **View-only Load.** A Job without showable Parameters loads view only.
- **Error handling.** Only validation and I/O errors become messages; programming errors
  propagate with their traceback.

Closed R0-5, R0-6, R0-7, R0-31, R0-32, R0-36, R0-68, R0-69, R0-70 and R0-71.
