# Stage 6b — B1b: orchestrator inputs, config bounds and tolerant readers

Status: IN PROGRESS

Kind: **defect** · Module: M2 · Closes: R0-22, R0-53, R0-55, R0-60, R0-63, R0-65, R0-67
(`.scratch/r0-baseline/issues/03-stage-b-session-and-state-integrity.md`)

## Goal
Inputs cannot overwrite each other on the way in, bad configuration fails at startup instead of per
call, and one damaged file cannot take out a whole listing.

## Scope
- In: `services/llm_orchestrator/orchestrator` — local inputs and RCSB downloads no longer sharing
  `downloads/`, a full collision check, and a missing `protein_path` failing at the first Step
  instead of Step 3; `common/config` range checks for `MAX_JOB_RUNTIME_SECONDS` and
  `MCP_SERVER_THREADS` (validated at startup, not parsed at import with a bare `ValueError`);
  `common/job_log.append_job_log` using `ensure_shared_directory`; `PARAM_INVALIDATION_MAP`
  completeness for `add_hydrogens`, `remove_waters`, `generate_3d`, `optimize`, `formats`; the
  `except Exception: pass` around `docking_box.json` and the unguarded `rename` inside an `OSError`
  handler; utf-8 and `.get` in `job_comparator`, `job_history.rename_job` and
  `prepare_affinity_data`; settings honouring `key in saved` so a cleared value can override env;
  the orchestrator surfacing the preparers' outcome (R1-4, owner 2026-12-03): a step `status`
  other than `ok`, each `errors` entry (a refused ligand is named, not only counted) and a
  receptor's `fallback_reason` reach both front ends instead of a plain "prepared successfully",
  through one interpreter of a step's outcome next to `skipped_ligand_notes` (deepening
  candidate R1-A-3, which also moves the duplicated `ok`/`partial`/`failed` rule to one place).
  R2 adds two findings to that interpreter:
  - R2-28: the dock step's `status: "partial"` and `failed_ligands`, and the download's
    `name_resolutions`, reach the user too.
  - R2-30: moldina-runner is a third producer of the rule, and `tools/redocking_run.py` a
    consumer reading it three ways.
- Out: `file_io` and the Revision allocation (Stage 6); GUI guards (Stage 7); CLI gates (Stage 8).

## Exit criteria
Each reproduced first (a failing test against today's code), then fixed.

Inputs (R0-22):
- EC1. A local `ATP.sdf` and a downloaded ATP both reach the dock distinctly: the downloaded one
  keeps the ligand id `ATP`, the local one is docked as `ATP__2`, and the Step's message names the
  rename. Two local ligands from different folders sharing a stem (`a/x.sdf`, `b/x.mol2`) are
  handled the same way instead of one being refused at preparation. Stems are compared
  case-insensitively (`ATP.sdf` and `atp.sdf` clash), because the shared volume can sit on a
  case-insensitive filesystem (Docker Desktop on Windows).
- EC2. A protein and a ligand sharing a basename or a stem (`ATP.pdb` as protein, `ATP.sdf` or
  `ATP.pdb` as ligand) no longer collide: neither input copy nor prepared PDBQT overwrites the
  other, and the dock receives the ligand's own prepared file.
- EC3. A Workflow with neither `protein_id` nor `protein_file`, or a download that returns no
  `protein_path`, fails at `get_input_files` with a message naming `protein_id`/`protein_file`;
  no checkpoint for that Step is written, and no later Step runs.

Configuration (R0-53):
- EC4. `MAX_JOB_RUNTIME_SECONDS=0`, a non-numeric `MCP_SERVER_THREADS`, and any value of
  `MAX_JOB_RUNTIME_SECONDS`, `MCP_SERVER_THREADS`, `MCP_HEALTH_RESERVE_THREADS` or one of the
  four port variables (`RCSB_DOWNLOADER_PORT`, `LIGAND_PREPARER_PORT`, `PROTEIN_PREPARER_PORT`,
  `MOLDINA_RUNNER_PORT`, all read by `load_server_settings`) that is not an integer inside its
  bounds make `MCPServer` construction raise
  `ConfigError` naming the variable and the value; importing `common.mcp_base` with a bad value
  raises nothing. Valid values behave as today.

Job log (R0-55):
- EC5. `append_job_log` into a Job folder that does not exist yet creates it through
  `ensure_shared_directory`: under umask 022 the folder's mode is 0o777 (asserted on the
  permission bits, on Linux).

Rerun completeness (R0-60):
- EC6. Every key of `DEFAULT_PARAMETERS` and `CORE_PARAMS` is in `PARAM_INVALIDATION_MAP` or in
  `PARAM_INVALIDATION_EXEMPT`, checked by a test over the defaults; changing `add_hydrogens`,
  `remove_waters`, `generate_3d`, `optimize` or `formats` plans the Steps that read it and all
  downstream Steps.

Tolerant readers (R0-63, R0-65):
- EC7. A results file that is not valid JSON, `"results": null`, a dock entry without
  `ligand_id`, and a non-numeric `best_affinity` no longer break the Sessions listing, the
  Comparison or the affinity chart. The listing shows a damaged Session among the failed ones,
  marked `damaged` with the reason; the Comparison leaves out what it cannot read and lists each
  omission in `warnings`, which both front ends show; the chart skips the entry. Every skip is
  logged at WARNING.
- EC8. `rename_job` reads as UTF-8 and raises `JsonFileError` (naming the file) for a damaged
  results file, instead of a bare `JSONDecodeError`.
- EC9. Saving a bundle with a damaged `docking_box.json` on disk still saves, with the box from the
  Parameters and `source: parameters_snapshot`, and logs the read error; a failed restore of the
  replaced bundle inside the `OSError` handler is logged and reported in the save's `error`
  instead of escaping.

Settings (R0-67):
- EC10. A saved empty `base_url` or `model` overrides the env value; a saved non-string value is
  ignored. `provider` and `endpoint` keep falling back when the saved value is empty.

Step outcomes (R1-4, R1-A-3, R2-28, R2-30):
- EC11. A Step whose result is not `ok` does not print a "✅ … successfully" line. Its message says
  `partial` and names each problem: a refused ligand by name and reason, a receptor's
  `fallback_reason`, each dock `failed_ligands` entry, each download `failed_ligands` entry and
  each `name_resolutions` entry, and each pose-conversion error. A `partial` result that names
  nothing still gets one line saying so. When the run has any note, the orchestrator's own end
  line reads `WORKFLOW COMPLETED WITH WARNINGS` instead of `WORKFLOW COMPLETED SUCCESSFULLY`.
- EC12. The same notes reach both front ends after the run: the GUI's outcome message and Results
  view, and both CLI post-run summaries (`process_workflow`'s and the partial-rerun summary in
  `_execute_partial_rerun`), all read through one function (`outcome_notes`). A run with
  notes ends "completed with warnings" in both front ends; the stored `status` stays `completed`.
- EC13. The `ok`/`partial`/`failed` rule exists once, in `common/batch_status.py`: ligand
  preparation, pose conversion, receptor preparation and docking derive their `status` from it
  (same values as today for the same inputs), and `tools/redocking_run.py` tests usability through
  it. No `"partial"` string literal remains in `services/` or `tools/` outside the
  interpreter's message text.
- EC14. The import-linter exception `ui_nice.results_tab -> services.llm_orchestrator.orchestrator`
  is deleted; the GUI reaches the notes through `ui/core/results_view`.

Throughout:
- EC15. Each catch this stage narrows logs what it swallows; no new `except Exception` appears.
- EC16. Characterisation tests over input copying, `config`, `job_comparator`, `job_history`,
  `load_settings` and the four status producers stay green, apart from the defects named above.

## Real-data example
A real Workflow mixing a local `ATP.sdf` with a downloaded ATP and a protein named `ATP.pdb`: all
three arrive distinctly and the run docks both ligands (`ATP`, `ATP__2`). Then a hand-damaged
results file in one of the owner's Sessions: the Sessions list still renders, with that one
Session among the failed ones, marked damaged. Then a Workflow whose ligand list includes a salt
the ligand preparer refuses: both front ends name it.

## Design
### Approach
Five independent fixes and one deepening, in this slice order (each test-first, one commit each):

1. **Inputs (EC1–EC3).** Step 1 gets separate folders: RCSB downloads stay in `downloads/`;
   local files go to `local/protein/` and `local/ligands/`. One allocator,
   `allocate_ligand_inputs`, decides every ligand's destination before anything is copied: the
   downloaded ligands claim their stems first (they are the ids the user typed), then local files
   in order; a stem already claimed (compared case-insensitively) by a *different* source gets
  `__2`, `__3`, … — the same
   `__<n>` convention the receptor preparer already uses (`services/protein_preparer/naming.py`).
   The same resolved source listed twice still maps to one destination, as today. Each rename
   becomes a note on the Step result (`input_renames`). Receptor preparation writes to
   `prepared/receptor/`, so its PDBQT and PDB can no longer replace a ligand's `prepared/<stem>.pdbqt`
   (verified: today `prepare_proteins` only disambiguates inside its own batch, so a protein
   `ATP.pdb` prepared after a ligand `ATP.sdf` overwrites the ligand's PDBQT in the shared
   `prepared/`). After the download/copy, a missing protein path raises before the checkpoint;
   when neither `protein_id` nor `protein_file` is set the download is not even called.
   This keeps the Stage 4 decision intact ("duplicate ligand stems are refused, not suffixed",
   by moldina-runner and the ligand preparer): the Workflow is now what guarantees it never sends
   duplicates.
2. **Config (EC4).** `common/config.py` gains `load_server_settings()`, which reads and
   range-checks every server variable at once; `MCPServer.__init__` calls it first, so a bad value
   stops the service at startup. The module-level `MCP_SERVER_THREADS`/`WAITRESS_THREADS`
   constants in `common/mcp_base.py` go (they parsed at import with a bare `ValueError`); the
   executor and waitress are sized from `self.settings`. Bounds live in `config.py`:
   runtime 1–604800 s (a week; a much larger value overflows the thread wait), tool threads
   1–256, health reserve 1–64, ports 1–65535.
3. **Small fixes (EC5, EC6, EC10).** `append_job_log` calls `ensure_shared_directory(job_dir)`
   instead of `mkdir`. `PARAM_INVALIDATION_MAP` gains `add_hydrogens` →
   {prepare_ligands, prepare_protein, dock, visualize}, `remove_waters` → {prepare_protein, dock,
   visualize}, `generate_3d` and `optimize` → {prepare_ligands, dock, visualize}, `formats` →
   all five Steps; `PARAM_INVALIDATION_EXEMPT` is a new, empty frozenset that a future key with no
   Step effect must be added to deliberately. `load_settings` applies a saved `model`/`base_url`
   when `key in saved` and the value is a `str`; `provider`/`endpoint` keep the non-empty rule
   (an empty provider or endpoint has no meaning).
4. **Tolerant readers (EC7–EC9).** `ui/job_history._listing_entry` uses `load_json_dict` and
   turns a `JsonFileError` into a failed-list entry with `damaged: True` and `first_error`
   "Results file is damaged: <reason>"; every nested read checks the type (`results`, `dock`,
   `errors` may be `null` or the wrong type). `rename_job` uses `load_json_dict` (UTF-8, typed
   error). `job_comparator` reads through `load_json_dict`, skips a job it cannot read and a dock
   entry that is not a dict or has no string `ligand_id`, and returns the omissions in a new
   `warnings` list; `compare_jobs` raises only when *no* job could be read. `prepare_affinity_data`
   skips entries without a string `ligand_id` or a real number `best_affinity`. In
   `interactive_session`, the `docking_box.json` read uses `load_json_dict` and catches
   `JsonFileError` with a warning; the restore `rename` in the `OSError` handler gets its own
   `try`/`except OSError` that logs and appends to the returned `error`.
5. **Step outcomes (EC11–EC14), deepening R1-A-3.**
   - `common/batch_status.py` holds the rule: `ok` when every item was delivered by a trusted
     method and nothing failed; `failed` when nothing was delivered or nothing was asked;
     otherwise `partial`. Each producer passes its own "trusted" predicate — ligand preparer
     (`meeko`, `provided`), receptor preparer (Meeko `Polymer`), pose conversion and docking
     (everything delivered is trusted). The existing `batch_status`/`pose_status` names in
     `services/ligand_preparer/status.py` and `services/protein_preparer` stay as one-line
     delegations that supply the service's trusted predicate, so their unit tests
     (`tests/test_ligand_preparer_status.py`, `tests/test_protein_preparer_status.py`) run
     unchanged. Docking keeps its
     `stopped` status and its all-failed `RuntimeError`, deciding `ok`/`partial` through the rule.
   - `services/llm_orchestrator/step_outcome.py` is the one interpreter of a Step's result:
     `interpret_step(step, result) -> StepOutcome` (status and named notes) and
     `outcome_notes(results) -> list[str]` over a whole `workflow_results` dict, in Workflow
     order. It reads only result fields (`status`, `errors`, `fallback_reason` per entry,
     `failed_ligands`, `name_resolutions`, `input_renames`); it does not re-decide `partial`.
   - The orchestrator prints each Step's message from its `StepOutcome` (✅ only when `ok`,
     ⚠️ with the notes otherwise). The front ends replace `skipped_ligand_notes` with
     `outcome_notes`: `ui/core/run_control` (outcome message), `ui/core/results_view`
     (new `outcome_notes(result)` re-export, which lets `ui_nice/results_tab` drop its direct
     orchestrator import and the ratchet exception), and `nlp_orchestrator` (post-run summary).
     `skipped_ligand_notes` is removed; its unit tests in `tests/test_orchestrator_integration.py`
     move to `outcome_notes`.
   - `tools/redocking_run.py` uses `is_usable(status)` for the download and preparation results and
     `status == OK` (the constant) for docking, where it deliberately wants every ligand.

### Public interface (used by the acceptance checks)
```python
# common/batch_status.py  (new)
OK = "ok"; PARTIAL = "partial"; FAILED = "failed"
def batch_status(delivered: Sequence[Mapping[str, Any]], errors: Sequence[Any],
                 total: int | None = None,
                 trusted: Callable[[Mapping[str, Any]], bool] | None = None) -> str
    # total=None: no request size (pose conversion); trusted=None: every delivered item is trusted
def is_usable(status: object) -> bool          # True for OK and PARTIAL only

# common/config.py
class ConfigError(ValueError):                 # str(e) == "<VAR>=<value!r>: <reason>"
    variable: str; value: str | None; reason: str
@dataclass(frozen=True)
class ServerSettings:
    tool_runtime_seconds: int; tool_threads: int; health_reserve_threads: int
    @property
    def waitress_threads(self) -> int          # tool_threads + health_reserve_threads
def load_server_settings(environ: Mapping[str, str] | None = None) -> ServerSettings
MAX_TOOL_RUNTIME_BOUNDS = (1, 604800); MCP_SERVER_THREADS_ENV = "MCP_SERVER_THREADS"
MCP_SERVER_THREADS_DEFAULT = 8; MCP_SERVER_THREADS_BOUNDS = (1, 256)
MCP_HEALTH_RESERVE_THREADS_ENV = "MCP_HEALTH_RESERVE_THREADS"
MCP_HEALTH_RESERVE_THREADS_DEFAULT = 4; MCP_HEALTH_RESERVE_THREADS_BOUNDS = (1, 64)
PORT_BOUNDS = (1, 65535)
get_max_tool_runtime_seconds() -> int; get_service_port(name) -> int   # now raise ConfigError

# common/mcp_base.py
MCPServer(name, host, port, ...)               # raises ConfigError before building Flask
MCPServer.settings: ServerSettings             # module constants MCP_SERVER_THREADS,
                                               # MCP_HEALTH_RESERVE_THREADS, WAITRESS_THREADS removed

# services/llm_orchestrator/orchestrator.py
@dataclass(frozen=True)
class LigandAllocation:
    source: str            # local path, or the container path the downloader returned
    destination: Path      # where the copy goes (== source for a download)
    ligand_id: str         # the stem the ligand will be docked as
    renamed_from: str | None   # the original stem when it was disambiguated
def allocate_ligand_inputs(downloaded: Sequence[str], local: Sequence[str],
                           dest_dir: Path) -> list[LigandAllocation]
WorkflowOrchestrator._copy_local_input(source_path, dest_dir) -> str          # unchanged
WorkflowOrchestrator._copy_local_inputs(source_paths, dest_dir) -> list[str]  # unchanged
                                               # signature; no longer raises on a stem clash
# Job folder: downloads/ (RCSB only), local/protein/, local/ligands/, prepared/ (ligands),
# prepared/receptor/ (receptor PDBQT + PDB)
# get_input_files result gains "input_renames": [{"source", "ligand_id", "renamed_from"}]

# services/llm_orchestrator/step_outcome.py  (new)
@dataclass(frozen=True)
class StepOutcome:
    step: str; status: str; notes: tuple[str, ...]
    @property
    def ok(self) -> bool                       # status == "ok" (or "skipped") and no notes
def interpret_step(step: str, result: Mapping[str, Any] | None) -> StepOutcome
def outcome_notes(results: Mapping[str, Any] | None) -> list[str]
    # "<Step label>: <note>" lines, Workflow order; [] for None or no notes

# services/llm_orchestrator/workflow_definition.py
PARAM_INVALIDATION_EXEMPT: FrozenSet[str]      # new, empty

# services/llm_orchestrator/job_comparator.py
compare_jobs(job_dirs) -> {..., "warnings": list[str]}   # new key; raises ValueError only
                                                          # when no job_dir is readable

# ui/job_history.py
list_completed_and_failed_jobs(output_base)    # a damaged file -> failed entry with
                                               # "damaged": True, "first_error": "Results file is damaged: ..."
rename_job(job_dir, new_name)                  # raises JsonFileError / FileNotFoundError

# ui/results.py
prepare_affinity_data(dock_results) -> list[tuple[str, float]] | None   # skips malformed

# ui/settings.py
load_settings() -> dict                        # saved "" for model/base_url wins over env

# ui/core/results_view.py
outcome_notes(result: dict) -> list[str]       # re-export for the GUI
```
Messages (substrings the checks may rely on): a Step that is not ok prints `⚠️` and the word
`partial` (or `failed`); a rename note contains `ATP` and `ATP__2`; the run's end line reads
`completed with warnings` when `outcome_notes` is non-empty; the missing-protein error contains
`protein_id` and `protein_file`.

### Slices, ports and adapters touched (A4 category for each dependency)
- M2 orchestrator (`orchestrator.py`, new `step_outcome.py`, `workflow_definition.py`,
  `job_comparator.py`, `interactive_session.py`); M3 front-end core (`ui/core/run_control.py`,
  `ui/core/results_view.py`, `ui/job_history.py`, `ui/results.py`, `ui/settings.py`) and the
  adapters `ui_nice/results_tab.py`, `ui_nice/sessions_tab.py` (shows `warnings`),
  `nlp_orchestrator.py`; M1 services (`ligand_preparer/status.py`, `protein_preparer`,
  `moldina_runner`) only to call the shared rule; `common/` (`config`, `mcp_base`, `job_log`,
  new `batch_status`); `tools/redocking_run.py`.
- Dependencies: the tool services are remote but owned — the tool-call port is Stage 13, so here
  the orchestrator's `call_mcp_tool` stays the test seam it already is. The filesystem is
  local-substitutable (temp dirs). Everything new is in-process: no port.
- `nlp_orchestrator.py` is outside import-linter: its new import (`outcome_notes` from
  `services.llm_orchestrator.step_outcome`) is checked by hand at close.

### Level check (does this stage fire an A0 trigger?)
No. No new deployable part, external system, inbound adapter or use-case family; L3 stands.

### Data shapes and contract changes
- No tool result schema changes: the producers return the same `status` values for the same
  inputs (EC13 holds them to it). No compatibility review needed.
- Job folder: new subfolders `local/protein/`, `local/ligands/`, `prepared/receptor/`, and an
  additive `input_renames` key in the `get_input_files` step result. No reader derives these paths
  (checked: every reader takes them from the step results), and the Part 2 job-folder contract
  lists none of them, so this is additive. Stage 14 writes them into `docs/contracts/job-folder.md`.
- `compare_jobs` (in-process API, not an interchange contract) gains `warnings`.
- `list_completed_and_failed_jobs` failed entries may carry `damaged: True`.
- `_RESERVED_NAMES` for bundle names gains `local`.

### Files
- New: `common/batch_status.py`, `services/llm_orchestrator/step_outcome.py`.
- Changed: `common/config.py`, `common/mcp_base.py`, `common/job_log.py`,
  `services/llm_orchestrator/{orchestrator,workflow_definition,job_comparator,interactive_session}.py`,
  `services/ligand_preparer/status.py`, `services/protein_preparer/__init__.py`,
  `services/moldina_runner/__init__.py`, `ui/{job_history,results,settings}.py`,
  `ui/core/{run_control,results_view}.py`, `ui_nice/{results_tab,sessions_tab}.py`,
  `nlp_orchestrator.py`, `tools/redocking_run.py`, `.importlinter` (one exception deleted),
  `GLOSSARY.md` (**Step outcome**, and *Partial* now covering docking and pose conversion),
  `docs/architecture.md` (the two new modules), `.env.example` (bounds of the three variables),
  `docs/contracts/moldina-runner.md` only if its status wording needs the shared rule named.
- Unit tests changed with the code: `tests/test_mcp_base.py` (it monkeypatches the removed module
  constants; it moves to `MCPServer.settings`), `tests/test_orchestrator_integration.py`
  (`skipped_ligand_notes` → `outcome_notes`), `tests/test_batch_docking.py` (asserts the old
  `downloads/` destination of local files, and
  `test_ligand_folder_same_basename_in_different_subdirs_raises` pins the refusal EC1 removes),
  `tests/test_ui_core_run_control.py`, `tests/test_nicegui_results.py` (the
  `results-skipped-ligand` marker and text) and `tests/test_nlp_orchestrator.py` (the "Not docked"
  summary text): each asserts a message EC11/EC12 change.
- CI and docs: `tests/acceptance/6b/test_stage6b_gui.py` joins the CI `gui-tier` job list and the
  GUI-tier command in `CLAUDE.md`.

### Test seams (unit, contract/integration, live, evals)
Host tier unless stated.
- `allocate_ligand_inputs` (pure, paths only): catches every stem/basename clash and the order
  rule; misses the real copy and the real services' own naming.
- `WorkflowOrchestrator.execute_workflow` with `call_mcp_tool` replaced by a fake recording its
  arguments and returning canned tool results (the pattern in `tests/test_batch_docking.py`):
  catches where files are copied, what paths reach each tool, the missing-protein failure and its
  absent checkpoint, the Step messages through `on_message`, and the stored results. Misses: what
  the real preparers write (covered by EC2's real-data run and the existing chemistry tier).
- `interpret_step` / `outcome_notes` (pure over result dicts): catches every note kind and the
  "partial with nothing named" case. Misses: a field a real service emits under another name —
  the fixtures come from `tests/fixtures/contracts/` examples where they exist.
- `common.batch_status` and the four producers' status functions (pure): catches a changed status
  for any existing input shape.
- `load_server_settings(environ=...)` and `MCPServer(...)` with a patched environment (Flask is on
  the host; no socket is opened before `run()`): catches each bound and the variable naming.
- `append_job_log` under `os.umask(0o022)` in a temp dir: the permission bits are only meaningful on
  Linux (CI `test` job on Linux, or the base image); on Windows the check skips.
- `ui/job_history`, `job_comparator`, `prepare_affinity_data`, `load_settings`,
  `_write_bundle_contents`/`save_results_bundle` against temp files with hand-damaged content and
  a monkeypatched `Path.rename` for the failed restore; `caplog` for the WARNING lines.
- GUI tier (NiceGUI `User` harness, `mcp-docking-ui`): the Results view shows each outcome note and
  the Sessions tab shows a damaged Session in the failed list and the Comparison `warnings`.
- CLI: `nlp_orchestrator`'s post-run summary function with a canned results dict (host).
- Import contract: `lint-imports` in a throwaway container (EC14).
- Live: the real-data example at acceptance, on the owner's stack. No eval set (no prompt or
  ranking changes).

### Dependencies added (with reasons)
None.

### Risks and open questions
- **A renamed ligand id (`ATP__2`) is a new id.** A Comparison across Sessions puts it on its own
  row. Accepted: it appears only where a ligand was silently lost before. Decided by the agent
  (no owner fork: EC1 requires both to dock, and Stage 4 fixed that services refuse rather than
  suffix, so the Workflow must disambiguate; `__<n>` matches the receptor preparer).
- **Old Sessions keep their old paths.** A Rerun of only `dock` in a Session prepared before this
  stage uses the checkpointed `prepared/<x>.pdbqt` paths, which still exist; a Rerun of
  `prepare_protein` writes into `prepared/receptor/` and leaves the old receptor file unused.
- **A degraded ligand without `fallback_reason`.** The interpreter names problems only from what the
  result says; for a `partial` result naming nothing it adds one generic line, so the user is still
  told. Each producer's fallback path sets `fallback_reason` today (checked for both preparers).
- **`name_resolutions` is always empty in orchestrator runs**: the orchestrator calls
  `download_structures` with `enable_name_resolution: False` (`orchestrator.py`, Step 1). The
  interpreter handles the field anyway (R2-28), so a later change that turns resolution on is
  already covered.
- **A damaged Session can be listed but not loaded.** Loading it still goes through
  `ui/core/sessions`, whose guards are Stage 7's; this stage only stops the listing from breaking.
- **Config at startup is still read in `MCPServer.__init__`, not injected.** Stage 13 moves it to
  the composition roots; `load_server_settings` is the seam it will use.
- Open questions: none.

Design approved 2026-12-05 (by /approve-stage; no owner notes).
Acceptance amended 2026-12-05: the map-wide rerun closure check (A22) exempts the sibling preparer below `get_input_files`, keeping the minimal `protein_id` and ligand-input plans (owner decision during the build).
Design re-approved 2026-12-05 after the amendment (by /approve-stage; no owner notes).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/6b/`
- Characterisation: needed — `tests/characterization/6b/` over `orchestrator._copy_local_inputs`
  (behaviour without a clash), `config` (valid values), `job_comparator.compare_jobs` and
  `ui/job_history` (well-formed files), `ui/settings.load_settings` (non-empty saved values), and
  the status the ligand preparer, pose conversion, receptor preparer and docking report for
  today's input shapes; excluding the named defects
- Port contract suite: not needed (no new port)
- Eval set: not needed (no prompt, ranking or agent behaviour changes)

## Close report

Build notes (kept until close):
- 2026-12-05, owner decision: `tests/acceptance/6b/test_stage6b_small_fixes.py::test_every_mapped_parameter_invalidates_a_downstream_closed_set`
  asks for downstream closure over the whole map, which contradicts the deliberate minimal plans of
  `protein_id` (no `prepare_ligands`) and `ligand_ids`/`ligand_files`/`ligand_folder` (no
  `prepare_protein`) pinned in `tests/test_rerun_planner.py`. The owner chose to amend the check
  (`/amend-acceptance 6b`: closure for the five new keys, or the input Step's sibling preparer
  exempt), keeping today's minimal plans. Done 2026-12-05: the sibling preparer is exempt.
- 2026-12-05, owner decision: Stage 6's frozen
  `tests/acceptance/6/test_stage6_tolerant_readers.py::test_the_session_listing_skips_a_corrupt_results_file_and_warns` (renamed `…_never_lists_a_corrupt_results_file_as_completed_and_warns`)
  asserts a corrupt results file is left out of the listing (`failed == []`), which contradicts
  EC7 (listed among the failed, marked damaged). The owner chose EC7: `/amend-acceptance 6` lets
  that check accept the damaged entry (still warned, still not completed). Done 2026-12-05.
- 2026-12-05, owner decision: Stage 1's frozen
  `tests/acceptance/1/test_stage1_ratchet_and_lint.py::test_ratchet_on_this_repository_counts_seven_importlinter_ignores` (renamed `…_counts_at_most_seven_importlinter_ignores`)
  pins exactly 7 import-linter exceptions; EC14 deletes one (6 now). The owner chose
  `/amend-acceptance 1` to make it "at most 7", matching Q6's "can only shrink". Done 2026-12-05.

## Acceptance findings

## Delivered
