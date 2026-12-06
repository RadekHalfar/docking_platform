# Stage B — Session and state integrity

Status: fixed in Stages 6, 6b, 7 and 8, all accepted (last 2026-12-06)
Source: `docs/reviews/R0-baseline-2026-12-01.md` · 29 findings (5 high, 12 low, 12 medium)

| ID | Sev | Finding (file:line) | Recommendation |
|---|---|---|---|
| R0-4 | high | `load_json_dict` returns `None` for missing, unreadable and corrupt files alike. `WorkflowStateManager` then starts a fresh manifest, writes Revision 1 over the existing checkpoint and loses the event history silently. `common/file_io.py:38-60`, `services/llm_orchestrator/workflow_state_manager.py:71-101` | Missing → None; corrupt → typed error; callers refuse to overwrite |
| R0-5 | high | The bridge thread stores `str(exc)`. An exception with an empty message reads as "no error", so `job_done` never becomes true, no reply is posted and no traceback is logged; `BaseException` is not caught at all. `ui/orchestrator_bridge.py:90`, `ui/core/run_control.py:299-307`, `ui/core/box_picker.py:212-234` | `logger.exception`, a separate failed flag, treat "not running and no result" as failure |
| R0-6 | high | Switching the GUI to RCSB mode keeps an earlier upload's `protein_file`/`ligand_files` in the Parameters. The orchestrator prefers them, so it docks the old upload while the summary shows the PDB ID (probed). `ui/core/form.py:302-344,444-454`, `ui/core/uploads.py:209-213` | Input mode decides the source; summary uses the orchestrator's precedence |
| R0-7 | high | `sync_form_into_params` only adds keys: a cleared or invalid Docking box, pH or exhaustiveness field silently keeps the previous value, which is what runs (probed). `ui/core/form.py:324-351` | Remove the key or return an `Outcome.error` naming the field |
| R0-8 | high | The CLI's `_rerun_pending` clears the pending changes whatever the Rerun's outcome. After a failed or cancelled Rerun, `save results` is allowed and labels old Poses with the new Parameters (reproduced). The GUI checks the run status; the CLI does not. `nlp_orchestrator.py:306,686-701` | Clear only on `completed`; share one save gate with `ui/core/save_results.plan_save` |
| R0-11 | medium | `FileLock`: when unlinking a stale lock fails, the loop skips the deadline and the sleep → busy loop that ignores `timeout` (verified: 11 k attempts in 3 s); a stale lock is broken without an ownership token, so two holders can both enter. `common/file_io.py:93-119` | Token in the lock file, break by rename, fall through to the deadline |
| R0-12 | medium | `atomic_write_json` uses the fixed temp name `<path>.tmp`; concurrent writers interleave, failed dumps leave the temp file, `chmod` after `fdopen` leaks the handle on error. `common/file_io.py:25-35` | `mkstemp(dir=parent)` + try/finally |
| R0-15 | medium | Only the Revision number is allocated under the lock; the "latest" Parameters and state files are written after release, so concurrent writers (GUI + CLI) can leave latest = Revision 5 while the manifest says 6. `services/llm_orchestrator/workflow_state_manager.py:154-187,63-64` | Diff, manifest update and both writes in one locked section |
| R0-19 | medium | `validate_coordinates` accepts bool, NaN, inf, zero and negative box sizes (confirmed: `[-5,0,1]` passes); the Moldina runner does not check `center`/`box_size` either (a 2-element list → IndexError after creating `output_dir`). `workflow_parser.py:271-273`, `services/moldina_runner/__init__.py:652-676` | Finite, non-bool, box > 0, length 3, at both ends |
| R0-22 | medium | Local inputs and RCSB downloads share `downloads/`: a local `ATP.sdf` silently overwrites the downloaded ATP (never docked); a protein and ligand with the same basename collide; a missing `protein_path` is checkpointed as None and fails only at Step 3. `services/llm_orchestrator/orchestrator.py:220-250,432-436` | Separate `local/` folder or a full collision check; fail early |
| R0-31 | medium | The "no run while a run is going" rule lives only in `ui_nice`; `run_control.run_docking` and `confirm_redock` (unguarded even in the adapter) can checkpoint mid-run and replace `state.bridge`, orphaning the running Job. `ui/core/run_control.py`, `ui_nice/setup_tab.py:465-497` | Guard in core, as `undo_to_revision` does |
| R0-32 | medium | Loading a Job without saved Parameters keeps the previous Session's Parameters; Run then checkpoints them into the loaded Job and redocks (probed). `ui/core/sessions.py:75-97` | Reset the form or refuse to resume |
| R0-33 | medium | A failed `new` Workflow in the CLI returns before `session.activate`; the prompt stays on the previous Job and later `set`/`rerun`/`save` act on it; `_dispatch_intent` returns True regardless. `nlp_orchestrator.py:808-893,1651-1672` | Activate the failed Job or deactivate; propagate the result |
| R0-34 | medium | An invalid `--protein-file`/`--ligand-*` makes the legacy clarification loop prompt forever (reproduced: 21+ prompts); hybrid mode spends up to 8 LLM calls. `nlp_orchestrator.py:1403-1531` | Report the file issue and exit 1 |
| R0-35 | medium | Free-text answers to the ligand prompt are upper-cased and stored as component IDs without validation; the search/select code is duplicated in two handlers. `nlp_orchestrator.py:325-444` | Validate with `_is_probable_chem_comp_id`; one helper |
| R0-36 | medium | "Save Session" stays enabled while a Session delete runs; saving recreates the folder (ghost Session) or makes `rmtree` fail half-way. `ui_nice/setup_tab.py:313,473-475` | Enable only when idle |
| R0-48 | medium | Default Docking box `[10,20,30]`/`[25,30,35]` is hard-coded in two places (policy belongs in config; accepting it docks away from the protein). `nlp_orchestrator.py:1455-1456`, `workflow_llm_parser.py:94` | Default to the protein centre, or config |
| R0-53 | low | Env settings unvalidated: `MAX_JOB_RUNTIME_SECONDS=0` times out every call; `MCP_SERVER_THREADS` parsed at import with a bare `ValueError`. `common/config.py:46-58`, `common/mcp_base.py:26,37` | Range checks in `config.py` |
| R0-55 | low | `append_job_log` creates the Job folder with plain `mkdir` instead of `ensure_shared_directory`, so a root writer leaves it 755 for uid 1000. `common/job_log.py:32-37` | Use `ensure_shared_directory` |
| R0-60 | low | `PARAM_INVALIDATION_MAP` has no entries for `add_hydrogens`, `remove_waters`, `generate_3d`, `optimize`, `formats`; changing them reruns nothing (latent: no Front end edits them). `workflow_definition.py:72-86` | Map them; test every default key is mapped or exempt |
| R0-63 | low | `except Exception: pass` around reading `docking_box.json`; an unguarded `rename` inside an `OSError` handler can raise. `services/llm_orchestrator/interactive_session.py:195-203,271-272` | Narrow and log |
| R0-65 | low | `job_comparator` and `job_history.rename_job` read without `encoding="utf-8"`; a damaged results file or an entry without `ligand_id` crashes the Comparison; `"results": null` breaks the whole Sessions listing; `prepare_affinity_data` reads `r["ligand_id"]`. `services/llm_orchestrator/job_comparator.py:19,40`, `ui/job_history.py:129,147,155`, `ui/results.py` | utf-8, `.get`, skip malformed |
| R0-67 | low | Saved settings are applied only if truthy, so clearing `base_url`/`model` cannot override the env value. `ui/settings.py` `load_settings` | `key in saved` |
| R0-68 | low | Run state (`job_id`, Session activation) is set before the bridge thread starts; a start failure leaves an active Session that never runs. `ui/core/run_control.py` `run_docking` | Assign after a successful start |
| R0-69 | low | Receptor prep replaces the parser's Workflow Steps with `PREP_SERVICES`, so a chat follow-up stops reporting a missing Docking box. `ui/core/box_picker.py:96-101`, `ui/core/chat.py:209-302` | Validate prep with its own parser |
| R0-70 | low | `max_workers()` compares a possibly-None form value (latent TypeError). `ui/core/form.py:181` | `whole_number(...) or 1` |
| R0-71 | low | Broad `except Exception` around domain validation and rename shows programming errors as "Validation error"/"Rename failed" with no traceback; same in the chat drawer around applying a parse. `ui/core/run_control.py:83-86`, `box_picker.py:98-103`, `sessions.py:129-132`, `ui_nice/chat_drawer.py:126-140` | Catch `ValueError`/`OSError`; log the rest |
| R0-88 | low | An unknown `CLARIFICATION_MODE` silently becomes hybrid (LLM calls); `logging.basicConfig` runs at import time of `nlp_orchestrator.py` and inside `MCPServer.__init__`. `nlp_orchestrator.py:75-105,1253-1257,1445-1449`, `common/mcp_base.py:108` | Validate at startup; configure logging in `main()` |
| R0-89 | low | CLI emoji output crashes with `UnicodeEncodeError` when stdout is a non-UTF-8 pipe on Windows (reproduced under cp1250); `compare --help` treats `--help` as a Job folder. `nlp_orchestrator.py:571,1066-1076` | `reconfigure(errors="replace")`; argparse for `compare` |

## Comments

- 2026-12-04, Stage 6 close: R0-4, R0-11, R0-12, R0-15 and R0-19 are fixed with regression tests
  (`docs/stages/6/stage.md`, Close report); they close when the owner accepts Stage 6. The rest of
  this group stays with Stages 6b, 7 and 8. R0-89's emoji crash showed up again during Stage 6's
  real-data run under a cp1250 pipe, which is how it was reported.
- 2026-12-04: the owner accepted Stage 6, so R0-4, R0-11, R0-12, R0-15 and R0-19 are closed.
- 2026-12-05, Stage 7 close: R0-5, R0-6, R0-7, R0-31, R0-32, R0-36, R0-68, R0-69, R0-70 and R0-71
  are fixed with regression tests (`docs/stages/7/stage.md`, Close report). They close when the
  owner accepts Stage 7. R0-6 was fixed with the owner's option C (2026-12-05): the input mode
  decides the source, and a fourth mode, Mixed, combines a local file with RCSB IDs. Stage 8
  takes the rest of this group.
- 2026-12-06, R3: the owner accepted Stages 6b (2026-12-05), 7 (2026-12-05) and 8 (2026-12-06), so
  every finding of this group is closed. R3 (`docs/reviews/R3-2026-12-06.md`) found four further
  paths where a saved bundle can carry Parameters that did not produce its Poses; they are R3's
  findings, not reopened R0 ones.
