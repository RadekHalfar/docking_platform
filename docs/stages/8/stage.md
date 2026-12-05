# Stage 8 — B3: CLI gates and Session commands

Status: IN PROGRESS

Kind: **defect** · Module: M3 · Closes: R0-8, R0-33, R0-34, R0-35, R0-48, R0-88, R0-89
(`.scratch/r0-baseline/issues/03-stage-b-session-and-state-integrity.md`), and Stage 7's
`.scratch/stage7-findings/issues/01-failed-start-leaves-a-job-folder.md`

## Goal
The CLI must not save Poses under Parameters that never ran, must not leave the prompt pointing at
the wrong Job after a failure, and must not prompt forever for a file it has already rejected.

## Scope
- In: `nlp_orchestrator.py`: `_rerun_pending` clears pending changes only when the Rerun
  completes, and the CLI and the GUI share one save gate; a failed `new` Workflow leaves the
  prompt on the failed Job or on no Job, and the result propagates; an invalid
  `--protein-file`/`--ligand-*` is reported at startup with exit 1; free-text ligand answers go
  through `_is_probable_chem_comp_id` in one helper; the legacy clarification's default Docking
  box (owner, 2026-12-05: no default centre; with `--protein-file`, offer that protein's centre and
  covering box; the box-size default moves into checked-in config); `CLARIFICATION_MODE` checked
  at startup; logging configured in `main()` (the CLI's and each tool service's); stdout and
  stderr reconfigured for non-UTF-8 pipes; `compare` parsed with argparse.
- In (owner, 2026-12-05): a new Job folder that no Step ran in is removed when its start fails,
  in the CLI and in the GUI's `run_docking` (Stage 7's issue 01).
- Out: the shared Session module itself (Stage 10), so this stage shares only the save gate; the
  Intent recognition module (Stage 20); the CLI's mixed sources (`protein_id` kept next to
  `--protein-file`, Stage 7's Risks), which Stage 10 takes with the source rule.

## Exit criteria
Each named defect is reproduced first (a failing test against today's code), then fixed.

Save gate (R0-8):
- EC1. A Rerun that ends `failed` or `cancelled` (a stopped dock), or that the user declines at
  "Execute partial rerun?", leaves `session.pending_changed_params` unchanged. `state` then shows
  `Last Status: parameters_changed`, and `save results as <name>` is refused: the message names
  the pending keys, no bundle folder is written and no question is asked. Only a `completed`
  Rerun clears the pending changes. The `rerun` dispatch returns False unless the Rerun
  completed, so a command chain stops there.
- EC2. One save gate, `save_block(session, running=...)`, decides for both front ends: the CLI's
  `_handle_save_results` and the GUI's `save_block_reason`/`plan_save` call it. One shared test
  table of Session states (no Job; a run going, GUI only; pending changes; Parameters not run;
  last run `failed`, `cancelled`, or no readable `workflow_results.json`; all clear) gives the
  same allow-or-refuse and the same reason code through both front ends. The CLI now also refuses
  when the last run did not complete (new). The GUI's messages are unchanged.

Failed `new` (R0-33):
- EC3. A `new` whose run was started (`execute_workflow` returned) and ended `failed` or
  `cancelled` activates the new Job with that result, whether or not a Step completed: the prompt
  shows its job id, `save results` is refused (EC2), and the `new_workflow` dispatch returns
  False. A single-command run still exits 1.
- EC4. A `new` that fails before its run was started (clarification unresolved, ligand selection
  cancelled, or an exception before `execute_workflow` is called, such as one raised at
  "Execute this workflow?") leaves the Session on no Job (prompt `🧬 > `),
  makes the dispatch return False, and removes the Job folder it created. A following
  `set`/`rerun`/`save`/`undo` answers "No active job" and changes no Job folder: the previous
  Job's folder is byte-identical before and after. A `new` cancelled at "Execute this workflow?"
  behaves as today: it activates the new Job with status `cancelled` and returns True.
- EC5. `discard_unstarted_job(job_dir)` removes a Job folder only when every entry in it belongs
  to a Job no Step has run in: `workflow_manifest.json`, `workflow_parameters.json`,
  `draft_parameters.json`, `job.log`, lock files named `.*.lock`, and `checkpoints/` holding only
  `rev_<n>_parameters.json` files. Anything else (a `workflow_results.json`, a state checkpoint,
  `local/`, `docking_results/`, an unknown file), or a folder that does not exist, returns False
  and changes nothing. An `OSError` while removing is logged and returns False. The GUI's
  `run_docking` calls it when the start fails, so a failed GUI start leaves no folder; Stage 7's
  EC9 (the GUI state is as before) still holds.

Local files (R0-34):
- EC6. An invalid `--protein-file` (missing, or not `.pdb`/`.cif`/`.mmcif`), `--ligand-files`
  entry (missing, or not `.sdf`/`.mol`/`.mol2`/`.pdbqt`) or `--ligand-folder` (not a directory)
  makes `main()` print one message naming the flag and the path and return 1. This happens before
  any LLM client is built, before any `input()` and before any Job folder exists, in single-command
  and `--interactive` mode alike (the reproduced 21-prompt case becomes one message).

Ligand answers (R0-35):
- EC7. The ligand search-and-select code exists once (`_search_and_select_ligand_id`), and
  `_handle_search_ligand` calls it. An answer that is neither a listed index nor a plausible
  component ID (`_is_probable_chem_comp_id`) is rejected with a message that quotes it, and the
  question is asked again; an out-of-range index likewise; a blank answer cancels. Ligand names
  given during clarification go through the same resolver before the Workflow runs, so no name is
  stored as a component ID.

Default Docking box (R0-48, owner's choice):
- EC8. The legacy clarification offers no default centre. With a valid `--protein-file`
  (`.pdb`), it offers that file's centre and, for the box size, its covering box, both from
  `compute_protein_center_and_box`. Otherwise the box-size offer is `DEFAULT_BOX_SIZE` from
  `services/llm_orchestrator/workflow_definition.py`. A centre must otherwise be typed as numbers.
  `nlp_orchestrator.py` holds no Docking box default of its own (no `[10, 20, 30]` default).

Startup (R0-88):
- EC9. An unknown `CLARIFICATION_MODE` makes `main()` exit 2 with a message naming
  `CLARIFICATION_MODE` and the value, before any LLM client is built. Importing
  `nlp_orchestrator` adds no handler to the root logger and leaves its level alone; `main()`
  configures logging. Constructing an `MCPServer` configures no logging; each tool service's
  `main()` does.

Output (R0-89):
- EC10. With stdout a cp1250 pipe (`PYTHONIOENCODING=cp1250`), `compare <missing folder>` prints its
  error line (emoji replaced) and exits 1 with no `UnicodeEncodeError`. `compare --help` prints
  usage and exits 0 without reading any folder; `compare` with no folder prints usage and exits 1
  (as today).

Unchanged:
- EC11. Characterisation tests over the CLI's dispatch, rerun and save paths, and the GUI save
  gate's messages, stay green.

## Real-data example
On a real Session in the CLI: change the protein to an ID that RCSB does not have
(`set protein to 9ZZZ`), then `rerun`. The download fails, `state` shows
`Last Status: parameters_changed`, and `save results as trial` is refused, naming
`protein_id`. The same sequence in the GUI (Protein ID 9ZZZ, Run Docking, confirm the redock)
gives the same refusal. Then a single-command run,
`python3 nlp_orchestrator.py --protein-file missing.pdb "dock ATP"`, exits 1 with one line and
no prompt.

## Design
### Approach
Eight slices, each test-first and committed on its own:

1. **Shared save gate (EC2).** `services/llm_orchestrator/interactive_session.py` gains
   `save_block(session, *, running=False) -> Optional[SaveBlock]`. It checks, in today's GUI
   order: no active Job → `no_job`; `running` → `running`; `pending_changed_params` →
   `pending_changes` (with the sorted keys); `not state_manager.parameters_ran()` →
   `parameters_not_run` (with the Parameters' Revision); `workflow_results.json` in
   `state_manager.job_dir` missing, unreadable, or with a status other than `completed` →
   `last_run_not_completed` (with the status, or None). The file is read with
   `load_json_dict_or_none`, the tolerant reader both front ends already use. The GUI's
   `save_block_reason(state, output_base)` keeps its signature and texts and maps the code to
   them (`running` comes from `active_bridge_job_id(state)`). The CLI's `_handle_save_results`
   maps the code to its own texts and refuses before asking for a name. The order and the
   checks live once; each front end keeps only its wording.
2. **Rerun outcome (EC1).** `_rerun_pending` clears `pending_changed_params` only when the
   result's `status` is `completed`, and returns that. A declined or refused Rerun (None from
   `_execute_partial_rerun`) keeps them. `search_ligand`'s follow-up Rerun uses the same path.
3. **Failed `new` (EC3–EC5).** `process_workflow` ends every path in one of three states:
   completed (activate, return 0), started-but-failed (activate the new Job with its results,
   return 1), or not-started (discard the folder if one was made, `session.clear()`, return 1). The
   cancel-at-confirmation path stays as it is. `_dispatch_intent` returns
   `process_workflow(...) == 0` for `new_workflow` and for the no-Job fallback. The folder guard
   `discard_unstarted_job(job_dir) -> bool` lives in `services/llm_orchestrator/job_cleanup.py`
   (next to `delete_jobs`) and checks the folder against the fresh-Job allow-list of EC5 before
   `shutil.rmtree`. `ui/core/run_control.run_docking` calls it when `_start` returns None.
4. **Local-file flags (EC6).** `main()` checks the three flags right after parsing and before
   building the LLM client, with `WorkflowParser`'s own file rule. That rule is
   `_validate_local_file_param`; it becomes public as `validate_local_file(path, kind)`,
   and a folder check sits next to it. One message per bad flag, then return 1.
   `process_workflow` keeps the parser's check for callers other than `main()`.
5. **One ligand helper (EC7).** `_search_and_select_ligand_id` loops on its question until it
   gets a listed index, a plausible component ID, or a blank (cancel). `_handle_search_ligand`
   keeps its checkpoint and pending-key bookkeeping and calls the helper for the search and the
   choice. `process_workflow` runs `_auto_resolve_named_ligands_for_workflow` again after
   clarification (it leaves IDs alone, so a second pass only resolves names typed there).
6. **Default box (EC8).** `workflow_definition.DEFAULT_BOX_SIZE = [25.0, 30.0, 35.0]` (today's
   value). `nlp_orchestrator._docking_box_offer(parameters) -> tuple[Optional[list], list]`
   returns `(centre, size)`: the protein file's centre and covering box when `protein_file` is a
   readable PDB, else `(None, DEFAULT_BOX_SIZE)`. The legacy collector offers the centre only when
   it is not None and otherwise asks for numbers. Hybrid mode is unchanged (it never offered a
   default).
7. **Startup and logging (EC9).** `main()` checks `CLARIFICATION_MODE` from the environment
   against `hybrid`/`legacy` with `parser.error(...)` (exit 2), and `_default_clarification_mode`
   goes. `process_workflow` raises `ValueError` for an unknown mode instead of falling back to
   hybrid. `configure_cli_logging(debug)` does what import time did (`basicConfig`, the
   `VerbosityFilter` on the root handlers) and is called from `main()` before subcommand dispatch.
   `MCPServer.__init__` loses its `basicConfig`; `common/mcp_bootstrap.configure_service_logging(name)`
   keeps the same format and each `services/*/server.py::main()` calls it first.
8. **Output and `compare` (EC10).** `main()` first calls `_reconfigure_streams()`, which runs
   `reconfigure(errors="replace")` on `sys.stdout` and `sys.stderr` when they support it. `compare`
   gets its own `argparse.ArgumentParser(prog="nlp_orchestrator.py compare")` with
   `job_dirs` as `nargs="*"`, so `--help` exits 0 and an empty list keeps today's usage line and
   exit 1.

### Public interface (used by the acceptance checks)
```python
# services/llm_orchestrator/interactive_session.py (re-exported from services.llm_orchestrator)
SAVE_BLOCK_CODES = ("no_job", "running", "pending_changes", "parameters_not_run",
                    "last_run_not_completed")
@dataclass(frozen=True)
class SaveBlock:
    code: str                          # one of SAVE_BLOCK_CODES
    changed: tuple[str, ...] = ()      # pending_changes: the sorted pending keys
    revision: Optional[int] = None     # parameters_not_run: the Parameters' Revision
    status: Optional[str] = None       # last_run_not_completed: the status on disk, or None
def save_block(session: InteractiveSession, *, running: bool = False) -> Optional[SaveBlock]

# services/llm_orchestrator/job_cleanup.py (re-exported)
def discard_unstarted_job(job_dir: Path) -> bool   # True = removed; see EC5 for the allow-list

# services/llm_orchestrator/workflow_definition.py
DEFAULT_BOX_SIZE: list[float]                      # [25.0, 30.0, 35.0]

# services/llm_orchestrator/workflow_parser.py
def validate_local_file(path, kind: str) -> Optional[str]   # kind "protein" | "ligand";
                                                   # None, "missing" or "invalid" (today's rule)
def validate_local_folder(path) -> Optional[str]   # None, "missing" or "invalid"

# common/mcp_bootstrap.py
def configure_service_logging(name: str) -> None   # the format MCPServer used: "[<name>] ..."

# ui/core/save_results.py — unchanged signatures and messages
def save_block_reason(state, output_base: Path) -> Optional[str]   # now built on save_block
def plan_save(state, output_base, name, scope, *, overwrite=False)

# ui/core/run_control.py — unchanged signature
def run_docking(state, output_base, bridge_factory) -> Outcome     # a failed start also
                                                   # removes the new Job folder (EC5)

# nlp_orchestrator.py
def main() -> int                    # exit 2: unknown CLARIFICATION_MODE (message names it)
                                     # exit 1: an invalid --protein-file/--ligand-files/
                                     #         --ligand-folder, before any LLM client or input()
def process_workflow(...) -> int     # 0 completed or cancelled at confirmation; 1 otherwise.
                                     # With a session: activates the new Job if its run
                                     # started, else clears the session and discards the folder
def _dispatch_intent(...) -> bool    # new_workflow / no-Job fallback: process_workflow(...) == 0;
                                     # rerun_steps: the Rerun completed
def _rerun_pending(session, orchestrator, extra=None) -> bool   # True only on "completed";
                                     # clears pending_changed_params only then
def _handle_save_results(intent_result, session) -> bool        # refuses via save_block, before
                                     # any input(); message starts "❌ Cannot save:"
def _search_and_select_ligand_id(orchestrator, query_name) -> Optional[str]   # the one helper
def _docking_box_offer(parameters: dict) -> tuple[Optional[list], list]
def configure_cli_logging(debug: bool = False) -> None
# `compare`: `nlp_orchestrator.py compare [-h] [JOB_DIR ...]`
```
The CLI's texts for the codes: `no_job` "No active job state manager — cannot save results."
(today's); `pending_changes` and `parameters_not_run` today's two messages;
`last_run_not_completed` "❌ Cannot save: the last run did not complete (status: <status or
'no results'>)." followed by "   Run 'rerun' first." `running` cannot happen in the CLI, which
runs in the foreground.

### Slices, ports and adapters touched (A4 category for each dependency)
- M3 front ends: `nlp_orchestrator.py` (the CLI adapter) and `ui/core` (`save_results`,
  `run_control`). M2: `services/llm_orchestrator` gains the gate and the folder guard. M1: the
  four `server.py` entry points and `common/mcp_bootstrap` (logging only).
- No port changes. `WorkflowStateManager` and the Job folder run on a temp directory (a local
  stand-in, used directly). The orchestrator is replaced in CLI tests by an in-process fake whose
  `execute_workflow` returns a chosen status and writes `workflow_results.json` as the real one
  does. The LLM is the existing `llm_client` Mock fixture; EC6 and EC9 need none. RCSB search
  (`call_mcp_tool`) is faked as today.
- Import direction: `ui.core` → `services.llm_orchestrator` (allowed by `system-layers`). The CLI
  is top-level, so its imports are checked by hand (CLAUDE.md); it adds only
  `services.llm_orchestrator` names.

### Level check (does this stage fire an A0 trigger?)
No. No new inbound adapter, docking engine or use-case family. The shared gate is a
function both existing front ends call. Stage 10 still owns the Session module.

### Data shapes and contract changes
- No interchange contract changes. The Job folder keeps its shape. The only new effect is that a
  folder no Step ran in is removed when its start fails, and such a folder was never listed
  (no `workflow_results.json`). The saved bundle and the tool contracts are untouched.
- `SaveBlock` is in-process only and never persisted.

### Files
- Changed: `nlp_orchestrator.py`, `services/llm_orchestrator/interactive_session.py`,
  `services/llm_orchestrator/job_cleanup.py`, `services/llm_orchestrator/workflow_definition.py`,
  `services/llm_orchestrator/workflow_parser.py`, `services/llm_orchestrator/__init__.py`
  (re-exports), `ui/core/save_results.py`, `ui/core/run_control.py`, `common/mcp_base.py`,
  `common/mcp_bootstrap.py`, `services/{rcsb_downloader,ligand_preparer,protein_preparer,moldina_runner}/server.py`
- Tests (unit, mine): `tests/test_nlp_orchestrator.py`, `tests/test_session_intents.py`,
  `tests/test_save_bundle.py` or a new `tests/test_save_gate.py`, `tests/test_job_cleanup.py`,
  `tests/test_ui_core_run_control.py`, `tests/test_ui_core_save_results.py`,
  `tests/test_mcp_base.py`, `tests/test_mcp_bootstrap.py`
- Docs: `docs/LLM_ORCHESTRATION.md` (clarification defaults, `CLARIFICATION_MODE` refusal),
  `docs/VERBOSITY_LEVELS.md` (where logging is configured), `GLOSSARY.md` gains **Save gate**;
  the R0 and Stage 7 issue files' `Status:` lines at close.

### Test seams (unit, contract/integration, live, evals)
- **CLI functions with a fake orchestrator, a temp Job folder and patched `input()`** (host tier).
  Catches the pending rule, the dispatch return values, the save refusals, the failed-`new` states,
  the ligand helper and the box offer. Misses a real orchestrator run and the real terminal.
- **`main()` in-process with `sys.argv`, the environment and `capsys`** (host tier). Catches
  EC6 and EC9 (no LLM client built: `create_llm_client` patched to fail if called), `compare
  --help`, and import-time logging (a fresh `importlib` import under a clean root logger). Misses
  a real pipe.
- **`python3 nlp_orchestrator.py compare ...` in a subprocess with `PYTHONIOENCODING=cp1250`**
  (host tier; no socket, no Docker). Catches EC10 on a real encoder. Misses a Windows console
  (only a pipe is in scope).
- **One shared Session-state table run through `save_block`, the CLI's `_handle_save_results` and
  the GUI's `plan_save`** (host tier: `ui/core` imports no NiceGUI). Catches drift between the two
  gates. Misses the GUI widgets, which only show `save_block_reason`'s text.
- **`discard_unstarted_job` on built folders** (host tier). Catches every allow-list entry and every
  refusal. Misses a permission error on the shared volume (simulated with a patched `rmtree`).
- **Real-data run at close** in a throwaway stack's `script-runner` (local Ollama `gemma3:4b`, LLM
  environment overridden as `harness_script_runner_inherits_paid_llm` requires) and the GUI by
  headless browser. Catches the whole path. Misses nothing the owner's check would see.
- No contract or eval tier: no port and no prompt changes.

### Dependencies added (with reasons)
None.

### Risks and open questions
- **Existing tests that pin a named defect.** For example `test_collect_missing_parameters_manual_defaults`
  accepts the `[10, 20, 30]` default, and some dispatch tests may expect True after a failed
  `new` or Rerun. Each is changed in the slice that fixes its defect, named in the commit message
  and listed in the close report. Approving this design approves those changes and nothing wider
  (G2).
- **Deleting in an error path.** `discard_unstarted_job` is the only new delete. Its allow-list
  is what keeps it safe: a folder with anything a Step writes is refused. The guard is tested
  entry by entry, and mutation testing at close covers it.
- **A CLI run stopped with Ctrl+C** ends the session (today's behaviour: the loop treats
  `KeyboardInterrupt` as goodbye). The CLI has no Stop command, so EC1's `cancelled` case is a
  dock stopped from the GUI or the stop file. Not changed here.
- **The GUI now reads `workflow_results.json` from `state_manager.job_dir`** instead of
  `output_base / job_id`. Both name the same folder for every Session the GUI creates or loads.
  The characterisation of the GUI gate's messages guards it.
- **Mixed sources from the CLI** (Stage 7's Risks) stay: `--protein-file` still leaves an
  LLM-parsed `protein_id` in the Parameters, so such Jobs load view only in the GUI. Stage 10
  takes it with the source rule.
- Open questions: none. The owner chose the box rule and the folder removal (2026-12-05).

Design approved 2026-12-05 (owner, no requested changes).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/8/`
- Characterisation: needed. `tests/characterization/8/` covers the CLI's intent dispatch, rerun
  and save paths on temp Jobs, and the GUI save gate's messages, excluding the named defects
- Port contract suite: not needed (no new port)
- Eval set: not needed (no prompt, ranking or agent behaviour changes)

## Close report

## Acceptance findings

## Delivered
