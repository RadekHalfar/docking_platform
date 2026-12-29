# Stage 23 - M2 hardening (structural and defect)

Status: DONE (2026-12-27)
Accepted 2026-12-27 (with review R13)
Batch: 23 24 25 → review R13
Stop after close: yes (approved 2026-12-24)
Design approved 2026-12-24 (`/approve-stage 23 24 25 [stop-after=23]`; no owner notes beyond the stop: the forks as settled 2026-12-24 in Working notes)
Acceptance amended 2026-12-27: construction only: the spec files need no `# noqa` any more (path set-up before the imports, `__all__`, and the page's imports inside the functions that use them; R13-5); a few docstrings reworded; no check changed (owner, `/amend-acceptance 4 8 9 10 12 23 24`)
Acceptance re-frozen 2026-12-27 (`/approve-stage 4 8 9 10 12 23 24`)
Acceptance amended 2026-12-29: the check that the plan's Future Work lists a recorded docking seed (A38, EC10) is removed, because Stage 27 delivered it and its A6 and A19 check the seed itself (`/amend-acceptance 23 24 28`)
Acceptance re-frozen 2026-12-29 (`/approve-stage 23 24 28`)

Kind: **structural** and **defect** · Modules: M2 (orchestrator and state), M3 (front ends) ·
Closes: R9-4, R9-7, R9-8, R9-11, R9-14, R9-27, R9-30, R9-33, R9-36, R6-A1, R10-12, R10-14,
R10-15, R10-16, R10-17, R10-18, R10-20 (upload half), R10-21, R10-22, R10-23, R10-33, R10-34,
R10-38, R10-39, R10-43; issues `.scratch/r6-findings/issues/01`, `.scratch/r6-findings/issues/08`
(upload half), `.scratch/stage12b-findings/issues/03`, `.scratch/stage13-findings/issues/04`,
`.scratch/stage17-findings/issues/01`

## Goal
Close the gaps reviews R9 and R10 found in M2 and M3 that need a planned stage, so that both can
be declared done (`docs/reviews/R9-2026-12-22.md`, `docs/reviews/R10-2026-12-22.md`, verdicts):
- One module owns a Job's run rules and the rerun rule, so the same command gives the same
  decision in the CLI and the GUI (Q3).
- A Job runs once at a time.
- An LLM reply cannot invent a parameter or a box number (Q2).

## Scope
- In. R9's decisions were all taken as (a) on 2026-12-23; R10's as recommended on 2026-12-24.
  - **Run rules (R9-7, R9-8, R10-21, R10-39/43):**
    - one module owns the order of a Job's run: begin, merge, end, what has not run, and the save
      gate
    - a second run on a Job while one is going is refused in both front ends, across tabs and
      processes; an interrupted run leaves the Job rerunnable
    - the Session rules the CLI still owns move into the Session module: the rerun fallback,
      `last_results`/`services_planned` by hand, the component-id rule, update validation and the
      folder precheck
    - one save flow and one table of refusal messages
  - **One rerun rule (R10-12, R10-16, R10-23), GUI-style, owned by the Session module:**
    - nothing changed since the last run: a message, no run
    - "dock with vina" when the algorithm is already Vina: "already Vina", no run
    - after a failed or interrupted run: resume from the first Step that did not complete
    - the CLI plans all five Steps, like the GUI
    - a save names the Steps it saved
    - one default box for both front ends (fork 1)
  - **Parameters (R9-4, R9-11, R9-27, R6-A1, R10-22):**
    - one parameter table (name, shape, default, affected Steps, LLM-settable, prompt text) from
      which defaults, allowed-field lists and the prompt's parameter text are derived
    - a reply's keys outside it are dropped
    - one function reads a parameter change for both front ends
    - policy values (`temperature`, timeouts) in checked-in config
  - **LLM box numbers (R9-14):** a box number in an LLM reply is kept only when the user's text
    holds it, sign included; otherwise the box is asked for again. This covers a clarification
    answer of "y" (`.scratch/stage13-findings/issues/04`) and a lost minus sign
    (`.scratch/stage12b-findings/issues/03`).
  - **Normalising:**
    - `box_size` and `center` are written as three floats in every checkpoint, parameters file,
      bundle `metadata.json` and `docking_box.json` (R10-15)
    - component ids are 1-5 characters in the CLI as everywhere else (R10-17,
      `.scratch/stage17-findings/issues/01`)
  - **Words (R10-18):** user-visible GUI text calls a stored Job a "Job", not a "session".
    `GuiSession` keeps its name.
  - **Uploads (R10-20, upload half):** the GUI's uploads have a size and count limit, from
    checked-in config, enforced server-side in `ui/core/uploads.save_upload` (the widget's limits
    are client-side only).
  - **Smells (R9-30, R9-33, R9-36):**
    - run status, Intent names and save scopes as enums instead of raw strings
    - `state_manager` typed, without the `isinstance` gate
    - Step facts derived from the step table
    - `WorkflowParser` no longer writes Revisions outside the Session module
    - one path model
    - the adapter classes no longer exported lazily from the package `__init__`
  - **R10-14:** R10's criterion "identical saved bundle contents" is relaxed to "identical inputs
    and identical derived files". A recorded docking seed becomes a Future Work row.
  - **R10-33, R10-34, R10-38:**
    - the Q3 parity checks pin the agreed rule and drive both front ends through their user
      command paths (`recognize_intent`, `split_commands`, the CLI's LLM extraction)
    - Stage 10's proxy (an allow-list of CLI adapter names and a line cap) is replaced by a check
      that the CLI holds no Session rule
- Out:
  - **R10-13's bounds:** Stage 24, which makes the runner report applied values and puts the
    bounds in config the form reads.
  - **R9-38 (M2's mutation run in budget):** R13. It needs Stage 25's `--acceptance` option, and
    25 is built after this stage.
  - The `ui` service's compose resource limits (R10-20's other half, with R12-22).
  - The tool services (Stage 24) and tooling (Stage 25).
  - The open GUI issues `.scratch/r10-findings/issues/01`-`03`, left below.

## Exit criteria
1. **One rerun rule (R10-12, R10-16), the same in both front ends.** Checked through `cli_turn`
   and `gui_turn` and the Stage 9 drivers, on the same Job states:
   - A bare `rerun` with nothing changed since a completed run: both reply that there is nothing to
     rerun, no Tool is called, and the command reports no run (the CLI's dispatch returns `False`).
   - A change that invalidates no Step the Job ran is answered with its own reason, and no Tool is
     called. Today both front ends say "No steps need to be re-executed for the changed
     parameters."; after this stage the reason carries it, so the two cases stay distinguishable.
   - "dock with vina" when the algorithm is already Vina **and nothing else is pending**: both
     reply "already" and no Tool is called (gap 2: with a change pending, today's GUI rule redocks
     it, and this stage does not change that).
   - After a run that failed or was interrupted at Step *k*: both front ends plan alike, the plan
     holds Steps *k*..5 in Workflow order and adds nothing the Job was not asked for, and a smaller
     rerun still plans its Steps. Stage 9 EC7 plans all of an interrupted run's Steps again, so the
     criterion is "both alike, *k*..5 included", not "exactly *k*..5" (gap 1).
   - A CLI request that does not mention visualization runs all five Steps.
   - A save reports and records the Steps it saved.
2. **One run at a time (R9-7).**
   - While a run of a Job is going (another thread, another GUI tab or another process), a second
     run on that Job is refused in the CLI and in the GUI with a message that says the Job is
     running.
   - Nothing is appended to its run record, and no Tool is called.
   - After a run is interrupted (its process gone), the Job runs again without a manual step.
3. **One module owns a run (R9-8, R10-21).**
   - `execute_workflow`'s begin, merge and end, "what has not run" and the save gate each live in
     one place in M2.
   - The CLI's `services_planned`/`last_results` assembly, rerun fallback, component-id rule,
     update validation and folder precheck are gone from `nlp_orchestrator.py`.
   - A check that names those rules replaces Stage 10's proxy (R10-34).
4. **Parameters (R9-4, R9-11, R9-27, R6-A1, R10-22).**
   - A key in an LLM reply that the parameter table does not hold is dropped from all four LLM
     readers' results. The filter is table membership, not LLM-settability: a key the table holds
     is kept even where `llm_settable` is false, since the allowed-field lists govern the prompt,
     not the filter. (Stages 12's and 12b's frozen rows refuse replies naming `protein_file` and
     `ligand_folder`, which the table holds; filtering on `llm_settable` would redden them.)
   - No parameter default is written outside the table: a source search finds none of
     `DEFAULT_PARAMETERS`' values restated in `step_table.py`, `workflow_parser.py`'s fill loop, or
     the prompt text.
   - The allowed-field lists are derived from the table.
   - One function reads a parameter change for both front ends. An `LLMError` there reaches the
     user as a typed failure, not `{}`.
   - `temperature` and the inline timeouts come from checked-in config.
5. **LLM box numbers (R9-14).** For `parse_workflow_with_llm`, `parse_followup_with_llm` and both
   `extract_updates_*` readers, with a `FakeLLMClient` reply:
   - A reply whose `center` or `box_size` holds a number the user's text does not, sign included,
     has that box dropped **from that reader's result**. A box already in the Job's Parameters is
     not re-checked, so a later message naming no number leaves the box the user typed earlier
     alone: the rule guards what a reply adds, not what the Job holds.
   - The front end asks for the box again, as it does when none was given.
   - A box the user typed is kept. Each of the box's numbers must be held by the text, and a value
     repeated in the reply (`[20, 20, 20]`) is held by a text naming it once.
   - A `center` or `box_size` with no numbers invents nothing, so it is passed on as read.
   - The "y" clarification answer and the lost-minus reproduction are both rows.
6. **Floats and ids (R10-15, R10-17).**
   - The same Parameters saved from the GUI and from the CLI give byte-identical `docking_box.json`,
     apart from the `job_id` each file carries (gap 3), and equal `box_size`/`center` in every
     checkpoint and in `metadata.json`.
   - A five-character component id typed at the CLI's ligand question is taken as an id.
   - The CLI reaches the rule through `structure_source.is_probable_component_id`, with no cap of
     its own and no component-id function in `nlp_orchestrator.py`. The build calls the shared
     check inline at its three call sites: Stage 22's frozen
     `test_the_cli_and_the_downloader_both_import_the_one_check[cli]` reads the CLI's own import,
     so delegating the rule to the Session module instead would need a further
     `/amend-acceptance 22`.
7. **Words (R10-18).** No user-visible string in `ui/`, `ui/core/` or `ui_nice/` calls a Job a
   "session". The check lists the strings, with an allow-list for the glossary's **Session** (the
   conversation).
8. **Uploads (R10-20).** An upload over the configured size, and an upload batch over the
   configured count, are refused with a message naming the limit, and nothing is written. The
   widget sets the same limits. `save_upload` saves one file and cannot see a batch, so the batch
   rule needs a function that takes the batch (gap 4; named under the public interface).
9. **Smells (R9-30, R9-33, R9-36).**
   - Run status, Intent names and save scopes are enums.
   - `state_manager` is typed and the `isinstance` gate is gone.
   - `WorkflowParser` writes no Revision.
   - The package `__init__` exports no adapter class.
   - One table holds the save refusal messages (one message per refusal code, each naming its
     fact; the table does **not** equalise the CLI's wording with the GUI's, which would redden the
     amended Stages 8 and 9), Step facts are derived from the step table, and one path model is
     used (the Scope's remaining R9-33/R10-39 items; checked by a source scan,
     since each is "written once", not a behaviour).
   - A source scan shows each derived fact has one home: no Step name, Step order or
     Parameter-to-Step mapping is written outside the step table and the parameter table. The
     amended Stage 6b rows read the facts through readers, so they hold whether or not a second
     copy survives; this row is what proves the derivation.
   - `GLOSSARY.md`'s **Structure source** entry drops "the CLI allows 4", which EC6 makes false.
   - mypy stays at 0, and import-linter at 0 exceptions. mypy cannot run on the host, so the
     check reads the recorded baseline and the real run is a manual row at close (gap 6).
10. **R10-14.** R10's stage file and the M3 gate text state the relaxed criterion. The plan's
    Future Work has a row for a recorded docking seed.

## Real-data example
On a throwaway stack (`tools/stack_harness.py up --tag s23`) with local Ollama `gemma3:4b`, one CLI
Session and one GUI Session on 1HSG with MK1:
- Each runs once. A bare `rerun` says there is nothing to rerun. "dock with vina" docks once, and
  a second time it says "already Vina".
- A second GUI tab pressing Run on the same Job is refused while the first runs.
- Both saved bundles have the same `docking_box.json`, and each names the Steps it saved.
- A request "dock MK1 into 1HSG at -12, 5, 3" keeps the minus sign.

## Design
Batch contract only (P-2.4): the detailed design (slices, seams, files, risks) is written when the
stage starts, against the code as it then is. Researched 2026-12-24 against `3e84d03`.

### What the code does today
- **The Session module.** `services/llm_orchestrator/interactive_session.py`:
  - `InteractiveSession` with `plan_rerun(changed, parameters) -> RerunPlan(steps, missing)`
    (:568-592), `change_parameters` (:522), `record_run` (:594) and `undo` (:551)
  - `start_job`/`NewJob` (:665-684)
  - the save gate `save_block(session, *, running)` (:734) and `save_session_results` (:436)
- **The two rerun rules.**
  - The CLI's `_rerun_pending` (`nlp_orchestrator.py:292-310`) passes `CORE_PARAMS` with nothing
    pending, so it plans every Step.
  - `_handle_set_docking_algorithm` (:272-289) says "already" and then reruns (:803-809).
  - The GUI's `plan_redock` (`ui/core/run_control.py:171-203`) says "nothing to redock".
  - After a failed first run, the CLI reruns all Steps and the GUI only dock and visualize.
  - The CLI runs the LLM's Step list (:1604, :1620-1626) and assembles `services_planned` by hand
    (:1688, :1715).
- **Concurrent runs.**
  - The GUI's `blocked_reason` (`run_control.py:58-68`) sees only its own bridge. The CLI checks
    nothing.
  - `begin_run` (`workflow_state_manager.py:541-564`) appends `running` without looking for another.
  - **A run that is going and one that was interrupted look the same** (`unended_run` :601-604),
    and Stage 9's frozen EC6/EC7 rows require an interrupted Job to be rerunnable. The refusal
    therefore needs a liveness signal, such as a lock a live run holds, not "an unended run
    exists".
- **Run order.** `orchestrator.execute_workflow` (:227-313):
  1. `check_services_list`
  2. `begin_run`
  3. `_run_steps`
  4. `merge_results`
  5. `end_run`

  "What has not run" has three homes. `recorder=… if isinstance(state_manager, WorkflowStateManager)` (:266).
- **Parameters.**
  - `DEFAULT_PARAMETERS` (`workflow_definition.py:36-55`), `CORE_PARAMS` (:58) and
    `DEFAULT_BOX_SIZE` [25, 30, 35] (:34).
  - `_well_shaped_parameters` (`workflow_llm_parser.py:218-236`) keeps unknown keys. All four LLM
    readers use it.
  - Defaults are restated in `validate_workflow`'s fill loop (`workflow_parser.py:156-159`), the
    prompt (`workflow_llm_parser.py:48-51`) and `.get` fallbacks (`step_table.py:368,395,445-470`).
  - The allowed-field lists sit at `workflow_llm_parser.py:471,584,619-620`.
  - `temperature=0.1` appears seven times.
- **Box numbers.**
  - Only `_is_list` checks a reply's box. Nothing compares it with the request.
  - `read_copies(user_input, …)` (`request_copies.py:64`, applied at `workflow_llm_parser.py:288`)
    is the precedent for checking a reply against the request text.
- **Types and ids.**
  - The GUI writes float `box_size` (`ui/core/form.py:228`). The CLI's LLM ints are written
    unconverted.
  - `_is_probable_chem_comp_id` (`nlp_orchestrator.py:349-351`) passes `max_length=4`. The shared
    default is 5.
- **Words.** The "session" strings are in `ui/core/{run_control,save_results,sessions,state,chat}.py`,
  `ui_nice/{layout,results_tab,sessions_tab,setup_tab,chat_drawer}.py` and `ui/worker_cap.py`
  (listed in the research notes; the acceptance check enumerates them).
- **Uploads.** `ui.upload` (`ui_nice/setup_tab.py:162-177`) has no limits, and its files are read
  whole (:479) and saved by `ui/core/uploads.save_upload`.
- **Default box.** The GUI picker proposes 20 Å (`PICKER_DEFAULT_BOX_SIZE`, `ui/core/box_picker.py`).
  The CLI proposes `DEFAULT_BOX_SIZE` [25, 30, 35].

### Public interface (used by the acceptance checks)
- **The front ends**, as users drive them. The harness exists:
  - `harness.cli_turn(text, *, llm_replies, job_active)` and
    `harness.gui_turn(text, *, llm_replies, job_active, llm=True)` return a `Turn`.
  - The Stage 9 drivers `CliDriver`/`GuiDriver` (`tests/characterization/9/session_driver.py`:
    `start`, `open`, `dispatch`, `change`, `rerun`, `plan`, `decline`, `undo`, `save`, `planned`,
    `pending`; `DRIVERS`).
  - `harness.fake_tools(handlers=None, …)` returns `FakeToolServices`.
  - `harness.orchestrator(root, tools, **kw)`, `harness.cli_tools(monkeypatch, tools)` and
    `harness.bridge(tools)`.
  - `FakeLLMClient(replies)` (`services/llm_orchestrator/llm_fake.py`).
- **The Session module** (`services/llm_orchestrator/interactive_session.py`):
  - `InteractiveSession.plan_rerun(...) -> RerunPlan`. It gains a `reason` (why the plan is empty:
    nothing changed, already Vina) that both front ends print.
  - `save_session_results(...)` records `steps_saved` in `metadata.json`, an additive key in the
    saved-bundle contract.
- **The run owner:**
  - A new module `services/llm_orchestrator/job_run.py`.
  - `JobAlreadyRunning(Exception)`, raised by `WorkflowOrchestrator.execute_workflow` when another
    live run holds the Job.
  - The liveness signal is a lock file in the Job folder, held for the run's life. It is an
    additive name in the job-folder contract, and **its name ends in `.lock`**: Stages 9's and 10's
    frozen file listings skip exactly that suffix, so another name reddens four of their rows.
  - The detailed design may rename the module; the exception name and the user message's key words
    ("already running") are the interface.
- **The parameter table** (`services/llm_orchestrator/workflow_definition.py`):
  - `PARAMETERS: Mapping[str, ParameterSpec]`, where `ParameterSpec` has `name`, `shape`, `default`,
    `steps`, `llm_settable` and `prompt`.
  - `DEFAULT_PARAMETERS` and `CORE_PARAMS` stay as derived names.
- **LLM readers:**
  - `parse_workflow_with_llm`, `parse_followup_with_llm`, `extract_updates_with_llm` and
    `extract_updates_from_command_with_llm`, with unchanged signatures and narrower results.
  - `read_change(user_input, *, llm, current) -> ParameterChange`: the one reader of a parameter
    change for both front ends, in `services/llm_orchestrator/workflow_llm_parser.py` (the name and
    the module are fixed at approval; a move is a rewire). `ParameterChange`'s fields are settled
    in the detailed design, so the checks pin its failure path only (gap 5). It reads the
    `{"parameter_updates": {...}}` reply `extract_updates_from_command_with_llm` reads today: that
    shape is load-bearing in the amended Stages 8, 9, 10 and 12, which script it through
    `FakeLLMClient`, so changing it needs another amendment of all four.
- **Uploads and policy config:**
  - `ui.core.uploads.save_upload(...)` refuses a single file with `UploadRefused`.
  - `ui.core.uploads.save_uploads(files: Sequence[tuple[str, bytes]], upload_dir: Path) -> list[Path]`
    refuses the whole batch with `UploadRefused` and writes nothing.
  - `ui.core.uploads.upload_limits()` returns `max_file_size` (bytes) and `max_files`.
  - The limits live in checked-in config that `upload_limits()` reads; the detailed design names
    the file.
- **Job folder and bundle contracts:** `docs/contracts/job-folder.md` (the run lock file) and
  `docs/contracts/saved-bundle.md` (`steps_saved`), both additive. R13 checks them.

### Forks (settled by the owner, 2026-12-24)
1. **One default box (R10-23):** both front ends propose `DEFAULT_BOX_SIZE` [25, 30, 35], from the
   parameter table - one value, owned with the other defaults. (Rejected: the GUI picker's 20 Å
   cube, which leaves the value outside the table.)
2. **The run lock:** an OS lock on a file in the Job folder (`common/file_lock`), held for the
   run's life. It frees itself when the process dies, so an interrupted Job is rerunnable at once.
   (Rejected: a heartbeat timestamp in the run record, which needs a staleness threshold and so
   refuses falsely for a while after a crash.)

### Exit criteria checked where
- Host tier: 1-6, 8-10, through the drivers, `cli_turn`/`gui_turn` and the fakes.
- GUI tier: 7 and 8's widget limits, and the GUI half of 2 (two bridges on one Job).
- The real-data example on a throwaway stack at close.

### Open defects and triggers
- **Folded in:**
  - Issues: `.scratch/r6-findings/issues/01` (two Sessions on one Job: R9-7),
    `.scratch/r6-findings/issues/08` (upload half: R10-20), `.scratch/stage12b-findings/issues/03`
    and `.scratch/stage13-findings/issues/04` (R9-14), `.scratch/stage17-findings/issues/01` (R10-17).
  - Future Work rows whose trigger is this stage or R10-12's decision: R9-4, R9-11/27, R9-30/33/36,
    R10-21, R10-22, R10-23, R10-33/38, R10-34, R10-39/43.
- **Moved:** R9-38 to R13 (needs Stage 25's tooling). R10-13 to Stage 24 (its root is the runner).
- **Left:**
  - `.scratch/r10-findings/issues/01` (GUI write handlers catch only form errors),
    `02` (three untested state-bearing functions) and `03` (page polish): GUI handler and polish
    work that the run-rule move does not touch. Each stays open for the next GUI stage.
  - `.scratch/r6-findings/issues/04` (runner survivors): R13's mutation pass, with R9-38.
  - `.scratch/stage9-findings/issues/02`: needs a reproduction.
  - R10-35 (the harness infers `no_llm`): the trigger is `submit` reporting its reply kind, which
    this stage does not open.
  - Mutation survivors in `ui/` and `nlp_orchestrator.py`: measured at close on the functions
    that move.

### Conflicts with frozen checks (known before the acceptance-author ran)
Each follows from an owner decision, so each needs an amendment typed before `/approve-stage`
(`/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`, with characterisation 7, 8, 9, 10 and 12 where
they pin the same rows):
- **The rerun rule (R10-12/16):**
  - `tests/characterization/9/test_9_session_table_unchanged.py`:
    - `test_rerun_with_nothing_changed_the_cli_runs_every_step`
    - `test_rerun_after_a_first_run_that_did_not_complete`
    - `test_dock_with_vina_reruns_the_dock_with_every_pending_change`
  - `tests/acceptance/9/test_stage9_sessions.py`: the `interrupted_job` fixture, which uses a bare
    CLI rerun, and `test_a_smaller_rerun_after_an_interrupted_run_still_plans_its_steps`
  - `tests/acceptance/9/test_stage9_source_and_docs.py::test_the_cli_uses_core_params_only_for_the_bare_rerun`
  - `tests/characterization/8/test_8_cli_dispatch_rerun_save_unchanged.py`: two rows
  - `tests/acceptance/10/test_stage10_front_ends.py::test_a_cli_rerun_keeps_what_the_job_was_asked_to_run`
  - `tests/acceptance/10/test_stage10_session_module.py::test_a_plan_adds_the_unfinished_steps_and_never_one_the_job_was_not_asked_for`
- **Invented keys (R9-4):**
  `tests/acceptance/12/test_stage12_llm_replies.py::test_a_parameter_of_the_wrong_shape_is_left_out`
  (the `"some_other_key"` row).
- **The four-character cap (R10-17):**
  - `tests/acceptance/8/test_stage8_ligand_and_box.py::test_an_answer_that_is_not_a_component_id_is_rejected_quoted_and_asked_again` (`"HEME5"`)
  - `tests/acceptance/22/test_stage22_rules.py::test_the_cli_keeps_its_four_character_rule_through_the_shared_check`
- **"session" labels (R10-18):**
  - `tests/acceptance/8/test_stage8_save_gate.py::_gui_text`
  - `tests/acceptance/9/test_stage9_sessions.py`'s `GUI_RUNNING`
  - `tests/characterization/7`, `8` and `10`: the message rows
- **Stage 10's proxy (R10-34):** the allow-list and line-cap checks in `tests/acceptance/10`.
- **Step facts derived from the step table (R9-33):** `/amend-acceptance 6b`.

The acceptance-author confirmed every row above and added these, which the owner has not seen
(each is listed at the stop):
- **The bare rerun doing nothing breaks more Stage 9 and 10 rows than the three named:**
  `tests/acceptance/9/test_stage9_sessions.py`'s `test_a_save_after_an_interrupted_run_is_refused`,
  `test_the_steps_of_an_interrupted_run_are_planned_again_and_then_it_can_be_saved` and
  `test_a_save_from_a_second_session_during_a_run_is_refused[cli,gui]` all drive the Job with a
  bare rerun, so their hooks never fire. Characterisation 8's
  `test_a_rerun_with_no_previous_execution_is_refused` and
  `test_a_rerun_after_a_workflow_cancelled_at_confirmation_runs_every_planned_step`, and Stage 10's
  `test_record_run_keeps_the_earlier_plan`, pin the same path.
- **`RerunPlan` gains a `reason`.** Stage 10's
  `test_a_plan_is_the_steps_a_change_invalidates_in_order_and_writes_nothing` compares a whole empty
  plan. `reason` must default to `None`, so that row and `test_a_plan_is_a_frozen_dataclass` hold
  without an amendment.
- **R9-14's box rule reaches every frozen fixture whose fake LLM reply carries a box the request
  text does not hold:** Stages 11 (`test_stage11_swap_and_source.py`, `test_stage11_fallbacks.py`),
  12 (`test_stage12_front_ends.py`), 12b (`test_stage12b_front_ends.py`), 17
  (`test_stage17_ligand_folder.py`) and characterisation 12. Found by reading, not by running the
  built rule. **Settled (2026-12-24): the rule covers every reader, the initial workflow parse
  included**, so those fixtures' replies gain the numbers in their request text (an amendment per
  stage). The narrower reading - the rule only where the reply changes an existing box - was
  rejected: it leaves an invented box on the first parse unchecked, which is the same Q1 defect
  class as R9-14 itself, and the front end never asks the user, so the invented box is docked.
- **Retargeting `extract_updates_from_command_with_llm` to `read_change` is more than a rename**
  (the signature and return type differ), so the owner settled it as an amendment, not a rewire:
  the frozen rows say what they patch, and a changed signature belongs in them. It is patched by
  characterisation 9's `session_driver.CliDriver.change` (used by
  Stages 9, 10, 12 and 23), Stage 8's `stage8_support.py` and `test_stage8_failed_new.py`, and
  characterisation 8 and 10.
- **More "session" labels than R10 listed:** Stage 7's `test_stage7_guards.py` and
  `test_stage7_gui.py` (`"Deleting session..."`), and characterisation 7's "Starting docking
  session", "Redock plan was for a different session", "Session stopped." and "No active session".
- **Stage 10's source checks:** `test_stage10_source.py`'s adapter allow-list and 1,760-line cap
  are replaced by the rule check of EC3 (R10-34), so Stage 10 needs the amendment for them too.

Stage 11's `temperature == 0.1` check holds as long as the config value stays 0.1.

### Detailed design (2026-12-24, against `f523f4e`)
**Drift since the batch design (`3e84d03`):** no source file changed. One premise of fork 2 did
not hold: `common/file_lock` does not exist, and the lock that does (`common.file_io.FileLock`)
is an exclusive-create file with a 30 s staleness break, the behaviour fork 2 rejected. The run
lock is therefore a new kernel lock (`fcntl.flock` on Linux, `msvcrt.locking` on Windows), which
the OS frees when the process dies. The design absorbs this: the module is new, and the
interface (`JobAlreadyRunning`, "already running", a `.lock` file) is unchanged.

#### Seams
- **The run lock.** `common/run_lock.py`: `try_hold(path) -> Optional[RunLockHandle]` takes a
  non-blocking OS lock on one byte of the file, and `release()` unlocks and closes it. Each
  `open` is its own lock owner, so two threads of one process refuse each other as two processes
  do. `services/llm_orchestrator/job_run.py`: `JobAlreadyRunning(Exception)`,
  `RUN_LOCK_NAME = ".run.lock"` and `held_run(job_dir)`, a context manager that raises
  `JobAlreadyRunning` when another live run holds the Job. `execute_workflow` enters it first,
  before `check_services_list` and `begin_run`, so a refused run writes nothing and calls no Tool.
  The file is left in place (removing it races a waiting opener). Folder listings skip `*.lock`,
  and `discard_if_unstarted` must count it as no output (to check).
- **The one rerun rule.** `InteractiveSession.plan_rerun` reads "what has not run" from the run
  record only (`steps_to_redo`, the record's asked and done Steps), never from a hand-built
  `last_results["services_planned"]`. It returns `RerunPlan(steps, missing, reason=None)`, and an
  empty plan carries `reason` (`EmptyPlan.NOTHING_CHANGED`, `ALREADY_ALGORITHM`, `NOT_RUN_YET`)
  with its message in the Session module, so both front ends print the same words. The CLI's
  `_rerun_pending` passes only what is pending, with no `CORE_PARAMS` fallback. "dock with vina"
  when the Job is already Vina and nothing else is pending gives the `ALREADY_ALGORITHM` plan in
  both front ends. `record_run` keeps no plan of its own.
- **The CLI plans all five Steps (R10-16).** `process_workflow` runs `WORKFLOW_STEPS` whatever
  Step list the LLM gave, as the GUI's Run Docking does, and passes no `last_results=` it built
  itself.
- **The save names its Steps.** `_write_bundle_contents` records `steps_saved`: the scope's
  Steps that have output in the bundle (`dock` with `docking_results`, `visualize` with a
  converted Pose), plus the upstream Steps the run record shows completed. Both front ends' save
  replies list them by `STEP_LABELS`.
- **The parameter table.** `workflow_definition.PARAMETERS: Mapping[str, ParameterSpec]`
  (`name`, `shape`, `default`, `steps`, `llm_settable`, `prompt`). `DEFAULT_PARAMETERS`,
  `CORE_PARAMS`, `PARAM_INVALIDATION_MAP`, the readers' shape table, the allowed-field lists and
  the prompt's parameter lines are derived from it. `step_table` reads parameters through
  `with_default_parameters`, so it writes no default. The four readers keep only table keys.
- **The one change reader.** `workflow_llm_parser.read_change(user_input, *, llm, current) ->
  ParameterChange(updates, refused)`. It raises `LLMError`, and it normalises the algorithm (today
  the CLI's per-key clause). The CLI's `update_parameters` calls it, and so does the GUI chat's
  `update_parameters` with an active Job. That route is chosen in slice 4 against the frozen GUI
  rows that script `parse_followup_with_llm`'s reply (risk 2).
- **The box-number rule.** `services/llm_orchestrator/box_numbers.py`:
  `keep_typed_boxes(user_text, parameters) -> parameters`, called by all four readers after the
  table filter, as `read_copies` is today. A number counts when the text holds it as a signed
  decimal standing alone (`(?<![\w.])-?\d+(?:\.\d+)?(?![\w.])`), so the `1` of `1HSG` and the
  `7` of `6lu7` never count, and values compare as floats.
- **Floats.** `WorkflowStateManager.save_parameters_checkpoint` (the one writer of every Parameters
  checkpoint and `workflow_parameters.json`) and the GUI form write `center`/`box_size` as three
  floats, so the bundle's `docking_box.json` and `metadata.json` read floats.
- **Session rules out of the CLI.** Update validation: `InteractiveSession.change_parameters`
  checks the merged Parameters with the parser's rules and refuses (raises `ParameterRefused`,
  writes nothing) a value the GUI form refuses. The folder and files precheck becomes
  `interactive_session.local_input_problems(parameters)`. The component id goes through
  `structure_source.is_probable_component_id` inline at the CLI's three call sites.
- **Policy config.** `services/llm_orchestrator/llm_policy.json` (`temperature`, the health and
  model-list timeouts, the conversion timeout's floor and per-Pose seconds), read once by
  `llm_policy.load()`. `ui/core/upload_limits.json` (`max_file_size`, `max_files`) is read by
  `ui.core.uploads.upload_limits()`.
- **Enums.** `RunStatus` (`workflow_state_manager.py`), `IntentName` and `SaveScope`
  (`intent.py`), all `StrEnum`, so every comparison with the old strings and every JSON file stays
  as it is.

#### Build order
Each slice ends with the fast host tests of the files it touches, its spec rows and the suites
of the stages it reaches. Slices 1-3 come first: most of the 56 amended rows wait on them.
1. **Run lock** (EC2; A11-A14). Files: `common/run_lock.py`, `services/llm_orchestrator/job_run.py`,
   `orchestrator.py`, the CLI's run paths (catch `JobAlreadyRunning`, print it, report no run),
   `ui/core/run_control.process_docking_bridge` (a refused run's reply says "already running"),
   `workflow_state_manager.discard_if_unstarted`, `docs/contracts/job-folder.md`. Unit tests:
   `tests/test_run_lock.py` (two threads, a child process, release on close). Depends on: none.
2. **One rerun rule and the save's Steps** (EC1, the A17 row of EC3, fork 1). Files:
   `interactive_session.py` (`RerunPlan.reason`, `plan_rerun` from the record, `record_run`,
   `steps_saved`), `nlp_orchestrator.py` (`_rerun_pending`, `_handle_set_docking_algorithm`,
   `process_workflow`'s five Steps and `last_results`), `ui/core/run_control.plan_redock`,
   `ui/core/chat.docking_algorithm_command`, `ui/core/save_results.py`, `ui/core/box_picker.py`
   (`DEFAULT_BOX_SIZE`), `docs/contracts/saved-bundle.md`. Depends on: 1 (A11's pairs plan
   through the new rule).
3. **The parameter table** (EC4 apart from `read_change`; A19-A22, A24). Files:
   `workflow_definition.py`, `workflow_llm_parser.py` (derived shapes, filter, prompts),
   `step_table.py`, `workflow_parser.py`'s fill loop, `intent.py`, `llm_adapters.py`, `llm_policy.json`
   with its loader. Depends on: none.
4. **`read_change`** (A23). Files: `workflow_llm_parser.py`, `nlp_orchestrator.py`
   (`_handle_update_parameters`), `ui/core/chat.py`. Depends on: 3.
5. **The box-number rule** (EC5; A25-A27). Files: `box_numbers.py`, the four readers. Depends
   on: 3.
6. **Floats and component ids** (EC6; A28, A29). Files: `workflow_state_manager.py`,
   `ui/core/form.py`, `nlp_orchestrator.py`, `GLOSSARY.md` (**Structure source**). Depends on: 2
   (A28 saves through the new save).
7. **Session rules out of the CLI** (the rest of EC3; A15, A16, A18). Files:
   `interactive_session.py`, `nlp_orchestrator.py`, `workflow_parser.py` (no Revision write: its
   `persist` path goes, and its callers write through the Session module). Depends on: 2, 4.
8. **The smells** (EC9; A33-A37). Files: the enums, `orchestrator.py` (a typed `state_manager`,
   no `isinstance` gate), `services/llm_orchestrator/__init__.py` (no adapters), one table of
   save refusals, Step facts and the path model from their tables. Depends on: 7.
9. **Words and uploads** (EC7, EC8; A30-A32). Files: the GUI strings in `ui/`, `ui/core/` and
   `ui_nice/`, `tests/nicegui_harness.py`'s helpers where a label changes, `ui/core/uploads.py`,
   `ui/core/upload_limits.json`, `ui_nice/setup_tab.py`, the CI `gui-tier` list and CLAUDE.md's
   GUI-tier command (they add `tests/acceptance/23/test_stage23_gui.py`). Depends on: none. Run
   the GUI tier in the UI test image.
10. **R10-14 and the docs** (EC10; A38). Files: `docs/stages/R10/stage.md`, the plan's Future Work
    (a recorded docking seed), `docs/architecture.md` for the new modules. Depends on: none.

#### Risks
1. **The run lock on Windows.** `msvcrt.locking` locks a byte range per handle, and the file must
   stay open for the run's life. A Ctrl+C has to release it (the `with` block's exit), and a
   killed process releases it through the OS. A13 checks both on the host. The GUI tier runs on
   Linux (`flock`).
2. **`read_change` in the GUI.** Today the GUI chat reads a change with `parse_followup_with_llm`
   (a `services_add` + `parameters` reply), which the frozen GUI rows script. If routing the
   chat's `update_parameters` through `read_change` reddens a frozen row, the fallback is to call
   `read_change` from the GUI's Session-command path only (the "set …" command), leaving the
   follow-up parse as it is, and to record that. A change to a frozen row is not an option
   without `/amend-acceptance`.
3. **The derivation scans (A21, A22).** They read string constants, so a prompt line built from
   the table must not keep a default or a run of three parameter names in a literal. The prompt
   is assembled from `ParameterSpec.prompt` at import time.
4. **The 56 amended rows.** They are spread over ten stages. Each slice runs the suites it
   reaches, and the full host suite runs before close. The baseline of reds before the build is in
   Working notes.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/23/`
- Characterisation: none new. The behaviour that changes is already pinned by Stages 7-10's
  characterisation, which the amendments update. The structural moves (R9-8, R10-21, R9-30/33/36)
  are covered by the existing Stage 9/10 suites staying green, apart from the amended rows.
- Port contract suite: none (no new port).
- Eval set: none. The LLM readers' prompts change only in their parameter text, which is derived
  from the table; the box-number rule is deterministic code checked with a fake LLM.

## Working notes
- 2026-12-23, owner: R9-4, R9-7, R9-8 and R9-14 as (a).
- 2026-12-24, owner: R10-12 and R10-16 as the GUI-style rule; R10-13, R10-14, R10-15, R10-17 and
  R10-18 as recommended; R10-20's uploads in this stage. R10-19 moved to Stage 25. Stage 23 stays
  one stage (not split).
- 2026-12-24, owner: both forks settled as recommended - `DEFAULT_BOX_SIZE` [25, 30, 35] for both
  front ends, and an OS lock on a file in the Job folder. Retargeting
  `extract_updates_from_command_with_llm` to `read_change` is an amendment, not a rewire.
  R9-14's box rule covers every reader, the initial workflow parse included, so Stages 11, 12, 12b
  and 17 and characterisation 12 are amended too.
- 2026-12-24, from the ten amendment authors (`/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`):
  EC1 now states the empty-plan reply and that the command reports no run; EC4 says the drop rule
  filters on table membership, not `llm_settable`; EC5 says the rule guards a reader's result, not
  the Job's stored box, and covers a repeated number and an empty box; EC6 fixes the CLI's inline
  route to the shared check; EC9 gains the derivation scan and the GLOSSARY sweep; the run lock's
  name ends in `.lock`; and `read_change` reads today's `{"parameter_updates": {...}}` reply. Each
  was a gap a frozen suite would have fallen into, not a change of scope.
- 2026-12-24, build: baseline before slice 1 (full host suite at `4390248`): 152 failed, 8,294
  passed. 94 are this stage's spec rows; 56 are the amended rows of Stages 7, 8, 9, 10, 12 and 22
  and characterisation 7-10 that this build owes; 2 are Stage 24's (characterisation 12b's
  empty-`ligand_paths` refusal, 16's empty conversion). The fast check per slice is the suites a
  slice reaches, compared with that list.
- 2026-12-24, slice 1 (run lock) done: `common/run_lock.py` (kernel lock),
  `services/llm_orchestrator/job_run.py` (`JobAlreadyRunning`, `held_run`, `.run.lock`), held by
  `execute_workflow` after `check_services_list`, which writes nothing. The CLI's rerun catches the
  refusal and reports no run. The GUI shows it through the bridge's error ("Workflow failed: Job …
  is already running"). The "failed" there is wrong, but changing the bridge's interface would
  ripple into the GUI-tier fakes; polish for the next GUI stage. A13's CLI half waits on slice 2
  (a CLI opened on a Job whose only run is still going says "No previous workflow execution").
- 2026-12-24, slice 2 (one rerun rule) done. `plan_rerun` takes what a run did and its status
  from the Session's last result, else the Job's merged `workflow_results.json`, else the run
  record's latest run. It takes what that run was asked for from a recorded plan, else the record's
  latest run, else every Step, and nothing is left after a completed run. When the record can say
  what is pending, the record decides and the Session's set follows it (A17). An empty plan carries
  `EmptyPlan` (`NOTHING_CHANGED`, `NO_STEP_AFFECTED`), and each front end words it: the GUI keeps
  its frozen "No parameter changes detected — nothing to redock.". Stage 10's frozen table still
  sets `last_results` by hand (with `services_planned`), so the Session's own result is read first;
  the CLI no longer writes that key. The after-`new` activations moved into `NewJob`
  (`activate_declined`, `activate_ran`), because A18 forbids a `last_results=` argument in the CLI.
  The CLI still reads `workflow_results.json` itself after a run that raised (frozen Stage 14 row:
  the CLI imports from `workflow_results`). The GUI's "dock with vina" says "already" when the form
  already selects it. The picker's placeholder is `DEFAULT_BOX_SIZE` (fork 1). `steps_saved` comes
  from the merged `services_executed` and the scope (the fake Tools write no visualization files,
  so the bundle's folders cannot say), and the saved-bundle contract is 1.1.0. Spec set: 52 passed,
  65 failed. Slice 3 followed.
- 2026-12-24, slice 3 (one parameter table) done. `workflow_definition.PARAMETERS` holds one
  `ParameterSpec` per Parameter (`Shape`, Steps, LLM-settable, prompt line with its default
  formatted in, since A21 reads the finished text). `DEFAULT_PARAMETERS`, `CORE_PARAMS`,
  `LLM_SETTABLE`, `PARAM_INVALIDATION_MAP` derive from it (old values compared equal before the
  switch), and so do the readers' shape table, the allowed-field lists and the request prompt's
  parameter lines (`{PARAMETER_LINES}`, `{SCALAR_FIELDS}`). The readers keep table keys only.
  `step_table`'s Steps read through `with_default_parameters`. `workflow_parser`'s fill loop
  already read the table through `get_default_parameters`. `temperature`, the provider timeouts and
  the pose-conversion timeout come from `services/llm_orchestrator/llm_policy.json`
  (`llm_policy.policy()`, which names the file when it is malformed). The full host suite showed no
  new failure apart from two the slice-1 commit had missed (an assertion-free test, `job_run` absent
  from two import-linter contracts), fixed here; 39 owed rows still red.
- 2026-12-24, slice 4 (`read_change`) done. `workflow_llm_parser.read_change(user_input, *, llm,
  current) -> ParameterChange(updates, refused)` raises `LLMError`, gives the LLM the Job's table
  Parameters, and moves an algorithm no Tool runs into `refused`. The CLI's `set …` calls it and
  prints the provider's failure ("Could not read that change, so nothing changed: …"). The GUI
  calls it from `parse_message(..., change_command=True)`, which the drawer passes for an
  `update_parameters` message during an active Job (`chat.reads_a_change`); a refused algorithm is
  passed on as the LLM gave it, so `apply_parsed_message`'s "not recognised" line names it. Every
  other follow-up keeps `parse_followup_with_llm` (risk 2's fallback was not needed: the frozen
  rows drive `parse_message` without the flag). `extract_updates_from_command_with_llm` stays as
  one of the four readers, still swallowing `LLMError` (frozen Stage 11 row). Reached suites: no
  new failure; 28 owed rows still red.
- 2026-12-24, slice 5 (the box-number rule) done. `services/llm_orchestrator/box_numbers.py`:
  `keep_typed_boxes(user_text, parameters)` drops a `center`/`box_size` holding a number the text
  does not, sign included; it is called through `workflow_llm_parser._read_parameters` (shape
  filter, then the rule) by all four readers and `read_change`. Two choices within the design:
  (1) the rule judges numbers only, not shape: a typed `[1.5]` or `[1, 2]` is passed on for the
  parser to name (frozen Stage 12 and characterisation 12 rows; a first version that dropped
  non-triples reddened them); (2) an `x`/`×` between two numbers and an `Å` after one separate
  them as a space does, so a typed `20x20x20` or `20Å` box is kept (the design's regex alone
  would drop it); letters inside an id (`1HSG`, `6lu7`) still never count. Open: characterisation
  14's four failed-run rows dock an untyped box and are red; they need `/amend-acceptance 14`
  (`.scratch/stage23-findings/issues/01`).
- 2026-12-24, slice 6 (floats, component ids) done. `save_parameters_checkpoint` stores a box of
  numbers as floats (`_box_as_floats`; anything else is left for the parser to name), so every
  Parameters checkpoint, `workflow_parameters.json` and the bundle files read the same from both
  front ends; the GUI form already wrote floats, so `ui/core/form.py` is unchanged. The CLI calls
  `is_probable_component_id` inline (its 4-character wrapper is gone), so `A1I98` is an id at the
  ligand question and in a request; `docs/LLM_ORCHESTRATION.md` and GLOSSARY's **Structure
  source** say so.
- 2026-12-24, slice 7 (Session rules out of the CLI), the part a frozen row allows, done.
  `InteractiveSession.change_parameters` raises `ParameterRefused` (writes nothing) for a changed
  value the parser's own value rules call invalid: the algorithm, the box (`common.docking_box`'s
  words), a protein id when no protein file is set. A missing value is not refused (a Rerun names
  it, characterisation 10), and whether a file or folder exists is the precheck's:
  `interactive_session.local_input_problems(parameters) -> [InputProblem(key, path, reason)]`,
  which the CLI words with its flag names. The CLI's dispatcher prints a refusal as it prints a
  `SourceError` and halts the chain. Not done: the parser's `persist` path. Characterisation 12's
  `test_an_update_merges_normalises_and_persists` pins it, against A37
  (`.scratch/stage23-findings/issues/02`). **Owner decision 2026-12-24:** amend both conflicting
  sets (`/amend-acceptance 14 12`: characterisation 14 types the box into its request,
  characterisation 12 drops the persistence half); until the command, those rows and A37 stay
  red, and slices 8-10 go on.
- 2026-12-24, slice 8 (the smells) done but for the `isinstance` gate. `RunStatus`
  (`workflow_state_manager.py`) and `IntentName`, `SaveScope` (`intent_names.py`, not `intent.py`
  as designed: the LLM classifier in `workflow_llm_parser.py` names them too, and `intent.py`
  imports that module, so `intent.py` would be a cycle; `intent.py` re-exports them), all
  `StrEnum`, so files and comparisons are as before. Recognition and the classifier give members.
  `state_manager` is typed in the orchestrator and the parser (the parser's under
  `TYPE_CHECKING`). The package exports no adapter class (nothing imported one through it). Kept:
  the orchestrator's `isinstance` gate before the run record. Without it 26 Stage 6b rows fail,
  because the frozen `SpyStateManager` has no run-record methods (`.scratch/stage23-findings/
  issues/03`). **Owner decision 2026-12-24:** add 6b to the amendment
  (`/amend-acceptance 14 12 6b`). Save refusals and Step facts already had one home (their rows
  pass).
- 2026-12-24, slice 9 (words and uploads) done. Every user-visible GUI string that called a Job a
  "session" says "Job" (52 strings in `ui/`, `ui/core/`, `ui_nice/`; tab "Jobs", "Job Viewer",
  "Compare Jobs", "Job Log", "Job History", "Failed Jobs", "New Job", "Save Job"); element marks
  (`new-session`, `session-log`, ...) and identifiers are unchanged, so no frozen row's selector
  moved. The PyMOL `session.pml` download is labelled "Download the PyMOL scene (.pml)"
  (`results_view.download_label`): the frozen GUI row reads every shown text. The user docs'
  label names follow (GUI_GUIDE, GETTING_STARTED, ...); their prose still says "session" in
  places (Future Work below the close). Uploads: `ui/core/upload_limits.json` (100 MiB a file,
  1,000 files a drop, the CLI's ligand-file cap), `upload_limits()`, `UploadRefused` (a
  `ValueError`, so the setup tab's existing handler shows it), `save_uploads(files, upload_dir)`
  refusing a drop before writing; the widgets set `max_file_size`/`max_files`. A "use …"/"set …"
  message during an active Job now goes through `read_change` in the GUI too, so the GUI test that
  scripted `parse_followup_with_llm` for one patches `read_change`. CI `gui-tier` and CLAUDE.md's
  GUI command list `tests/acceptance/23/test_stage23_gui.py`. GUI tier (image `r12`, working tree
  mounted): 296 passed.
- 2026-12-24, slice 10 (R10-14 and the docs) done. R10's real-data criterion reads "identical
  Revisions, identical inputs and identical derived files", with the Poses exempt (unseeded
  docking); the plan's Future Work has the recorded-seed row; `docs/architecture.md` names
  `run_lock`, `job_run`, the parameter table, `read_change`, `box_numbers`, `llm_policy`,
  `intent_names` and the upload limits. All ten slices are built. Next: the close checks (full
  host suite, chemistry/receptor tiers, the Linux run-lock test, lint-imports, gitleaks), then
  /close-stage 23. Still red until the owner's `/amend-acceptance 14 12 6b`: characterisation
  14's four failed-run rows, A35's gate half and A37 (issues 01-03).
- 2026-12-24, close. Two Stage 9 rows failed in the GUI only (`a_save_after_an_interrupted_run_is_refused[gui-*]`):
  the GUI's reopen refreshes the Session's pending set from the run record, which keeps a change
  pending until a run of it ends. Changing the record (an un-ended run "takes over" its change)
  broke the frozen Stage 9 record row, so the rule is the Session's: it leaves out keys the
  un-ended run started with and was asked to redo (`d239c2e`). Mutation testing found the lock
  file created as 0o644 under umask 022, which a GUI (uid 1000) cannot open after a root CLI made
  it; fixed (`e7520ce`). The real-data run found issue 04 (a first CLI request starting with
  "dock" is read as a rerun command), which predates the stage.
- 2026-12-24, after `/amend-acceptance 14 12 6b` (`cb587cb`, `86e6ac0`, `f57dd08`) and its
  re-freeze: `5b39efe` removed the parser's persist path (`update_parameters` takes no `source` or
  `persist`; the CLI writes the clarification answers and the ligand search as Revisions through
  `NewJob.save_parameters`) and the orchestrator's `isinstance` gate. `set_state_manager` stays:
  the frozen Stage 12b row `test_update_parameters_refuses_a_repeat_without_co_dock` calls it
  (issue 05). Full host suite: 3 failed (characterisation 12b and 16, owed to Stage 24; Stage
  19b's tracker-status check, from an issue status this session wrote, fixed with the issue
  updates); GUI tier 296 passed.

## Close report (2026-12-24)

**Addendum 2026-12-24, after the re-freeze of 14 12 6b:** A35 and A37 pass (`5b39efe`);
`tests/acceptance/23` has no failure left. The full host suite at `5b39efe`: `3 failed, 8534
passed, 399 skipped, 261 deselected`: characterisation 12b and 16 (Stage 24) and Stage 19b's
tracker-status check, which a `ready-for-agent` status written after close reddened; the issue
updates that follow set `fixed`. The tables below are as at close.

**Real data after `5b39efe` (2026-12-25):** images `s23b` built from `3465178`, throwaway stack,
local Ollama `gemma3:4b`, CLI in the stack's `script-runner`.
- `Download 1HSG and MK1, prepare and dock`, answered `center 13 22.5 5.5, box size 20 20 20`:
  completed; Revisions `1 initial_parse`, `2 user_clarification`, then the five Step states; the
  run record's `parameters_revisions` is `[2]`; latest box `[13.0, 22.5, 5.5]` / `[20.0, 20.0, 20.0]`.
- `Download 1HSG, prepare and dock with center 13 22.5 5.5 and box size 20 20 20`, answered
  `adenosine triphosphate`, candidate 1 (ATP): completed; Revisions `2 user_clarification`,
  `3 ligand_search`; the run record names Revision 3. ("aspirin" and "indinavir" find nothing:
  the search matches `chem_comp.name`, as `docs/LLM_ORCHESTRATION.md` says.)
- GUI (`ui:s23b`, headless, two tabs): tab B told "Job failed: Job job_20261225_085603_499fc0 is
  already running; …"; the run record holds A's two completed runs (Revisions `[1]`, `[7, 8]`).
- Found: answering only the centre question with `13 22.5 5.5` set the box size to the same
  numbers (issue 06, predates the stage).

**Delivered:** A Job now runs once at a time: an OS lock on `.run.lock` refuses a second run from
any thread, tab or process before anything is written, and dies with its process. Both front ends
plan a Rerun by one rule in the Session module (an empty plan says why), read a parameter change
with one reader (`read_change`), drop a box holding a number the user did not type, store the box
as floats and take component ids of 1–5 characters. The Session refuses an invalid change and owns
the input precheck. Parameters, defaults and policy values each have one home (`PARAMETERS`,
`llm_policy.json`, `upload_limits.json`), run status, intents and save scopes are enums, the GUI
calls a stored run a Job, and uploads have size and count limits.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `8 failed, 8528 passed, 399 skipped, 261 deselected in 1114.79s` (at `e7520ce`). The failures are
all known and none is this stage's to fix without the owner: A35's gate half and A37 (Stage 23) and
characterisation 14's four failed-run rows wait on `/amend-acceptance 14 12 6b` (issues 01–03);
characterisation 12b's empty-`ligand_paths` row and 16's empty conversion are Stage 24's. Spec
tests: `tests/acceptance/23` → `2 failed, 115 passed, 1 skipped` (the skip is `test_stage23_gui.py`, which needs NiceGUI and passes in the GUI tier) (no characterisation, contract or eval set). GUI tier
(`mcp-docking-ui-test:r12`, working tree mounted): `296 passed`. Chemistry tier: 244 passed, 1
failed (characterisation 3's unreadable SDF record, R11-4, Stage 24's; `services/ligand_preparer`
unchanged). Receptor tier: 108 passed. Linux run lock (`mcp-docking-base-test:r12`,
`tests/test_run_lock.py` and `test_stage23_one_run.py`): 17 passed. Lint: ruff passes in
pre-commit; types: `pre-commit run mypy --all-files` passes (baseline 0); architecture:
`lint-imports` → `Contracts: 8 kept, 0 broken`, no `ignore_imports` line.
**Rewires:** none · **Harness:** `git diff --stat stage-23-start..HEAD -- tests/harness` → none ·
`harness-ok` lines: the 25 from earlier stages, none added.
**Build mode:** in this session · main-session compactions: 1 (not measured otherwise).
**Mutation testing:** `tools/mutate.sh --tag r12` on the stage's new modules (`common/run_lock.py`,
`job_run.py`, `box_numbers.py`, `llm_policy.py`, `intent_names.py`, `ui/core/uploads.py`), from a
scratch copy of the runner that also leaves out the three known-red characterisation files (12b,
14, 16), since mutmut refuses to start on a red baseline → first run 206/264 killed (78.0%);
after the new tests, the files concerned 221/249 (88.8%). Not covered (budget): the stage's
changes inside the large files (`interactive_session.py`, `workflow_llm_parser.py`,
`workflow_definition.py`, `workflow_state_manager.py`, `nlp_orchestrator.py`, `ui/`), whose whole
files take hours (R9-38, R10-50; R13 with Stage 25's tooling). Triage: 35 survivors in changed or
named functions; killed by new tests: 29 (`llm_policy` boundaries and texts, the upload limits'
boundaries and texts, `save_uploads` writing a drop, `JobAlreadyRunning.job_id`), and one led to a
real fix (the lock file's mode, below). Equivalent: 6 — `try_hold`'s open mode ×2 (the `chmod`
after creation decides it), `os.close(None)` in the branch for a lock call that raises (no test
makes the OS lock call raise), `llm_policy.load`'s `encoding` ×2 (UTF-8 is the container's
default; the host test reads a UTF-8-only character), and `typed_numbers`' `or "XXXX"` (no digits).
Elsewhere: 23 in `uploads.py`'s older functions (`apply_*`, `clear_*`, `save_upload`'s name and
temp-folder lines), counts only.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| Characterisation 14's failed-run rows dock a box the user did not type | `tests/characterization/14` | full host suite, 4 failed | amend: type the box in the request | `.scratch/stage23-findings/issues/01` (owner chose `/amend-acceptance 14 12 6b`) |
| Characterisation 12 pins `WorkflowParser` writing a Revision, against A37 | `tests/characterization/12`, `workflow_parser.py` | A37 red | amend, then drop the parser's persist path | issue 02 |
| Stage 6b's frozen fake has no run-record methods, so the `isinstance` gate stays, against A35 | `orchestrator.py` (the recorder gate) | 26 Stage 6b rows red without it | amend 6b's fake, then remove the gate | issue 03 |
| A first CLI request starting with "dock" is read as a rerun command and refused before a Job | `intent.py` `deterministic_intent`; `nlp_orchestrator.py` | real-data run | `/approve-fix` after triage; predates the stage | issue 04 |
| The GUI words a refused run "Job failed: Job … is already running" | `ui/core` bridge error path | headless GUI check | next GUI stage | Future Work |
| The user docs' prose still says "session" for a stored Job in places | `docs/GUI_GUIDE.md`, `docs/GETTING_STARTED.md` | docs sweep | next docs pass | Future Work |
| `tools/mutate.sh` cannot leave out known-red rows, so a red owed row blocks mutation testing | `tools/mutate.sh` | mutmut's clean run failed | Stage 25's tier manifest (R12-21) | Stage 25 scope (R12-21) |

Fixed in this stage and closed: `.scratch/r6-findings/issues/01` (`1af93bb`),
`stage12b-findings/03` and `stage13-findings/04` (`36f4807`), `stage17-findings/01` (`fe34396`);
`r6-findings/08`'s upload half (`e6978e6`; the preparer calls remain open). Bugs found at close
and fixed with a regression test: the GUI's pending set after an interrupted run (`d239c2e`,
`tests/test_interactive_session.py`), the lock file's mode (`e7520ce`,
`tests/test_run_lock.py::test_the_lock_file_another_uid_runs_the_job_as_can_open`).

**3. Docs updated:** `docs/architecture.md`, `docs/LLM_ORCHESTRATION.md`, `docs/GUI_GUIDE.md`,
`docs/GETTING_STARTED.md` and the other label pages (slice 9), `docs/stages/R10/stage.md` (R10-14),
`CLAUDE.md` (GUI tier list), `docs/plan.md` (Future Work: 10 rows resolved by this stage removed,
R9-30/33/36 narrowed to R9-36's rest, R10-39/43's trigger moved to R13, the recorded-seed row and
two new rows) · pre-existing drift fixed: the orchestrator comment that read as a Revisit pointer ·
GLOSSARY: **Run lock** (new), **Pending Parameters** and **Rerun** (the un-ended run's Steps),
**Structure source** (1–5 characters).

**4. Acceptance run sheet:**

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A37 (manual half) | The baseline is ≤ 0 and `.importlinter` has no `ignore_imports` line. mypy passes; lint-imports keeps every contract with 0 broken. | `pre-commit run mypy --all-files` → Passed; `lint-imports --no-cache` → `Contracts: 8 kept, 0 broken`; `.importlinter` names `ignore_imports` only in its ratchet comment. The automated half of A37 (`test_the_workflow_parser_writes_no_revision`) is red until issue 02's amendment. |

Executable acceptance tests: `python3 -m pytest tests/acceptance/23` → `2 failed, 115 passed, 1 skipped` (A35's gate half and A37's parser half, issues 02 and 03) ·
acceptance files unchanged since approval: yes.

**5. Real-data example:** a throwaway stack on the `s23` images (`tools/stack_harness.py up --tag
s23`), local Ollama `gemma3:4b`, 1HSG with MK1.
CLI (`script-runner`, `python nlp_orchestrator.py -i --verbose low`, answers on stdin):
```
📝 Input: Download 1HSG and MK1, prepare and dock with center 13 22.5 5.5 and box size 20 20 20
  Docking Center: [13.0, 22.5, 5.5]
  Box Size: [20.0, 20.0, 20.0]
✅ WORKFLOW COMPLETED SUCCESSFULLY            (all five Steps, 1 docked)
🧬 [job_20261224_194134_a54191] > No parameter changes since the last run — nothing to rerun.
🧬 [job_20261224_194134_a54191] > Docking algorithm: Vina (Monte Carlo)
Rerun plan:
  1. Run docking
  2. Generate visualization
Partial rerun status: completed
🧬 [job_20261224_194134_a54191] > Docking algorithm is already Vina (Monte Carlo).
No parameter changes since the last run — nothing to rerun.
✅ Saved bundle 's23-trial' (scope: all)
   Steps saved: Get input files, Prepare ligands, Prepare protein, Run docking, Generate visualization.
docking_box.json: {"center": [13.0, 22.5, 5.5], "box_size": [20.0, 20.0, 20.0], "source": "parameters_snapshot", …}

📝 Input: Download 1HSG and MK1, prepare and dock with center -12, 5, 3 and box size 20 20 20
  Docking Center: [-12.0, 5.0, 3.0]
Execute this workflow? [Y/n]: Workflow cancelled.
```
The stage file's wording "dock MK1 into 1HSG at -12, 5, 3" is refused before a Job in `-i` mode
(issue 04, older than the stage); worded as a download request, the sign is kept.
GUI (the throwaway `ui` on `s23`, two headless Chromium contexts, `mcr.microsoft.com/playwright/python:v1.55.0-noble`):
tab A ran the Job (1HSG/MK1, box 20 Å) and then a Redock after a centre change; tab B loaded the
same Job from the Jobs tab, changed the centre and pressed Run Docking while A's Redock docked:
```
B was told: Job failed: Job job_20261224_200020_c439d7 is already running; wait for that run to end, or stop it, then try again.
run_record.json: 1 completed [get_input_files, prepare_ligands, prepare_protein, dock, visualize]; 2 completed [dock, visualize]
```
Not run live: a GUI save to compare its `docking_box.json` with the CLI's (the Stage 9/10 parity
rows and A10 check it on fake Tools); the owner's try on real data covers it.

**6. Secrets scan:** gitleaks 8.18 `detect --log-opts="stage-23-start..HEAD"` → no leaks found; the
diff grep hits only the GLOSSARY's **Shared secret** entry, a Future Work row, `tok` variables and
a test's `secret-token-123` placeholder. `.gitignore` covers `.env` and `ui_settings/`.

**7. Commits in this stage:**
```
<the close commit, docs(23): close>
e7520ce fix(m2): the run lock file opens for every uid
c0b8b7f style(m2): the run-record gate comment names no stage
d239c2e fix(m2): a change an interrupted run took over is not pending in the Session
6dd7898 docs(23): relax R10's real-data criterion, record the seed gap, map the new modules
e6978e6 feat(m3): the GUI calls a stored run a Job, and uploads have limits
51f915d refactor(m2): run status, intents and save scopes as enums; typed state manager
0ffe86a feat(m2): the Session refuses an invalid change, and owns the input precheck
fe34396 feat(m2): the same box from both front ends, five-character ids in the CLI
36f4807 feat(m2): a box the user did not type is asked for again
388a04b feat(m2): one reader of a parameter change
442ea96 feat(m2): one parameter table
012c70c feat(m2): one rerun rule for both front ends
1af93bb feat(m2): one run of a Job at a time
4390248 docs(23): detailed design
```
Status: CLOSED (batch 23 24 25 → R13; stop after close)
