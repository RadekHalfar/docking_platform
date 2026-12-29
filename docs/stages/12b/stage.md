# Stage 12b — Copies of a ligand dock

Status: DONE (2026-12-09)
Acceptance amended 2026-12-28: the front-end parity check (A21) sets the minted `seed` aside beside `output_dir` and `run_id` before comparing the two `run_docking` requests — Stage 27 mints a search seed per run, so no two runs of one command carry the same one, and the seed is not a Parameter either front end chooses. Every other key must still match exactly, and three assertions were added: each request carries a `seed`, an `int` above zero (owner, `/amend-acceptance 12b 13`). Status stays DONE.
Acceptance re-frozen 2026-12-29 (`/approve-stage 12b 13`)
Acceptance amended 2026-12-16: tool calls put every path in one work folder, the results-view checks pass the output base, the folder-refusal check's folder lies under the output base and the assembly-id case uses `ATP-1`, for Stage 17 (`/amend-acceptance 1 6 6b 12b 13`)
Acceptance re-frozen 2026-12-16 (`/approve-stage 1 6 6b 12b 13`)

Design approved 2026-12-09 (owner, no notes; the open question's "cap's default of 8" corrected to 4, matching EC4 and the frozen checks).

Acceptance amended 2026-12-09: `test_co_dock_travels_with_the_other_parameters` ran the Workflow without a state manager, so no Parameters could be saved; it now drives the Workflow as a front end does (a `WorkflowStateManager` for the Job folder) and also requires the run to complete (row A7).

Design re-approved 2026-12-09 (owner, no notes): the amended acceptance and the proposed EC11 change below (read copies and co-docking from the request's words after the LLM reply).

Acceptance amended 2026-12-09: EC11's eval set runs on MetaCentrum's `gemma4` (e-INFRA CZ gateway, free for academic users) instead of the local `gemma3:1b`, on the owner's instruction ("you can use larger model with metacentrum. Test again"); cases, threshold and grading unchanged; the scorer reaches only that gateway or a local server and never prints the token. Measured: `gemma3:1b` 9/12, `gemma4` 12/12; the amended eval passes.
Acceptance amended 2026-12-14: the Workflow, Step 1 and dock-timeout checks build on `harness.orchestrator` with a port-shaped fake (`RecordingTools`, now also recording each call's timeout) or `harness.fake_tools`, the throwaway-stack checks use `harness.stack_call` and `harness.stack_headers`, and the GUI fixture's bridge stand-in takes any arguments ("Harness needed" in acceptance.md), so Stage 13's changes touch only the harness; no check changed meaning (owner, /amend-acceptance 12b).
Acceptance amended 2026-12-24: five CLI fixtures' request texts carry the box their fake reply holds, derived from `stage12_support.BOX` by a local `asking()` helper, so the co-docking and parity rows reach what they check instead of stalling on a box question (R9-14, Stage 23 EC5). Nothing removed or loosened, and the empty-ligand-list rows are left to Stage 24's own amendment (owner, `/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`). Status stays DONE.
Acceptance re-frozen 2026-12-24 (`/approve-stage 6b 7 8 9 10 11 12 12b 17 22`)
Acceptance re-frozen 2026-12-14 (owner, /approve-stage 12b).
Acceptance amended 2026-12-24: a dock asked for no ligand takes Stage 24's EC3 rule. `test_an_empty_ligand_list_is_refused_by_a_message_naming_ligand_paths` requires a refusal whose message names the empty `ligand_paths` and no process started, in place of today's message that named nothing. Red until Stage 24 is built. (owner, `/amend-acceptance 3 4 6b 12b 16`). Status stays DONE.
Acceptance re-frozen 2026-12-24 (`/approve-stage 3 4 6b 12b 16`)

Design re-approved 2026-12-09 (owner, no notes), with EC11 on MetaCentrum `gemma4`.

Kind: **feature** · Modules: M1 (docking runner, ligand preparer) and M2 (orchestrator), M3 (both
front ends) · Requested by the owner 2026-12-08, while Stage 12 was designed

## Goal
"Dock 6lu7 with two ATP" docks two copies of ATP together in one Docking box, and says so: the
affinity it reports is the assembly's, not one copy's. Today the LLM prompt asks for
`['ATP', 'ATP']`, the source gate refuses it and the docking runner would refuse the repeated stem.

## Scope
- In: what copies mean for a run — in preparation, docking, poses, results and Comparison; a
  `co_dock` parameter on `run_docking` and through both front ends; lifting Stage 12's refusal of
  repeated `ligand_ids` exactly where co-docking is asked for.
- Out: anything else about multi-ligand docking — no feasibility check that the copies fit the box,
  no per-copy affinity decomposition, no co-docking of a Ligand folder, no repeats of a run
  (docking the same ligand n times separately to see the search's spread).

## Exit criteria
- **EC1. Copies dock together.** A run whose `ligand_ids` name one ligand twice with `co_dock`
  set makes exactly one `run_docking` call and exactly one Moldina invocation, with both prepared
  paths on one `--ligand` flag. Its dock result holds exactly one entry, with
  `ligand_id: "complex_2xATP"`, `ligand_ids: ["ATP", "ATP"]`, `co_dock: true`,
  `affinity_scope: "assembly"`, one `best_affinity` and one pose file.
- **EC2. Repeats are allowed only for co-docking.** With `co_dock` unset or false, repeated
  `ligand_ids` are still refused in every place Stage 12 refuses them (parser, Session,
  Step 1, both front ends), and the message names co-docking as the way to dock copies. With
  `co_dock` true they pass all four, and no Revision is written by a refusal.
- **EC3. Screening is untouched.** `co_dock` defaults to false; a run with distinct ligands and no
  `co_dock` docks one invocation per ligand, one result entry each, exactly as before
  (characterisation green). `co_dock` true beside `ligand_folder` is refused by the one source
  rule, in the CLI and in the GUI form.
- **EC4. A bounded assembly.** A co-dock call with more ligands than `MAX_CO_DOCK_LIGANDS`
  (checked-in default 4, bounds 2–16) is refused as `-32000` before any file is written, naming the
  count and the limit; an out-of-bounds value of the variable stops the service at startup with the
  variable named. The default is 4 because four copies of ATP already overflow a 24 Å box (−0.1
  kcal/mol, measured) and because the time budget below allows four copies of the default PSO search
  inside a one-hour tool limit.
- **EC5. A copy is prepared once.** The download request names each distinct ligand once, in
  first-appearance order, and the preparer is given each distinct input once — no "would overwrite
  the prepared ligand" refusal, no second preparation of the same file — while the dock call
  receives the prepared path once per copy.
- **EC6. Poses carry every copy.** `convert_docked_poses` on a co-docked pose file writes
  `complex_2xATP_poses.{sdf,pdb,mol2}` in which every pose record holds both copies (two fragments,
  one record per mode), and the GUI's pose viewer and pose downloads offer that one entry.
- **EC7. An assembly affinity is never mistaken for a ligand's** (Q1). The Results view labels a
  co-docked row as the assembly of its copies, and a Comparison that includes a job with
  assembly-scope affinities carries a warning line naming those jobs, in the GUI and in the CLI.
- **EC8. Front-end parity** (Q3). The same request through the chat/CLI path and the same choice in
  the GUI form produce the same `co_dock`, the same refusals and the same `run_docking` request.
- **EC9. A co-dock call is not cut off.** `docking_timeout_seconds` gives a co-dock call one
  invocation's budget with no parallelism credit, scaled as the two searches were measured to
  scale: `max(300, per_ligand × n²)` for the PSO default and `max(300, per_ligand × n³)` for Vina,
  so the measured two-copy Vina run (1008 s) sits inside its budget (1920 s) where today's
  per-ligand rule would cut it off at 480 s, and four PSO copies get 1920 s against a measured 28 s.
  The measured growth is recorded in `docking_timeout_seconds`' docstring and in
  `docs/MOLDINA_DOCKING.md`. A co-dock budget larger than the service's own
  `MAX_JOB_RUNTIME_SECONDS` is reported to the caller as the reason the call cannot be made, not
  discovered as a timeout mid-run.
- **EC10. Documents say the rule.** The `run_docking` contract, the job-folder contract's filenames,
  `docs/BATCH_DOCKING.md`'s "never batched" paragraph, `docs/MOLDINA_DOCKING.md`, the LLM prompt
  documentation and GLOSSARY's new terms all state when ligands are docked together and what the
  affinity then means; `python3 tools/check_contracts.py` and the CI guard stay green.
- **EC11. The parser really reads "two ATP"** — on MetaCentrum's `gemma4` (e-INFRA CZ gateway,
  free for academic users; owner decision 2026-12-09), at least 10 of the 12 committed phrasings
  yield both the right multiplicity in `ligand_ids` and the right `co_dock`, and the score goes in
  the close report. A miss is prompt work, not a lower threshold (G2). The set was first written for
  the local `gemma3:1b` (12.8 s a parse on this host's CPU, where `gemma3:4b` needs 489 s); with the
  request-words reading it scored 9/12 there, the misses being the model's own ligand reading, so
  the owner moved the set to the larger model.

## Real-data example
`python nlp_orchestrator.py "Dock 6lu7 with two ATP"` through the live stack completes; the Results
view shows one row, "ATP ×2, co-docked", with one affinity; `complex_2xATP_poses.sdf` opens in the
viewer with two ATP molecules per pose, and the Comparison against an earlier single-ATP job on
6lu7 shows the warning that the two affinities are not comparable.

## Design

### Approach
The Moldina binary is a fork of AutoDock Vina 1.2.x whose point is simultaneous multi-ligand
docking, and this platform has never used that: `_build_docking_command()` passes exactly one
`--ligand` and the runner docks one ligand per invocation. Measured against the committed binary on
2026-12-09 (6lu7 receptor and the ATP prepared by this platform, centre `[-30.2105, 6.383, 34.547]`,
box 24 Å, PSO `population 50`, `num_modes 5`, inside `mcp-moldina-runner:latest`):

| `--ligand` paths | header | wall | best affinity |
|---|---|---|---|
| `ATP.pdbqt` | `Ligand: …` | 3 s | −4.1 |
| `ATP.pdbqt ATP_copy2.pdbqt` | `Ligands:` + one `- ` line each | 7 s | −4.5 / −4.0 (two runs) |
| four copies | `Ligands:` ×4 | 28 s | −0.1 |

and once in Vina mode (`exhaustiveness 8`, `cpu 4`, everything else as above): two copies took
**1008 s** and found −8.547, where `docs/MOLDINA_DOCKING.md`'s table records 33.7 s for one ATP at
the same settings — a factor of 30 for the second copy.

So one invocation with repeated `--ligand` paths really docks the copies at once: in the two-copy
output every `MODEL` holds both copies (two `ROOT`/`TORSDOF` blocks, 39 atoms each), their centroids
10.0–11.6 Å apart with a 2.7 Å closest approach, and `REMARK VINA RESULT` is one affinity for the
pair. Four copies of a 15-torsion ligand in a 24 Å box is already past what the box can hold (−0.1),
and the cost grows faster than the count — hence a bounded assembly (EC4) and documentation that
copies must fit the box, not a feasibility check this stage could not defend.

The platform's own flag set was checked against the multi-ligand form the same day: `--receptor R
--ligand p1 p2 --config center_<run_id>.txt --out O --cpu 1 --exhaustiveness 8 --num_modes 5
--energy_range 100 --population 50 --search_alg_PSO` runs and reports both ligands, so `--ligand`
keeps being multi-token when the existing `--config` Docking box file follows it. The binary refuses
a multi-ligand call with no `--out` ("Output name must be defined when docking simultaneously
multiple ligands"), which the runner always passes.

The stage therefore adds one honest parameter rather than changing what a run means:
`run_docking` gains `co_dock`, default false, which is today's behaviour exactly. When it is true
the runner makes one invocation of every path it was given and reports **one** result entry whose
affinity is the assembly's, marked `affinity_scope: "assembly"`. Everything that keys on a ligand id
keeps working because the assembly has its own id, `complex_2xATP`, rather than two entries fighting
over `ATP`.

Owner decisions taken during this design (2026-12-09):
1. Copies dock **together in one box**, not as independent repeats. Rejected: independent repeats
   (that is a `repeats` parameter, not a repeated ligand id — Future Work).
2. When a run co-docks, **every ligand in that call** goes into the one box, copies and distinct
   ligands alike, so "two ATP and one HEM" is one assembly of three.
3. Co-docking happens **only when the caller asks**: `co_dock` is explicit, default off. Batch
   Processing and Ligand folders never set it, so ligand screening — one comparable affinity per
   ligand — is unchanged. Rejected: inferring it from the input mode (the input mode would then
   decide the science) and co-docking every run (it would end screening and make per-ligand
   Comparison rows meaningless).

Agent decisions, with reasons:
4. `co_dock: true` beside `ligand_folder` is a `SourceError`, not a silent demotion: it makes
   decision 3 mechanical and testable in one place instead of a convention.
5. `co_dock` with a single ligand is a no-op, not an error: the result records `co_dock: false` and
   `affinity_scope: "ligand"`, because that is what the invocation did.
6. The cap (EC4) is enforced **once**, in `moldina-runner` where the files are written; the source
   gate does not duplicate it, so the number can be configured per deployment without two rules
   drifting apart.
7. No `--co-dock` CLI flag: no docking parameter has one — they all arrive through the request or a
   Session command — and Stage 12's rule that a flag contradicting what the LLM read is refused
   exists precisely to keep that boundary narrow.

### Public interface (used by the acceptance checks)

**`run_docking` (MCP tool, `moldina-runner`)** — one new optional request field:

| Field | Type | Default | Meaning |
|---|---|---|---|
| `co_dock` | boolean | `false` | Dock every path in `ligand_paths` together in one box, in one invocation |

Refusals (each before any file is written, `-32000`):
- `CoDockLimitError(ValueError)`: `"co_dock asked for 5 ligands; at most 4 fit one box (MAX_CO_DOCK_LIGANDS)"`
- `CoDockBudgetError(ValueError)`: `"co-docking 3 ligands with the vina search needs about 6480 s, past this service's MAX_JOB_RUNTIME_SECONDS of 3600; co-dock fewer ligands, use the moldina search, or raise the limit"`
  — the service knows both the estimate and its own tool-runtime limit, so a call that would be
  killed at 60 minutes is refused in milliseconds instead. The estimate comes from
  `common/docking_budget.py::co_dock_seconds(n, algorithm, exhaustiveness)`, the one place the rule
  lives; `docking_timeout_seconds` in the orchestrator calls the same function, so the client's
  timeout and the server's refusal can never disagree. At the defaults this allows four copies of
  the PSO search (1920 s) and two of Vina's (1920 s), and refuses a three-copy Vina co-dock, which
  the measurements say would run for hours.
- A call that breaks both rules is refused by the **cap** first: the count is the operator's own
  limit, and that message names the one number to change.
- `DuplicateLigandStemError` stays exactly as it is for `co_dock: false`, and is **not** raised for
  `co_dock: true` (the copies share one output file by design).
- `parallel` and `max_workers` are accepted and ignored for a co-dock call, which reports
  `workers: 1`.

Result, for `co_dock: true` with `ligand_paths = [ATP.pdbqt, ATP.pdbqt]`:

```json
{"status": "ok", "run_id": "…", "co_dock": true, "workers": 1,
 "total": 1, "successful": 1, "failed": 0, "errors": [], "failed_ligands": [],
 "results": [{"ligand_id": "complex_2xATP",
              "ligand_ids": ["ATP", "ATP"],
              "ligand_paths": ["…/prepared/ATP.pdbqt", "…/prepared/ATP.pdbqt"],
              "co_dock": true, "affinity_scope": "assembly",
              "output_path": "…/docking_results/complex_2xATP_out.pdbqt",
              "log_path": "…/docking_results/complex_2xATP_moldina_output.log",
              "best_affinity": -4.5, "modes": [...], "num_modes_found": 5, "checksum": "…"}]}
```

The per-ligand file names follow today's rule with the assembly id as the stem, so `log_path` stays
whatever that search writes (`<stem>_moldina_output.log` in PSO mode, `<stem>_out.log` in Vina mode,
`None` when none was written); single-ligand entries keep their names unchanged. A single-ligand
entry gains `affinity_scope: "ligand"` and `co_dock: false` — every reader can ask the same two
questions of any entry — and keeps `ligand_path`; a co-docked entry carries `ligand_ids` and
`ligand_paths` and no `ligand_path`. A failed co-dock call reports one `failed_ligands` entry keyed
by the assembly id.

**`dock_entry_label(entry) -> str`** in `services/llm_orchestrator/step_outcome.py`, re-exported as
`ui.core.results_view.dock_entry_label` (the same object, as `outcome_notes` already is): the
`ligand_id` for a per-ligand entry, and `"ATP ×2, co-docked"` for an assembly, built from the
entry's `ligand_ids`. It is the one place the copy wording lives, for the Results view, the step
summary and the Comparison warning.

**Assembly id** — `assembly_ligand_id(ligand_paths)`, in `services/moldina_runner/__init__.py`:
`"complex_"` followed by each distinct stem in first-appearance order joined with `_`, a stem
repeated n times written `<n>x<stem>`, each stem through `sanitize_filename`; `complex_2xATP`,
`complex_2xATP_HEM`. Longer than 64 characters it becomes `complex_<N>ligands`, so a filename stays
inside every filesystem's limit.

**Parameters** (both front ends, the parser, the Session, `workflow_parameters.json`): `co_dock`,
boolean, default false, alongside `parallel`. The GUI form field is `param_co_dock`, the checkbox
"Dock all ligands together in one box (co-dock)".

**`resolve_sources(params)`** — repeated `ligand_ids` raise `SourceError("Ligands", …)` only when
`params.get("co_dock")` is not true; the message becomes
`"ATP is given more than once; switch co-dock on to dock copies together, or give it once."`
A new refusal: `co_dock` true beside `ligand_folder` →
`SourceError("Ligands", "a ligand folder cannot be co-docked; co-dock ligand IDs or files, or switch co-dock off.", ("ligand_folder", "co_dock"))`.
`ui/core/form.py::_contradicts()` currently reads "more than one key" as "two sources exclude each
other" and would print the ligand-files message for this one: it is narrowed to the pairs
`CONTRADICTS` actually lists, so the co-dock message reaches the form unchanged.

**`compare_jobs(job_dirs)`** — two new keys, both per job and aligned with `"jobs"`:
`"affinity_scope"` (`"ligand"`, `"assembly"`, or both joined, for a job holding each kind) and
`"assemblies"`, `{assembly_id: [ligand ids]}` read from the entries' own `ligand_ids` — the copy
wording is never re-derived by parsing `complex_2xATP`. New
`scope_warning(comparison) -> Optional[str]`, beside `preparation_warning`, returning plain text:
`"⚠ <job> reports one affinity for a co-docked assembly (ATP ×2), which is not comparable with per-ligand affinities."`

**LLM parser** — the workflow JSON gains an optional `"co_dock": true|false`; the shape gate
type-checks it as a boolean and drops anything else, as it does for the other scalars. The prompt
keeps its `["ATP","ATP"]` multiplicity rules and adds: set `co_dock` true when the request names
copies of a ligand or asks for ligands together or in one box; leave it false for a list of
different ligands, for a folder, and for screening.

### Slices, ports and adapters touched (A4 category for each dependency)
1. **The engine call** (`services/moldina_runner/`): `co_dock` through `run_docking_handler` and
   `run_moldina_docking`, `_build_docking_command` taking a list of ligands, the assembly id, the
   cap, one progress unit, the result fields. Dependency: the Moldina binary — *local-substitutable*
   (a subprocess, faked in the host tier by the existing `subprocess` patch fixture; real in the
   `image` and `docker` tiers).
2. **Preparation of copies** (`services/ligand_preparer/`, `services/llm_orchestrator/orchestrator.py`):
   the same input twice is downloaded and prepared once and appears once per copy in
   `prepared_ligands`. Dependencies: filesystem — *local-substitutable* (`tmp_path`); RDKit/Meeko —
   *in-process*.
3. **Pose conversion** (`services/ligand_preparer/convert_docked_poses`): the assembly id names the
   files; Meeko's `from_pdbqt_mol` → `combine_rdkit_mols` already returns one molecule per copy and
   combines them, verified 2026-12-09 on the two-copy output (`mol_list` of 2 × 47 atoms → 94 atoms,
   2 fragments, 5 conformers), so this slice is naming, tests and the OpenBabel fallback, not new
   chemistry.
4. **The source gate and the LLM boundary** (`run_sources.py`, `workflow_llm_parser.py`,
   `workflow_parser.py`, `interactive_session.py`): `co_dock` as a Parameter, the two refusal
   changes, the prompt and its eval set. Dependency: the LLM — *true external*, behind the Stage 11
   port, faked by the recorded-reply fixtures; the eval set runs in the opt-in live tier.
5. **Front ends** (`ui/core/form.py`, `ui_nice/setup_tab.py`, `ui/core/results_view.py`,
   `ui/results.py`, `nlp_orchestrator.py`, `services/llm_orchestrator/job_comparator.py`): the
   checkbox, the labelled assembly row, the pose and download entries, the Comparison warning in
   both front ends. Dependency: the tool services — *remote but owned* (the Stage 13 port is not
   here yet; the existing `call_mcp_tool` patch seams stand in).
6. **Documents and contracts**: `docs/contracts/moldina-runner.md`, `docs/contracts/job-folder.md`,
   `docs/BATCH_DOCKING.md`, `docs/MOLDINA_DOCKING.md`, `docs/LLM_ORCHESTRATION.md`, `docs/API.md`,
   `QUICK_START.md`, `GLOSSARY.md`, `Moldina/README.md`'s flag list, `docs/API.md`'s `run_docking`
  table and its "one Moldina process per ligand" step, and ADR `0003-co-docking.md`. GLOSSARY gains
  **Co-dock** (a run that places every ligand of one call in the same Docking box at once) and
  **Assembly affinity** (the engine's estimate for a co-docked assembly as a whole, not for one
  ligand in it), and **Pose** notes that a co-docked pose holds one placement per copy.

No port is added, no adapter changes shape.

### Level check (does this stage fire an A0 trigger?)
No. No new part, runtime, inbound adapter or external system: one tool gains an optional field and
one parameter travels the existing paths. The level stays L3 (ADR 0001) with the parts flat inside
(CF-11).

### Data shapes and contract changes
- **`run_docking` (contract change, minor/additive)**: the `co_dock` request field, the per-entry
  `affinity_scope`, `co_dock`, `ligand_ids`, `ligand_paths` fields and the top-level `co_dock`. No
  field is removed or retyped; a `co_dock`-unaware caller gets exactly today's behaviour and a
  `co_dock`-unaware reader sees the keys it knows. The new `-32000` reason (the cap) is a new
  message, not a new code. Because it is a contract change it belongs to **X1**'s scope (both sides
  against the contracts) and to Stage 14's assembly; `docs/contracts/moldina-runner.md` is updated
  in this stage, with its consumer example copies under `tests/fixtures/contracts/`.
- **Job folder (additive values, no shape change)**: per-ligand files may now be named for an
  assembly (`complex_2xATP_out.pdbqt`, `complex_2xATP_moldina_output.log`,
  `complex_2xATP_poses.sdf`). `_ligand_of()`'s suffix stripping and `_POSE_FILE_RE` already map
  these back, so saved bundles need no change; the contract document gains the naming rule.
- **`workflow_parameters.json` / saved bundles**: `co_dock` is one more scalar Parameter; readers
  that do not know it ignore it, and a Parameter diff shows it like `parallel`.
- **Comparison**: `"affinity_scope"` added to `compare_jobs`' return, consumed by both front ends.

### Files
Changed:
- `services/moldina_runner/__init__.py` — `co_dock` through `run_moldina_docking` / `_run_claimed`,
  `_build_docking_command(ligands: List[str], …)`, `assembly_ligand_id`, `CoDockLimitError`,
  `_check_unique_stems` skipped for co-dock, one progress unit, the new result fields. The
  docstring's "never batched into a single invocation" paragraph (and its OOM reason) becomes "never
  batched except when the caller asks to co-dock, which is bounded by `MAX_CO_DOCK_LIGANDS`".
  `co_dock` would be the 15th positional setting handed to `_run_claimed`, which fires Future Work
  row **R2-31** ("the next edit of `run_moldina_docking`"): the settings become one frozen dataclass
  in the same slice, and the row is closed in the plan.
- `services/moldina_runner/server.py` — the handler signature and the tool schema entry.
- `common/config.py` — `MAX_CO_DOCK_LIGANDS_ENV/_DEFAULT/_BOUNDS` and `get_max_co_dock_ligands()`,
  named after `get_max_tool_runtime_seconds()`, in the existing bounded-int pattern.
- `services/llm_orchestrator/orchestrator.py` — `co_dock` in the dock request,
  `docking_timeout_seconds(..., co_dock=False)` delegating to `co_dock_seconds`, one preparation per
  distinct input with one `prepared_ligands` entry per copy.
- `services/ligand_preparer/__init__.py` — the standing R1-28 note at `_check_output_free` is
  answered in place: different inputs that would share an id are still refused, because a copy
  shares one prepared file instead of needing a rename. *Changed while building:* the preparer
  itself does not dedupe. The orchestrator gives it each distinct input once (EC5), and a dedupe in
  `prepare_ligands` broke the frozen Stage 3 characterisation check
  `test_the_same_input_twice_is_not_a_collision` (two listings, two entries), so it was reverted.
- `services/llm_orchestrator/run_sources.py` — the two refusal changes.
- `services/llm_orchestrator/workflow_llm_parser.py` — `co_dock` in the schema gate and in the four
  prompts (workflow, follow-up, command extraction, session intent).
- `services/llm_orchestrator/workflow_parser.py`, `interactive_session.py` — `co_dock` as a
  Parameter (defaults, diffs, checkpoints).
- `services/llm_orchestrator/job_comparator.py` — `affinity_scope` per job and `scope_warning`.
- `services/llm_orchestrator/step_outcome.py` — `dock_entry_label`, so a co-docked dock entry reads
  as "ATP ×2, co-docked".
- `nlp_orchestrator.py` — the Comparison warning line, the dock-step summary.
- `ui/core/form.py`, `ui_nice/setup_tab.py` — `param_co_dock`, its load/sync and the folder refusal.
- `ui/core/results_view.py`, `ui/results.py`, `ui_nice/` results and comparison tabs — the labelled
  assembly row, its poses and downloads, the warning line.
- Documents and the contract fixtures listed above; `docs/architecture.md` only if the module map
  wording changes.

- `tests/conftest.py`, `tests/test_mcp_contract.py` — Stage 12's amendment moved its own HTTP stub to
  `requests.Session`; `test_mcp_contract.py:118` is the last patch of the shared
  `common.mcp_client._session` instance, so converting it (a leading `_self` parameter, the patch on
  the class) lets the `_shared_http_session_unpatched` workaround fixture go and closes
  `.scratch/stage12-findings/issues/02`.
- `.github/workflows/tests.yml` — `tests/acceptance/12b/test_stage12b_pose_conversion.py` added to
  the `chemistry` job's file list and `test_stage12b_gui.py` to `gui-tier`'s, with CLAUDE.md's two
  commands kept in step, so no spec test of this stage runs nowhere.

New: `common/docking_budget.py` (the co-dock time estimate, shared by the orchestrator's timeout and
the service's refusal) and `docs/adr/0003-co-docking.md`.

### Test seams (unit, contract/integration, live, evals)
| Tier / seam | What it catches | What it misses |
|---|---|---|
| Host unit — `MoldinaRunner.run_moldina_docking` with `services.moldina_runner.subprocess` patched (existing fixture) and `tmp_path` | one invocation for a co-dock call and the exact `--ligand` argument list; the assembly id and the file names; the cap refusal writing nothing; stems not refused for co-dock but still refused without it; `workers: 1`; the result fields; progress counting one unit | that the real binary accepts the argument list, and anything about the poses it writes |
| Host unit — `common/config.py`, `common/docking_budget.py` | the bounds and the startup failure naming the variable; the estimate's values at n = 1–16 in both searches, and that the client timeout and the server refusal read the same function | whether the estimate matches a real run on another host |
| Host unit — `resolve_sources`, `WorkflowParser`, `InteractiveSession`, `nlp_orchestrator` command paths, `ui/core/form.py` | the refusal moving with `co_dock` in all four callers and in the form; no Revision written by a refusal; parity of the decision between front ends | the real LLM's output |
| Host unit — `orchestrator` dock step with `call_mcp_tool` patched | `co_dock` reaching the request, the timeout for a co-dock call, one preparation per distinct input with one `prepared_ligands` entry per copy | real service behaviour |
| Host unit — `job_comparator`, `ui/results.py`, `ui/core/results_view.py` with fixture results files | `affinity_scope` per job, the warning text, the labelled row, the pose and download entries keyed by the assembly id | how it looks |
| Chemistry tier (`mcp-ligand-preparer`) — `convert_docked_poses` on a committed two-copy pose PDBQT | both copies in every pose record (fragments and conformer count), the file names, the OpenBabel fallback | that the file came from a real co-dock run |
| GUI tier (`mcp-docking-ui`) — NiceGUI harness | the checkbox's state and its effect on Parameters, the folder refusal as a form error, the results row and the Comparison warning rendering | a real browser |
| `-m image` (ligand-preparer image with the repo's binary) — one real two-copy PSO dock (~7 s) | that the committed binary really docks two copies in one invocation and that its output parses, converts and yields one assembly affinity | timing on other hosts; Vina-mode co-docking, which no check runs (17 minutes for two copies) |
| `-m docker` — throwaway stack, `run_docking` over JSON-RPC | the field surviving the envelope, the `-32000` refusal, the files in the shared volume | the GUI |
| `-m integration` — eval set against the local Ollama | whether a real model sets multiplicity and `co_dock` from everyday phrasings | paid providers (never in CI, Q7) |

Mutation testing at close on `services/moldina_runner/__init__.py`, `run_sources.py` and
`job_comparator.py` (the host-tier reachable changes).

### Dependencies added (with reasons)
None.

### Risks and open questions
- **Design change approved 2026-12-09 (EC11).** On `gemma3:1b` the eval scores 3/12
  (threshold 10): the model folds "two ATP" into one `ATP` and sometimes drops ligands. Two prompt
  rewrites scored 3/12 and 1/12, so prompt work stopped (G8). Proposal: after the LLM reply, the
  parser reads the copy count and co-docking from the request's own words — a number word or
  digit before a ligand id ("two ATP", "3 HEM") repeats that id, and words such as "together",
  "copies", "co-dock" or "in one box" set `co_dock: true` — and applies them only where the reply
  named that ligand. It is a pure function beside `workflow_llm_parser.py`, tested by unit tests,
  with EC11's eval unchanged. Alternatives: a larger model (`gemma3:4b` needed 489 s for one
  parse on this host, past the adapter's read timeout) or amending EC11's threshold.
  *Measured 2026-12-09 after building it:* `gemma3:1b` 9/12 (every copies case passes; the misses
  are the model dropping HEM, reading the protein `1hsg` as the ligand, and one reply naming no
  known Step). On the owner's instruction the same 12 cases, through the same parser and
  `evals/12b/score.py` grading, ran on MetaCentrum's `gemma4` (a scratch script, since the frozen
  eval only reaches a local Ollama): **12/12**.
- **Stage 12's frozen checks contradict EC2.** `tests/acceptance/12/` pins the refusal of repeated
  `ligand_ids` (EC9, A13, A16) and `docs/stages/12/acceptance.md` says so in as many words. They are
  the owner's contract, so this stage cannot touch them: the owner types **`/amend-acceptance 12`**
  so the refusal is re-stated as "refused unless co-docking is asked for". Until that happens, slice
  4 cannot go green. This is the one hard ordering constraint in the stage.
- **Four copies of a 15-torsion ligand do not fit a 24 Å box** (measured: −0.1 kcal/mol). The stage
  bounds the count and documents the limit; it does not judge whether an assembly fits. A user can
  therefore ask for a co-dock whose answer is meaningless but well-formed. Mitigation: the Results
  view names the assembly and its copy count, and the docs say the box must hold them.
- **The combined affinity is not a per-copy affinity, and not comparable with single-ligand runs.**
  EC7 is the whole mitigation (labelled row, `affinity_scope`, Comparison warning); it is the same
  shape of risk as CF-3's preparation versions, handled the same way.
- **A co-dock call is one process with every copy in it** — the OOM reason the "never batched"
  paragraph records. The cap is the guard; `MAX_JOB_RUNTIME_SECONDS` still ends a runaway call.
- **Vina-mode co-docking is practically limited to two copies.** Measured: 33.7 s for one ATP,
  1008 s for two. At the `n³` estimate a three-copy Vina co-dock asks for 6480 s and is refused
  against the default one-hour tool limit; raising `MAX_JOB_RUNTIME_SECONDS` is the operator's
  decision, recorded in the docs rather than worked around. The PSO default stays cheap (7 s for two
  copies), so the acceptance checks exercise co-docking in PSO mode; **no automated check runs a
  Vina co-dock** — a 17-minute run does not belong in any tier — and the two numbers above are the
  stage's whole evidence for that mode.
- **The estimate is a bound, not a model**: three points in PSO (3 / 7 / 28 s) and two in Vina
  (33.7 / 1008 s), all on this host, all with `population 50` where the product default is 500. It
  is deliberately generous (1.9× headroom on the one Vina measurement, ×68 on the four-copy PSO one)
  because its only effects are an HTTP read timeout and the fail-fast refusal; if it proves tight on
  real data the fix is one number in one file.
- **PSO run-to-run spread** (−4.0 to −4.5 across two two-copy runs) means no acceptance check may
  assert an affinity value; the real-dock checks assert shape, copy count and parse-ability only.
- **The `-0.1` four-copy run exited 0 with poses**, so "success" is not evidence of a sensible
  assembly — related to the open issue `.scratch/r3-findings/issues/02` (a dock with no receptor
  contact reports success at zero). Not fixed here; the stage adds no new claim of soundness.
- **Found while characterising, not fixed** (G4): `run_moldina_docking` with an empty `ligand_paths`
  raises `RuntimeError("Moldina execution failed for all ligands: ")`, although its docstring,
  `common/batch_status.py`'s rule and GLOSSARY's **Partial** entry all say a docking call with no
  ligands reports *ok* — that branch is dead code. No caller reaches it (Step 1 and both front ends
  refuse a run with no ligand), so it is low. Pinned as-found in
  `tests/characterization/12b/test_12b_screening_unchanged.py`. Filed as
  `.scratch/stage12b-findings/issues/01-a-docking-call-with-no-ligands-raises-instead-of-reporting-ok.md`. Either
  return the promised `ok` result or delete the branch and say so in the contract — Stage 14
  assembles that contract and is the natural place to settle it.
- **Seen once, not reproducible** (G4): in the full host run of Stage 12's amendment,
  `tests/test_save_bundle.py::test_save_bundle_overwrite_with_narrower_scope_drops_stale_artifacts`
  failed with `save_results_bundle(..., overwrite=True)` returning no bundle path; it passed in that
  file alone (57), in a mixed run (278) and in the whole non-spec suite (2677). Reads like a Windows
  directory-replace flake in the overwrite path, which this stage does not touch. Filed as
  `.scratch/stage12b-findings/issues/02-a-save-bundle-overwrite-returned-no-path-once.md`.
- Open question for the owner at approval: the cap's default of 4 and the assembly id's spelling
  (`complex_2xATP`) are agent choices — both are checked-in config and a naming rule, cheap to
  change now and awkward after saved bundles exist.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/12b/`
- Characterisation: needed — `tests/characterization/12b/`: the single-ligand path with `co_dock`
  absent (one invocation per ligand, one result entry each, today's file names and fields), so EC3
  can show that screening did not move.
- Port contract suite: not needed (no port added; the tool-call port is Stage 13)
- Eval set: needed — `evals/12b/`, 12 committed phrasings of copies/together/screening requests,
  pass threshold ≥ 10 of 12 on both `ligand_ids` multiplicity and `co_dock`, run with
  `-m integration` against MetaCentrum's `gemma4` (token from `METACENTRUM_API_KEY`, or
  `LLM_API_KEY` with `LLM_PROVIDER=metacentrum`; its own 180 s read timeout), skipped when there
  is no token or the gateway is not reachable, never in CI (Q7); the scorer reaches only the
  MetaCentrum gateway or a local server, never a paid provider.

## Close report (2026-12-09)

**Delivered:** Co-docking: a run may name a ligand more than once, and with `co_dock` every ligand of
the call goes into one Moldina invocation in one Docking box, reported as one assembly entry
(`complex_2xATP`, `affinity_scope: "assembly"`) with one affinity. The count is capped
(`MAX_CO_DOCK_LIGANDS`, default 4) and a call whose time estimate passes the service's runtime limit
is refused before it starts, by two distinct typed errors. The orchestrator downloads and prepares a
copied ligand once and docks it once per copy; both front ends offer the choice, label the assembly
by its copies ("ATP ×2, co-docked") and warn when an assembly affinity meets per-ligand ones. The
parser reads copies and co-docking from the request's own words after the model's reply, which is
what carried EC11.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `5868 passed, 128 skipped, 117 deselected in 871.61s` · spec tests:
`tests/acceptance/12b` + `tests/characterization/12b` → 229 passed, 2 skipped (host-only imports),
6 deselected; chemistry tier 231 passed; GUI tier 246 passed; receptor tier 108 passed; `image` tier
(real binary) 5 passed; `docker` tier 3 passed; `evals/12b` on MetaCentrum `gemma4` → 3 passed
(12/12 cases, threshold 10) · lint `pre-commit run --all-files` → all hooks passed (ruff,
import-linter, gitleaks) · types: mypy 19 errors in a container against the baseline of 20 (a
container without stubs counts one fewer: no change) · ratchet `ruff_baseline 106 -> 106`,
`importlinter_ignores 3 -> 3` · `tools/check_contracts.py` and `tools/ci_guard.py` green · spec files
changed only by the two recorded amendments (`d4661b9`, `741dc74`).

**Mutation testing:** `tools/mutate.sh --tag stage12b` on the six logic files the stage changed →
1946/2371 killed (82.1%), 416 survived, 9 timeouts. Survivors by file: `moldina_runner` 359
(its stdout/log parsers and logging, older than the stage), `job_comparator` 36, `run_sources` 10,
`docking_budget` 6, `request_copies` 5, `step_outcome` 0. The 11 in the two files the stage added
were worked: five unit tests (`929fa62`) pin the budget's measured numbers, a count written with
wide spacing, insertion beside the right ligand, and an empty ligand list; a re-run of those two
files left **135/138 (97.8%)** with three equivalent mutants — `max(1, …)` vs `max(2, …)` under a
floor of 120 s that dominates either way, a `.get(ligand, 0)` default the loop cannot reach (every
ligand it iterates appears at least once), and `missing > 0` vs `>= 0`, where the difference inserts
an empty list. The rest are reported, not fixed (plan Future Work).

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| A negative box centre lost its sign: "center -10.7 12.4 68.9" parsed as `[10.7, 12.4, 68.9]` and docked there | the LLM boundary, `gemma3:1b` | the stage's real-data run in a throwaway stack | Fix: read the box numbers from the request's words when the reply disagrees, as `request_copies` now does for copies. Not this stage's code, and higher stakes than multiplicity | `.scratch/stage12b-findings/issues/03` |
| An assembly entry names `<id>_moldina_output.log` where a single-ligand PSO entry keeps `log_path: None` | `services/moldina_runner/__init__.py` | the real-data run, both entry kinds compared | Leave: no reader breaks (`log_path` is optional). Settle it with the `run_docking` contract in Stage 14 | `.scratch/stage12b-findings/issues/04` |
| A docking call with no ligands raises instead of reporting ok | `services/moldina_runner/__init__.py` | found while characterising | Settle with the contract in Stage 14; no caller reaches it | `.scratch/stage12b-findings/issues/01` |
| A save bundle overwrite returned no path once | the Session's bundle writer | seen once in a full run, not reproduced | Leave until seen again | `.scratch/stage12b-findings/issues/02` |
| 413 mutation survivors older than the stage | the six measured files | the mutation run above | Reported, not a gate | plan Future Work |

Fixed while closing: the Sessions list counted a co-docked job as "1 ligand(s)" because it counted
result entries; it now counts the copies the entries stand for (`d3ff86e`, with a unit test). The CLI
workflow summary did not say when ligands dock together, which the run sheet's first step asks for;
it now does (`95e6237`, test-first).

**3. Docs updated:** `docs/contracts/moldina-runner.md` (1.1.0), `docs/contracts/job-folder.md`
(1.1.0), `docs/MOLDINA_DOCKING.md`, `docs/BATCH_DOCKING.md`, `docs/LLM_ORCHESTRATION.md`,
`docs/API.md`, `docs/DOCKING_PARAMETERS.md`, `docs/GUI_GUIDE.md`, `docs/STATE_PERSISTENCE_STRATEGY.md`,
`QUICK_START.md`, `Moldina/README.md`, `docs/adr/0003-co-docking.md` (new), `CLAUDE.md` and
`.github/workflows/tests.yml` (12b's chemistry and GUI checks), `docs/status/` (a plain-language entry
for 12b) · pre-existing drift fixed: the GUI guide said a ligand given twice is refused in every mode,
and the Comparison notes described per-ligand disambiguation that repeats no longer reach ·
GLOSSARY: **Co-dock**, **Assembly affinity**, and the Pose note.

**4. Acceptance run sheet** (the real-data steps of `acceptance.md`, run by the agent in a throwaway
stack with the local Ollama; the owner repeats them):

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| 1 | The summary names 6LU7 and two ATP, and says the copies will be docked together in one box; answer `y` | `Ligands: ATP, ATP` and `Co-dock: every ligand together in one box`. The summary line was missing and was added during the close (`95e6237`) |
| 2 | The run completes; the dock step reports one result | `✅ Docking completed: 1 successful (ATP ×2, co-docked)`; one entry, `complex_2xATP`, `affinity_scope: "assembly"`, `best_affinity: -6.0`, 15 modes |
| 3 | One row labelled as the ATP ×2 assembly, one affinity; the pose viewer offers that one entry and shows two ATP per pose; `complex_2xATP_poses.sdf` offered for download | In a real browser (Chromium, headless): the Ligands grid holds one row `ATP ×2, …` with −6 and 15 poses, the pose panel reads "Poses of ATP ×2, co-docked", the 3D viewer shows two ATP molecules, and the download link is `complex_2xATP`. The file holds 15 records of 86 atoms, two copies each |
| 4 | The Comparison warns, naming the co-docked job; an `ATP` row and a `complex_2xATP` row, not one shared row | `⚠ job_…_85ec60 reports one affinity for a co-docked assembly (ATP ×2), which is not comparable with per-ligand affinities.`, above a table with separate `ATP` (−1.8) and `complex_2xATP` (−6.0) rows |
| 5 | `python3 -m pytest evals/12b -m integration` passes (≥ 10 of 12) against MetaCentrum's `gemma4`; without a token it skips, which is not a pass | 3 passed; the same 12 cases scored 12/12 through the scorer. The token came from `.env`; it was never printed |

Executable acceptance tests: `python3 -m pytest tests/acceptance/12b tests/characterization/12b
-p no:cacheprovider` → 229 passed, 2 skipped, 6 deselected · acceptance files unchanged since
approval: amended twice, 2026-12-09 (the Parameters check now drives the Workflow as a front end
does; EC11's eval moved to MetaCentrum `gemma4` on the owner's instruction).

**5. Real-data example:** `python nlp_orchestrator.py "Dock 6lu7 with two ATP, center -10.7 12.4 68.9,
box 24 24 24"`, in a throwaway stack (`dockingtest-83b99727`, images `stage12b`); the owner's live
stack was not touched.

```
Parameters:
  Protein: 6lu7
  Ligands: ATP, ATP
  Docking Center: [10.7, 12.4, 68.9]
  Box Size: [24, 24, 24]
  pH: 7.4
  Docking Algorithm: moldina
  Exhaustiveness: 8
  CPUs: 1
  Co-dock: every ligand together in one box

📥 STEP 1: Getting input files...
   ✅ Got protein (RCSB download) and 2 ligand(s) (RCSB download)
🧪 STEP 2: Preparing ligands...
   ✅ Prepared 2 ligand(s)
🧬 STEP 3: Preparing protein...
   ✅ Protein prepared
⛛️  STEP 4: Running molecular docking...
   ✅ Docking completed: 1 successful (ATP ×2, co-docked)
✅ WORKFLOW COMPLETED SUCCESSFULLY
```

The centre's minus sign is missing from the parsed Parameters: the model dropped it
(`.scratch/stage12b-findings/issues/03`), which is why the request above names it.

**6. Secrets scan:** `gitleaks detect --log-opts="stage-12b-start..HEAD"` → no leaks found; the diff's
`key|token|secret|password|Authorization:|sk-|ghp_|AKIA` matches are all field names and test code;
`.env` is ignored by git, and the eval reads its token without printing it.

**7. Commits in this stage:**
```
929fa62 test: pin the co-dock budget's numbers and the copy-insertion edges
ec57b9c docs(issues): file a lost negative box centre and the assembly log_path difference
d3ff86e fix(sessions): a co-docked job lists the copies it docked, not its one entry
0f1eb03 docs(status): stage 12b built, awaiting the owner's test
193fdce docs: the GUI guide and the Comparison notes describe co-docking
95e6237 feat(cli): the workflow summary says when every ligand docks together
601f841 docs(plan): approve stage 12b
741dc74 test(acceptance): amend stage 12b
d59dcad docs(plan): record EC11 on gemma3:1b (9/12) and MetaCentrum gemma4 (12/12)
cd232a9 feat(llm): read copies and co-docking from the request's own words
3f0687d docs(plan): approve stage 12b
d4661b9 test(acceptance): amend stage 12b
8bd56d2 docs(plan): stage 12b built; two spec checks wait on the owner
ecf7a8a docs: state when ligands are docked together, and run 12b's tier checks in CI
24c4ee3 test: patch the shared HTTP session at its class, so no test leaks a stub
ffb16b2 feat(front-ends): offer co-dock, label co-docked rows, warn in the Comparison
434de74 feat(orchestrator): the dock Step's summary names a co-docked assembly
fd05811 fix(ligand-preparer): a path given twice is prepared per listing again
94ab982 feat(llm): the parser reads co_dock as a boolean Parameter
37b3ff1 feat(ligand-preparer): a ligand path given twice is prepared once
6c69902 feat(orchestrator): fetch and prepare a copied ligand once, dock it once per copy
5dca02f feat(sources): repeated ligand ids are copies when co_dock is asked for
d5d7eb4 feat(moldina-runner): co_dock docks every ligand of a call in one invocation
7452916 feat(budget): one co-dock time estimate and the MAX_CO_DOCK_LIGANDS cap
7e96d6d docs(issues): file the two findings from stage 12b's design
```
Status: AWAITING ACCEPTANCE

## Acceptance findings
Accepted 2026-12-09 (owner, `/accept-stage 12b accepted`, no findings).

## Delivered
Copies of a ligand now dock. A request may name a ligand more than once when it asks for co-docking,
and the whole call then runs as one Moldina invocation in one Docking box: one assembly entry, one
affinity, one pose file whose every record holds every copy. Screening was left as it was —
`co_dock` defaults to false, repeats without it are still refused, and the refusal now names
co-docking as the way to dock copies. The count is capped and over-long calls are refused before
they start, each with its own typed error. The orchestrator fetches and prepares a copied ligand
once and docks it once per copy. Both front ends offer the choice, label the assembly by its copies
and warn when its affinity meets per-ligand ones; the chat reads copies and co-docking from the
request's own words after the model answers, because a small model folds "two ATP" into one.

Accepted 2026-12-09.
