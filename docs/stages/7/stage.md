# Stage 7 — B2: GUI form and run guards

Status: IN PROGRESS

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

Design approved 2026-12-05 (owner, no requested changes).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/7/`
- Characterisation: needed — `tests/characterization/7/` over `ui/core` form, run control, uploads
  and sessions, excluding the named defects
- Port contract suite: not needed (no port changes)
- Eval set: not needed (no prompt, ranking or agent behaviour changes)

## Close report

## Acceptance findings

## Delivered
