# Stage 8 — B3: CLI gates and Session commands

Status: DONE (2026-12-06)
Acceptance amended 2026-12-24: a six-character answer replaces `HEME5` as the rejected component id and `A1I98` is pinned as accepted, through the shared `is_probable_component_id` rather than the CLI's own helper, which Stage 23 EC3 forbids (R10-17, EC6); the bare-rerun and no-previous-execution rows take the one rerun rule, dropping the CLI's `CORE_PARAMS` fallback and its hand-written `services_planned` (R10-12, R10-16, R10-21); the change readers are driven by a scripted `FakeLLMClient` instead of patching `extract_updates_from_command_with_llm` (R10-22). **Loosened:** the three reworded save-refusal codes are checked by the fact each must name instead of an exact sentence, with a new row that the five codes give five different messages. Nothing removed (owner, `/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`). Status stays DONE.
Acceptance re-frozen 2026-12-24 (`/approve-stage 6b 7 8 9 10 11 12 12b 17 22`)
Acceptance amended 2026-12-27: wording only: docstrings and comments that told history now say what the checks hold (R13-7); no check changed (owner, `/amend-acceptance 4 8 9 10 12 23 24`)
Acceptance re-frozen 2026-12-27 (`/approve-stage 4 8 9 10 12 23 24`)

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
(`set protein to 9ZZX`; 9ZZZ became a real entry in January 2026), then `rerun`. The download fails, `state` shows
`Last Status: parameters_changed`, and `save results as trial` is refused, naming
`protein_id`. The same sequence in the GUI (Protein ID 9ZZX, Run Docking, confirm the redock)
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
Acceptance amended 2026-12-06: the real-data run uses protein 9ZZX instead of 9ZZZ, which became a real RCSB entry in January 2026, says to check the ID is missing first, and says the GUI's refusal is seen in the chat's `save results as trial` (the Save results as… panel is hidden after a failed run); the `set_protein` helper's default ID in `stage8_support.py` follows. No check's logic changed.
Re-approved 2026-12-06 (by /approve-stage; no owner notes). No code changes: the amended checks pass on the closed build (187 passed), so the stage returns to AWAITING ACCEPTANCE.
Accepted 2026-12-06 (owner).
Acceptance amended 2026-12-11: the CLI checks' stand-in orchestrator wraps the real one built by `tests/harness/` on a Tool fake (only `execute_workflow` stays scripted), `main()` gets its Tool services from `harness.cli_tools`, and the server and startup checks build through the harness with `harness.service_env()` ("Harness needed" in acceptance.md), so Stage 13's changes touch only the harness; no check changed meaning (owner, /amend-acceptance 8).
Acceptance re-frozen 2026-12-14 (owner, /approve-stage 8).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/8/`
- Characterisation: needed. `tests/characterization/8/` covers the CLI's intent dispatch, rerun
  and save paths on temp Jobs, and the GUI save gate's messages, excluding the named defects
- Port contract suite: not needed (no new port)
- Eval set: not needed (no prompt, ranking or agent behaviour changes)

## Close report

(2026-12-06)

**Delivered:** see "Delivered" below. In short: one save gate for both front ends; pending
changes kept until a Rerun completes; a failed `new` either becomes the active Job (its run
started) or leaves no Job and no folder (it did not); invalid local-file flags and an unknown
`CLARIFICATION_MODE` stop the CLI at startup; one ligand chooser that refuses free text; no
default Docking box centre; logging configured only by entry points; `compare` safe on a cp1250
pipe and with `--help`.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider -rfE` → `1 failed, 3156 passed, 126
skipped, 102 deselected in 514.89s`. The failure is Stage 6's
`test_concurrent_writers_allocate_gapless_revisions_with_their_files`, a lock `TimeoutError`
while a `docker_build.sh` and a mutmut container loaded the machine; the file then passed 3 runs
out of 3 (`2 passed` each). It is the open `.scratch/r2-findings/issues/01` (comment added, with the
failure text this time). No Stage 8 code is in that path.
· Spec tests: `python3 -m pytest tests/acceptance/8 tests/characterization/8 -p no:cacheprovider` →
`187 passed`; all acceptance folders ran in the full suite above.
· GUI tier (`mcp-docking-ui:stage8`, the CLAUDE.md file list) → `239 passed`; chemistry tier
(`mcp-ligand-preparer:stage8`) → `225 passed`; receptor tier (`mcp-protein-preparer:stage8`) →
`108 passed`.
· Lint and architecture: `pre-commit run --all-files` → all passed (ruff, import-linter); ratchet
`ruff_baseline: 106 -> 106`, `importlinter_ignores: 6 -> 6`; `tools/check_contracts.py` → all valid;
`tools/ci_guard.py` → no paid LLM in CI. Types: mypy 2.4.1 with `requirements.txt` in a container →
`Found 61 errors in 6 files` at both `stage-8-start` and HEAD (baseline 61). `nlp_orchestrator.py`'s
imports reviewed by hand: it imports `save_block`, `discard_unstarted_job`, `validate_local_file`,
`validate_local_folder`, `LOCAL_FILE_EXTENSIONS` and `workflow_definition` from
`services.llm_orchestrator`, nothing from `ui`.
· Spec files: `git diff stage-8-start..HEAD -- tests/acceptance/8 tests/characterization/8
docs/stages/8/acceptance.md` is empty.

**Mutation testing:** a scratch copy of `tools/mutate.sh --tag stage8` that also runs
`tests/acceptance/8` (`mcp-docking-base:latest` does not exist here), on the 13 changed source
files → `3107/5712 killed` (54.4%; 1897 survived, 586 no tests, 122 timeout). Almost all
survivors are in code Stage 8 did not change (Future Work row "1897 surviving mutants in Stage 8's
13 changed files").
Re-run on the 19 functions Stage 8 wrote or changed, after the tests in b94cb54, 26ff871 and
e90c11f: `655 killed + 20 timeout of 807` (83.6%), 128 survived, 4 no tests. Survivors killed by
the new tests: `configure_cli_logging` (10) and `_reconfigure_streams` (9), which only subprocess
checks reached; the extension list in `_local_input_problems` (4); `_docking_box_offer`'s
`errors="replace"` (4); `save_block`'s non-text status (1); the candidate listing, question and
search call of `_search_and_select_ligand_id` (43); the `compare` usage and help texts (10).
The 128 left:
- equivalent: `cast(None, …)` in `save_block` (no run-time effect); `read_text(encoding=None |
  "UTF-8" | default)` in `_docking_box_offer` (the image's locale is UTF-8); the candidate
  `component_id`/`name` `.get` defaults (RCSB candidates always carry both). Text only: `compare`'s
  description and help strings wrapped in `XX` (the test matches them as substrings);
- message strings and arguments in lines older than Stage 8: `_handle_save_results`' bundle
  writing (40), `_handle_search_ligand`'s checkpoint and prompts (31),
  `_collect_missing_parameters`' prompts (30), `compare`'s warnings loop (5). Recorded in the Future
  Work row; the ones with logic are the bundle's `revision`/`scope`/`overwrite` arguments and
  `coords or validate_coordinates(...)`.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| The concurrent-writers check timed out on a lock under load | `tests/acceptance/6/test_stage6_one_locked_section.py` | full host run above; failure text kept | Make the lock waiters fair or give the test a longer lock timeout (`/amend-acceptance 6`), because it is the second Windows failure and both were under load | `.scratch/r2-findings/issues/01` (comment) |
| The atomic-write temp-file check that failed once during the build | `tests/acceptance/6/test_stage6_atomic_write.py` | did not fail in this close's full run | Leave open until it repeats with its text | `.scratch/stage8-findings/issues/01` (comment) |
| The frozen real-data run names `9ZZZ` as missing from RCSB; it is a real entry since January 2026, so that Rerun completes and the save goes through | `docs/stages/8/acceptance.md`, "Real-data run" | the close's first real-data session (below) | Run it with `9ZZX`; amend the text if wanted (`/amend-acceptance 8`) | `.scratch/stage8-findings/issues/02` |
| 1897 mutation survivors, nearly all in code older than Stage 8 | `nlp_orchestrator.py`, `services/*/server.py`, `workflow_parser.py`, `interactive_session.py` | mutation run above | Test them when Stage 10 moves the save and prompt code | Future Work row (new) |
| `tools/mutate.sh` still cannot add the stage's acceptance folder, and `mcp-docking-base:latest` is missing, so the close used a scratch copy and `:stage8` images | `tools/mutate.sh`; local images | as in Stages 6b and 7 | As recorded | Future Work row "576 surviving mutants…"; plan Next step (rebuild `:latest`) |
| Local Ollama `gemma3:4b` timed out (120 s) on the first parse while mutmut loaded the CPU; a warm-up call fixed it | `services/llm_orchestrator/llm_adapters.py` (fixed 120 s timeout) | the close's first real-data session | Leave: a cold model on a loaded machine; the CLI reported it and went on | not recorded (environment) |

Deviations from the design and the build rules:
- Slices 1–3, 5–6 and 7–8 were committed together (they share `nlp_orchestrator.py`), not one
  commit per slice.
- The red step for slices 2, 3 and 5–8 was the frozen acceptance checks; the unit tests in
  `tests/test_nlp_orchestrator.py`, `tests/test_save_gate.py` and `tests/test_job_cleanup.py` were
  written after the code.
- A37 asks for each slice's failing check names in its commit message; the messages name the
  defects (R0-…), not the checks. The reproduction is shown here instead: on a `git archive
  stage-8-start` copy, `tests/acceptance/8 tests/characterization/8` → `119 failed, 68 passed`
  (save gate 28, failed new 15, discard 21, startup 36, ligand and box 19), the baseline in
  `acceptance.md`; at HEAD all 187 pass.
- Existing unit tests changed (each named in its commit): six fake Jobs now write
  `workflow_results.json`; `test_process_workflow_exits_1_when_the_job_reports_errors` and
  `test_a_failed_start_is_logged_with_the_job_and_reported` pinned R0-33 and Stage 7 issue 01;
  `test_collect_missing_parameters_manual_defaults` and
  `test_legacy_box_prompts_take_typed_coordinates` pinned the `[10, 20, 30]` default; two `main()`
  forwarding tests passed made-up paths.
- Stage 6's frozen box-size prompt check scripted the removed default centre; amended
  (`5ce4125`) and re-approved (`6ced769`) by the owner on 2026-12-06.

**3. Docs updated:** `docs/LLM_ORCHESTRATION.md` (startup check of local-file flags and
`CLARIFICATION_MODE`, a failed `new`, the ligand chooser's refusal and clarification names, Reruns
keeping pending changes, the save refusals, the legacy Docking box offers) · `docs/STATE_PERSISTENCE_STRATEGY.md`
(the save gate's codes and order, the CLI's new refusal, `compare --help`) · `docs/VERBOSITY_LEVELS.md`
(logging configured only by entry points; replaced characters on a narrow console) ·
pre-existing drift fixed: `docs/LLM_ORCHESTRATION.md` Troubleshooting said an unparsable centre
falls back to `[10.0, 20.0, 30.0]` · GLOSSARY: **Save gate** · issue files:
`.scratch/stage7-findings/issues/01` → fixed in Stage 8.

**4. Acceptance run sheet** (manual rows; the owner repeats them):

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A37 | Each slice's checks fail before its fix and pass after (the verified baseline is the paragraph at the top) | On a `stage-8-start` export: `119 failed, 68 passed`, the baseline's numbers; at HEAD `187 passed`. The commit messages do not list the check names (deviation above) |
| A40 | Green with this stage's folders included (the subprocess checks write only under tmp and `__pycache__`) | `1 failed, 3156 passed, 126 skipped`: the one failure is the Stage 6 lock-timeout flake (item 2); the repo-write and socket guards raised nothing |
| Real-data run | The Rerun's download of 9ZZZ fails; `state` shows `Last Status: parameters_changed`; `save results as trial` prints `❌ Cannot save: parameters changed since last docking (protein_id).` and no `saved_results/trial` folder appears. In the GUI, the same sequence … shows "Parameters changed since the last completed run (protein_id) — …". The last command prints one line naming `--protein-file` and `missing.pdb`, asks nothing, and prints `exit 1`. | With `9ZZZ` the Rerun completed (RCSB has it), so the save went through: correct, but not the case the row means. With `9ZZX`: as expected in the CLI and in the GUI chat (item 5). In the GUI, Save results as… is hidden after a failed run (documented in `GUI_GUIDE.md`), so the refusal shows in the chat's `save results as trial` |

Executable acceptance tests: `python3 -m pytest tests/acceptance/8 tests/characterization/8
-p no:cacheprovider` → `187 passed` · acceptance files unchanged since approval: yes (Stage 6's
amended on 2026-12-06).

**5. Real-data example:** throwaway stack `dockingtest-11f8d7ca` on the `:stage8` images, the CLI
in its `script-runner` with the LLM overridden to local Ollama `gemma3:4b`, the GUI driven by
Playwright in Docker (`--network container:<ui>`); torn down afterwards (0 containers, 0 volumes).
```
🧬 > Download 6lu7 and ATP, prepare and dock with center 10,20,30 and box size 25,25,25
   ✅ Docking completed: 1 successful
Job ID: job_20261206_083131_e1b55b
Status: completed
🧬 [job_20261206_083131_e1b55b] > set protein to 9ZZX
  protein_id: 9ZZX
🧬 [job_20261206_083131_e1b55b] > rerun
Execute partial rerun? [Y/n]: y
📥 STEP 1: Getting input files...
Partial rerun status: failed
  ❌ MCP Error: Tool execution failed: Failed to download 9ZZX: 404 Client Error: Not Found for url: https://files.rcsb.org/download/9ZZX.pdb
🧬 [job_20261206_083131_e1b55b] > state
  Last Status: parameters_changed
🧬 [job_20261206_083131_e1b55b] > save results as trial
❌ Cannot save: parameters changed since last docking (protein_id).
   Run 'rerun' first, or 'undo' to revert parameters.
$ ls -d orchestrator_output/*/saved_results/*     # only the earlier 9ZZZ Job's bundle
orchestrator_output/job_20261206_082501_789482/saved_results/trial

$ python nlp_orchestrator.py --protein-file missing.pdb "dock ATP"; echo "exit $?"
❌ --protein-file missing.pdb: not an existing .cif/.mmcif/.pdb file.
exit 1

GUI (RCSB IDs 6lu7/ATP, Run Docking; Protein ID 9ZZX, Run Docking, Confirm redock):
results tab: Session job_20261206_084009_1f6497 failed. | MCP Error: … Failed to download 9ZZX: 404 …
chat: save results as trial
  → Cannot save: Parameters changed since the last completed run (protein_id) — click Run Docking first, or restore a revision.
job_20261206_084009_1f6497/saved_results: (empty)
```
Also seen: the services log in the new format (`[rcsb_downloader] 2026-12-06 08:08:51,466 - INFO -
Registered tool: search_ligands`). In the first session, two `new`s that failed before their run
(an LLM timeout, then a closed stdin at "Execute this workflow?") left `orchestrator_output`
empty.

**6. Secrets scan:** gitleaks 8.18 `detect --log-opts="stage-8-start..HEAD"` → `no leaks found`;
the diff grep matched only ordinary uses of "key" (`pending keys`, `runtime_state.keys()`, the
plan's line about rotating the `.env` key); `.gitignore` covers `.env`, `.env.*`, `*.pem`, `*.key`.

**7. Commits in this stage:**
```
(this commit) docs(plan): close stage 8
e90c11f test(cli): match the failed-new and discard messages exactly
26ff871 test(cli): pin the ligand chooser's listing, question and search call
b94cb54 test(cli): pin what the mutation run found unchecked in Stage 8's code
6ced769 docs(plan): approve stage 6
5ce4125 test(acceptance): amend stage 6
98b51e1 docs(plan): stage 8 built; Stage 6 box-prompt check needs an amendment
9c98396 fix(cli): check CLARIFICATION_MODE and configure logging at startup; survive non-UTF-8 pipes; argparse for compare
df2b69f fix(cli): one ligand chooser that refuses free text; no Docking box centre default
4b9a145 fix(cli): report an invalid local-file flag at startup and exit 1
5e35bf9 fix(cli): share the save gate, keep pending changes until a rerun completes, end a failed new on its own Job
```

Status: AWAITING ACCEPTANCE

## Acceptance findings

## Delivered
- The CLI and the GUI decided whether results may be saved with one function, `save_block`
  (`services/llm_orchestrator/interactive_session.py`): no Job, a run going, pending changes,
  Parameters not run, last run not completed, in that order. The CLI gained the last refusal; the
  GUI's texts stayed as they were and it read the result from the Session's own Job folder.
- A Rerun that failed, was stopped or was declined kept its pending changes and stopped a command
  chain; only a completed Rerun cleared them (R0-8).
- A `new` whose run started became the active Job whatever its ending, and its dispatch returned
  False; a `new` that failed before its run left no active Job and removed the folder it made,
  through `discard_unstarted_job` (`job_cleanup.py`), which the GUI's failed start also used
  (R0-33, Stage 7 issue 01).
- An invalid `--protein-file`, `--ligand-files` or `--ligand-folder` printed one line and exited 1
  at startup, with the parser's own rule (`validate_local_file`, `validate_local_folder`) (R0-34);
  an unknown `CLARIFICATION_MODE` exited 2 (R0-88).
- One ligand chooser served `search` and names in a request; it refused free text and
  out-of-range numbers and asked again, and names typed during clarification went through it
  (R0-35).
- The legacy clarification offered no default centre; with a `.pdb` `--protein-file` it offered that
  protein's centre and covering box, otherwise the box size `DEFAULT_BOX_SIZE` from
  `workflow_definition.py` (R0-48, the owner's choice).
- Logging was configured only in `main()` (`configure_cli_logging`) and in each tool service's
  `main()` (`configure_service_logging`); stdout and stderr replaced what a cp1250 console cannot
  show, and `compare` gained its own argument parser with `--help` (R0-89).
