# Stage 24 - M1 hardening (scientific integrity and the envelope type check)

Status: DONE (2026-12-27)
Accepted 2026-12-27 (with review R13)
Batch: 23 24 25 → review R13
Design approved 2026-12-24 (`/approve-stage 23 24 25 [stop-after=23]`; no owner notes beyond the stop: the forks as settled 2026-12-24 in Working notes)
Acceptance amended 2026-12-25: A2's and A9's per-Tool rows asserted that every Tool declares an `array` or `object` parameter, which `search_ligands` (only `name: string`, `max_results: number`) does not; EC1 holds for such a Tool with nothing to check. The assertion is gone, every per-argument refusal check is kept, and two new rows require the six Tools together to declare at least one of each shape, so the pair cannot pass with the type check never reached (owner, `/amend-acceptance 24 16`).
Acceptance re-frozen 2026-12-25 (`/approve-stage 24 16`)
Acceptance amended 2026-12-27: construction only: the chemistry file's two imports move above its skip lines, so they need no `# noqa` (R13-5); "today" remarks in docstrings reworded; no check changed (owner, `/amend-acceptance 4 8 9 10 12 23 24`)
Acceptance re-frozen 2026-12-27 (`/approve-stage 4 8 9 10 12 23 24`)
Acceptance amended 2026-12-28: EC8's three tightened contract pages are read as "at least the version this stage published" rather than exactly it, because Stage 27 bumps `moldina-runner` to 1.5.0. **Loosened:** the page may now stand above the version this stage published. In its place the changelog row of *this* stage's version must still name what this stage changed (`declared type`, `applied`, `molecule_index`), which the exact pin bought for free. The `applied` set equality is deliberately unchanged: the seed is a top-level result key, and that four-name set is EC5's promise (owner, `/amend-acceptance 4 10 20 24`). Status stays DONE.
Acceptance re-frozen 2026-12-28 (`/approve-stage 4 10 20 24`)
Acceptance amended 2026-12-29: the empty-request rule is read in the changelog row of the version that introduced it (1.3.0 on both pages), not in the newest row (A37, R14-D5b, `/amend-acceptance 23 24 28`)
Acceptance re-frozen 2026-12-29 (`/approve-stage 23 24 28`)

Kind: **defect** · Module: M1 (and the M3 form, for R10-13's bounds) · Closes: R11-1, R11-2,
R11-3, R11-4, R11-5, R10-13; issues `.scratch/r11-findings/issues/01`, `03`, `06`, `08`,
`.scratch/stage12b-findings/issues/01`, `.scratch/r3-findings/issues/02`

## Goal
Close the gaps review R11 found in M1 (the tool services) that need a planned stage, so that M1
can be declared done (`docs/reviews/R11-2026-12-23.md`, verdict). No Tool reports success for
work it did not do, and none silently drops or changes what it was asked for (Q1).

## Scope
- In (owner decisions of 2026-12-24, each as R11 recommended):
  - **R11-1:** the envelope checks each argument against its declared type. A wrong shape is
    answered `-32602`, as a minor version of `contracts/mcp-envelope` (1.3.0).
  - **R11-2:** `run_docking` refuses a box that contains no receptor atom, before it writes anything.
  - **R11-3 with R11-5:** one rule for an empty request in all four services: a refusal that names
    what is missing. It replaces the dock's message that names nothing, the dead `ok` branch, and
    the downloader's `failed` with no reason.
  - **R11-4:** every SDF record RDKit cannot read gets one `errors` entry carrying its position in
    the file, and the records after it keep their ids.
  - **R10-13 (from Stage 23's decisions; its root is here):**
    - the docking runner reports the values it applied
    - the bounds live in checked-in config that the runner, the GUI form and the CLI all read
    - the saved bundle records the applied values
  - **Folded in** (each small, Q1, in code this stage opens):
    - a pose file left by an earlier run in the same `output_dir` is never counted as this run's
      (`.scratch/r11-findings/issues/01`)
    - a pose format `convert_docked_poses` cannot write is reported, not silently replaced
      (`.scratch/r11-findings/issues/06`)
  - The ADR for R6-18, "contract tightening as a minor version", owed since R6. This stage
    tightens five contracts that way.
- Out:
  - raw exception text in per-item errors (`.scratch/r11-findings/issues/02`: a security-text
    policy across all services, not one fix)
  - the RCSB search cache and retry issues (`04`, `07`)
  - the Moldina probe's lost reason (`05`)
  - count and size caps on preparer calls (r6-08, with the compose hardening)
  - the orchestrator and front ends (Stage 23), apart from the form's bounds read

## Exit criteria
1. **Declared types (R11-1).**
   - A Tool call whose argument has the wrong JSON type gets `-32602`, with a message that names
     the argument and its declared type. The Tool's handler is not called.
     - Wrong types: a string where `array` is declared, a list where `string` is declared, a
       string where `number` is declared, a boolean where `number` is declared, a list where
       `object` is declared.
   - Checked through the real `MCPServer` on every `array` and `object` parameter of the six Tools,
     including `ligand_ids: "MK1"` and `ligand_paths: "a.sdf"`.
   - Both of these still pass: an integer where `number` is declared, and a call whose arguments
     match their declarations.
   - A `null` argument is taken as absent, as the orchestrator sends one today. A non-integer
     where `integer` is declared is `-32602` (gap G2).
   - The two existing messages stay byte for byte, as Stage 13's characterisation pins them:
     `Missing required parameter: <name>` and `Unknown parameter(s): …`.
   - `docs/contracts/mcp-envelope.md` (Version 1.3.0, a changelog row) and `docs/API.md` list the
     new `-32602` case identically. The code set is unchanged.
2. **Box against receptor (R11-2).**
   - `run_docking` refuses a request whose box contains no ATOM of the receptor: `-32000`, a
     message naming the box and the receptor, and nothing written into `output_dir` (no pose, no
     run file).
     - The receptor is read from the prepared `<base>_prepared.pdb` beside `receptor_path`, or
       from the PDBQT itself when there is none.
   - A box that holds at least one receptor atom docks as before.
   - A receptor whose ATOM coordinates cannot be read (a missing file, or no parseable ATOM
     record) is **not** refused by this check: the call goes on as it does today. The check needs
     coordinates to compare, and a receptor that cannot be read is the preparer's business
     (gap G1; it also keeps the stand-in receptors of Stages 12b, 16 and 21 working).
   - The contract page gains the Errors row and the Semantics sentence, as a minor version (1.4.0).
3. **Empty requests (R11-3, R11-5).**
   - `prepare_ligands` with `ligand_paths: []`, `prepare_proteins` with `protein_paths: []`,
     `convert_docked_poses` with `pose_results: []` and `download_structures` with nothing to
     download each answer `status: "failed"`.
     - Each carries one entry naming the missing input, shaped as `prepare_ligands` does today
       (`tool: "request"`). Which list field the downloader puts its entry in is fixed at
       approval; the checks read any list field (gap G3).
     - The downloader writes no `ligands_download_meta.json`.
   - `run_docking` with `ligand_paths: []` is refused with `-32000` and a message naming the empty
     `ligand_paths`, and starts no process.
   - The dead branch is gone. The docstrings, `common/batch_status.py`, GLOSSARY's **Partial** entry
     and the four contract pages state one rule.
   - A non-empty dock where every ligand fails keeps its message
     (`Moldina execution failed for all ligands: <id>: …`, Stage 16's frozen check).
4. **Unreadable SDF records (R11-4).**
   - An SDF of three records whose second RDKit cannot read gives:
     - two prepared ligands with ids `<stem>_1` and `<stem>_3`
     - one `errors` entry naming the file and record 2
     - `status: "partial"`
   - `molecule_index` and `molecule_count` are file positions and the file's record count.
   - An SDF whose every record is unreadable still fails as today (`No valid molecules in …`).
   - Contract `ligand-preparer` 1.3.0 documents it.
5. **Applied values (R10-13).**
   - `run_docking`'s result carries the values the dock ran with, after clamping: `exhaustiveness`,
     `population`, `num_modes` and `energy_range`. This is an additive field in the moldina-runner
     contract.
   - The bounds (those four and pH) are read from one checked-in config file under `common/`.
     The runner, `ui/core/form.py` and the CLI's parameter validation all read it, and no copy of
     the numbers is left in code.
   - The GUI form and the CLI refuse an out-of-range pH or exhaustiveness and name the bounds.
   - The saved bundle's metadata records the applied values from the result: `exhaustiveness: 1000`
     cannot be saved as 1000 for a dock that ran at 64. The field name is fixed at approval; the
     checks search the metadata for the values (gap G7).
   - "No copy of the numbers is left in code" is checked as: the runner's four bound constants are
     gone, and the clamp, the form and the CLI all read the config (gap G4).
6. **Stale poses (issue r11-01).** A dock into an `output_dir` that already holds
   `<id>_out.pdbqt` from an earlier run, in which Moldina writes no new file, reports that ligand
   as failed, not with the old poses.
7. **Pose formats (issue r11-06).** `convert_docked_poses` with `formats: ["pdbqt"]` reports in
   its reply that the format was not written. It does not silently write the other three. The
   reply field is fixed at approval; the checks require that some string in the reply names the
   format and that `status` is not `ok` (gap G6).
8. **Records.**
   - Each contract change (envelope 1.3.0, moldina-runner 1.4.0, ligand-preparer 1.3.0,
     protein-preparer and rcsb-downloader minor rows for the empty-request rule) has its changelog
     row, with the "no documented client is affected" judgement for each consumer the page lists.
   - `python3 tools/check_contracts.py` is clean.
   - `docs/adr/0004-contract-tightening-as-a-minor-version.md` records the rule.
   - R13 runs the compatibility checks.

## Real-data example
On a throwaway stack (`tools/stack_harness.py up --tag s24`), with 1HSG and MK1 downloaded through
the stack:
- `run_docking` with a box centred 60 Å away from the protein is refused before any file appears.
- The 1HSG crystal box docks as before.
- A `download_structures` call with `ligand_ids: "MK1"` is answered `-32602`, where today it
  fetches M, K and 1.
- An SDF with one broken record prepares the other records with their file-position ids.
- The redocking validation (`-m validation`) stays inside its 2.0 Å gate on the `s24` images.

## Design
Batch contract only (P-2.4): the detailed design (slices, seams, files, risks) is written when the
stage starts, against the code as it then is. Researched 2026-12-24 against `3e84d03`.

### What the code does today
- **Envelope.**
  - `MCPTool.validate_arguments` (`common/mcp_base.py:98-107`) checks required and unknown names
    only. Its caller answers `-32602` (`:266-268`).
  - Each parameter's declared `type` is carried by `MCPToolParameter` (`common/schemas.py:8-19`)
    and set through `build_tool_parameters` (`common/mcp_tooling.py:26-46`).
  - The two per-tool guards R11 added in the downloader (`services/rcsb_downloader/__init__.py:416,418`)
    raise `ValueError`, so they answer `-32000`. The envelope check moves them to `-32602`.
  - `common/path_confinement.py:56` wraps a bare string path in a list. A string `ligand_paths`
    therefore reaches the handler today.
- **Box.**
  - `require_docking_box` (`common/docking_box.py:44`) checks shape only. It is called at
    `services/moldina_runner/__init__.py:906`, before any file is written.
  - `common/pdb_geometry.parse_atom_coordinates` reads ATOM records only.
  - `prepared_pdb_path` (`services/protein_preparer/naming.py:30-37`) names the PDB written beside
    the PDBQT.
  - `run_docking`'s status enum is `ok|partial|stopped`. A whole-run failure is a `-32000` tool
    error (`docs/contracts/moldina-runner.md:63,143-154`), so a refusal needs no new status value.
- **Empty requests.**
  - The dock's `elif not results` (`:1079-1082`) runs before the unreachable `elif not ligand_paths`
    (`:1095-1097`).
  - The two preparers name what is missing. The ligand preparer uses `empty_request_error()`
    (`status.py:40-42`, `tool: "request"`); the protein preparer adds an entry with no `tool` key
    (`__init__.py:622-623`).
  - `convert_docked_poses` (`:588-638`) and `download_structures` (`:504-513`) answer `failed` with
    no reason, and the downloader still writes its meta file.
- **SDF.** `_read_sdf_records` (`services/ligand_preparer/__init__.py:172-173`) drops `None`
  records. The ids and `molecule_index` count parsed records (`:1012-1024`).
- **Bounds.**
  - The runner clamps with hard-coded constants (`services/moldina_runner/__init__.py:117-158`)
    and only logs a warning. The result carries no applied values: they are written only to
    `parameters_<run_id>.txt`.
  - pH has no bounds anywhere.
  - `.importlinter`'s `deployed-parts-independent` contract keeps `ui` and `llm_orchestrator` from
    importing `services.moldina_runner`, so a shared bounds file must live under `common/`.

### Public interface (used by the acceptance checks)
- **Envelope:**
  - `MCPTool.validate_arguments(arguments) -> tuple[bool, Optional[str]]` (unchanged signature).
  - Error reply: `{"code": -32602, "message": "<name> must be <article> <type>, not <article> <json type>"}`.
    The exact wording is fixed at approval; the checks match the argument name and the declared type.
  - Harness: `harness.probe_server(tools, **settings)`, `harness.auth_headers()` and
    `harness.stubbed_tool_server(service, root)` (in-process Flask `test_client`, as Stages 13 and
    16 call Tools).
- **`run_docking`:**
  - Unchanged arguments.
  - New refusal: `-32000` before any file is written.
  - New result field `applied` (`{exhaustiveness, population, num_modes, energy_range}`).
  - Harness: `harness.moldina_runner_printing(root, stdout, *, stderr="", poses=2)`. New
    (built in the first slice, as `acceptance.md` specifies): `harness.receptor_with_atoms_at(path, coords)`,
    a small prepared receptor PDB and PDBQT pair.
- **Empty requests:** each Tool's existing reply shape, with one entry naming the missing input.
- **SDF:** `prepare_ligands` with `harness.stubbed_ligand_preparer(root)` at the host tier, and the
  real RDKit path at the chemistry tier (`mcp-ligand-preparer-test`, CLAUDE.md's chemistry command;
  a new chemistry file joins the CI `chemistry` job and that command in the build). New harness
  builder: `harness.sdf_with_unreadable_record(path, *, records=3, bad=2)`.
- **Bounds:**
  - Config `common/docking_bounds.json`, read by `common/docking_bounds.py`:
    - `load_bounds() -> DockingBounds`
    - `DockingBounds.issue(name, value) -> Optional[str]`
  - The form's `collect_form_params` and the CLI's validation call it.
- **Contracts:**
  - `contracts/<name>/` schemas and examples, checked by `python3 tools/check_contracts.py`.
  - Pages `docs/contracts/{mcp-envelope,moldina-runner,ligand-preparer,protein-preparer,rcsb-downloader}.md`
    and `docs/API.md`.

### Forks (settled by the owner, 2026-12-24)
1. **R11-4's `molecule_index` meaning:** file positions. The ids stop shifting, which is the
   defect; a file with no bad record reads the same as before. (Rejected: keeping "parsed records"
   and adding a separate `record` field, which leaves the shifting ids in place.)
2. **R11-2's refusal shape:** a whole-run `-32000` before anything is written. There is one box per
   call, and the status enum is unchanged. (Rejected: a `failed_ligands` entry per ligand with
   `status: "partial"`, which widens the contract for a whole-call condition.)
3. **The empty-request rule for `run_docking`:** a `-32000` refusal. Its status enum has no
   `failed`, and a dock with no ligand has nothing to report on. (Rejected: adding `failed` to the
   enum, a wider contract change.)

### Exit criteria checked where
- Host tier: 1-3, 5-8 (stubs), and 4 through the stubbed preparer.
- Chemistry tier: 4 with RDKit.
- `-m docker`: a live envelope call per Tool on a throwaway stack (1, 3).
- `-m validation`: the redocking gate is the guard on 2 and 5. It is run at close.

### Open defects and triggers
- **Folded in:**
  - `.scratch/r11-findings/issues/03` (R11-5), `08` (R11-4), `01` (stale poses), `06` (formats)
  - `.scratch/stage12b-findings/issues/01` (the empty dock, R11-3)
  - `.scratch/r3-findings/issues/02` (a dock missing the receptor reports 0.000: R11-2, which the
    owner kept open for this)
  - Future Work R10-13 (its trigger, "the runner reports the values it applied", is this stage)
  - The R6-18 ADR
- **Left:**
  - `.scratch/r11-findings/issues/02`: a policy across all services.
  - `04`, `05`, `07`: RCSB search and probe behaviour; no Q1 output is wrong.
  - `09`: needs `/amend-acceptance 6`, not code.
  - `.scratch/stage12b-findings/issues/04`: assembly log naming; no wrong result.
  - `.scratch/stage4-findings/issues/01`: the RCSB mol format.
  - `.scratch/stage5-findings/issues/01`-`03`: receptor chemistry; their own investigation.
  - `.scratch/r6-findings/issues/08`'s preparer half: with the compose limits.
  - Future Work R11-26..R11-41: deepening and docs rows. Their triggers are not this stage.

### Conflicts with frozen checks (resolved by `/amend-acceptance 3 4 6b 12b 16`, 2026-12-24)
Each followed from an owner decision, and each is amended. The rows below are now pinned to this
stage's promise and are red until it is built:
- `tests/characterization/12b/test_12b_screening_unchanged.py::test_an_empty_ligand_list_is_refused_by_a_message_naming_ligand_paths`
  (was `…::test_an_empty_ligand_list_raises_today_whatever_the_docstring_says`, which pinned
  today's message that names nothing).
- `tests/characterization/3/test_ligand_preparer_unchanged.py::test_an_unreadable_record_is_reported_and_the_records_after_it_keep_their_ids`
  (was `…::test_an_unparseable_record_inside_an_sdf_is_skipped_during_parsing`, which pinned
  `errors == []` and the shifted ids). Its sibling
  `::test_an_sdf_whose_every_record_is_unreadable_is_still_a_named_failure` pins the half of EC4
  this stage leaves alone, and is green before and after.
- `tests/characterization/16/test_16_requests_unchanged.py::test_a_conversion_of_no_poses_is_a_failed_result_naming_the_missing_input`
  (was `…::test_a_conversion_of_no_poses_is_a_failed_result`, which pinned the empty conversion's
  reasonless reply).

None of the frozen checks asserts that a string is accepted where a list is declared, so R11-1
needs no amendment. Stage 14's envelope checks keep their code set, because only the `-32602`
row's text grows.

The acceptance-author found one more:
- **Stages 4 and 6b dock a real receptor with a box that holds none of its atoms.**
  `tests/acceptance/4/stage4_support.dock`, `tests/characterization/4/char4_support` and
  `tests/characterization/6b/test_6b_status_unchanged.py` dock
  `tests/golden/2/6LU7.receptor.pdbqt` at `center=(1,2,3)`, `box_size=(20,20,20)`. That receptor
  spans x -51.1..-0.2, y -20.6..46.2, z 28.0..88.0, so the box holds **zero** ATOM records and
  every docking row of `test_stage4_per_run_files.py`, `test_stage4_stems_and_live_runs.py`,
  `test_stage4_terminal_states.py`, `test_stage4_timeouts.py`,
  `test_moldina_runner_unchanged.py` and `test_6b_status_unchanged.py` would be refused before
  reaching what it checks. The checks themselves are about per-run files, terminal states and
  timeouts, not about the box, so moving the numbers keeps each one's promise.
  Amended: the boxes are now `center=(-26, 13, 59)`, which holds 467 of the receptor's 2,918 ATOM
  records. `test_two_runs_into_one_folder_leave_both_docking_boxes_intact` needs two boxes, and
  its second one, `center=(40.5, -12.25, 7)`, held zero atoms as well; it is now
  `(-40.5, 12.25, 47)`, which holds 517. Both stages' rows pass before and after this stage.
  Two rows keep a box off the receptor, each for a checked reason: Stage 4's tool-timeout row,
  whose receptor file is never created (EC2 lets an unreadable receptor through, and a repo path
  there would be refused by path confinement), and Stage 4's real-dock rows, already at
  `(-10, 12, 68)` with 299 atoms inside.

Stages 12b, 16 and 21's stand-in receptors (`ATOM\n`, `X\n`, a path that does not exist) are
**not** in conflict, because EC2 does not refuse a receptor whose coordinates cannot be read.

### Detailed design (2026-12-25, against `098977d`)
Settled at approval ("fixed at approval" items):
- The type message: `Invalid params: <name> must be <a|an> <declared type>, not <a|an> <json type>`
  (JSON names: string, number, boolean, array, object). `any` takes every shape; `null` skips the
  check; `integer` refuses a bool and a non-integral number; `number` refuses a bool.
- The downloader's empty-request entry goes into `errors` (no `failed_ligands` widening).
- The empty-request entry everywhere: `{"tool": "request", "error": "<input> is empty: nothing to <verb>"}`.
- EC7's reply field: an `errors` entry `{"tool": "convert_docked_poses", "format": "<name>",
  "error": "pose format '<name>' is not written (written: sdf, pdb, mol2)"}`; `status` is `failed`
  when nothing was written, `partial` when a mixed request wrote the rest.
- EC5's metadata field: the bundle's `parameters` carry the applied values in place of the
  requested ones (one `exhaustiveness` in the document), plus `applied` beside them.

### Build order
1. **Envelope types (EC1).** `MCPTool.validate_arguments` gains the type check after the two
   existing checks (`common/mcp_base.py`); the downloader's two `ValueError` guards go. Docs:
   `docs/contracts/mcp-envelope.md` 1.3.0, `docs/API.md`'s `-32602` row; contract example in
   `contracts/mcp-envelope/` if the page has one per error. Depends on nothing.
2. **Box against receptor (EC2).** `common/docking_box.py` gains `box_holds_any(center, size,
   coords)` (inclusive faces); the runner reads coordinates through `pdb_geometry` from
   `prepared_pdb_path(receptor)` or the PDBQT, after the run-id and stem refusals and before
   `output_dir` is created. Harness `receptor_with_atoms_at`. Page moldina-runner (Errors,
   Semantics). Unit tests for the geometry rule.
3. **Empty requests (EC3).** The two preparers, the converter and the downloader use one helper
   (`common/batch_status.empty_request_entry`); the dock raises `MCPToolError` naming
   `ligand_paths` before anything; the dead branch goes. Docstrings, `common/batch_status.py`,
   GLOSSARY **Partial**, the four pages (protein-preparer and rcsb-downloader 1.3.0 rows).
4. **SDF positions (EC4).** `_read_sdf_records` keeps `None` at its file position; the caller
   numbers ids and `molecule_index` by position, adds one `errors` entry per `None`, and
   keeps "No valid molecules in …" when every record is `None`. The stand-in reader in
   `tests/service_stubs.py` and the harness builder `sdf_with_unreadable_record` agree on the
   bad-record marker. `tests/test_ligand_preparer.py:335` updates with it. The chemistry file
   joins the CI `chemistry` job and CLAUDE.md's chemistry command. Page ligand-preparer 1.3.0.
5. **Stale poses and formats (EC6, EC7).** The runner removes `<id>_out.pdbqt` before it starts
   a ligand's process (so a run that writes none fails, and the next reader finds no stale
   file); `convert_docked_poses` writes only the formats it knows and reports the rest. Harness
   `moldina_runner_writing_nothing`. Page ligand-preparer (the format row).
6. **Bounds and applied values (EC5).** `common/docking_bounds.json` + `common/docking_bounds.py`
   (`load_bounds`, `DockingBounds.clamp/issue`); the runner clamps through it and returns
   `applied`; `ui/core/form.py` refuses out-of-range pH and exhaustiveness; `WorkflowParser`
   lists an out-of-range bounded Parameter in `missing_required` with a prompt line naming the
   bounds (and the CLI's clarification loop asks for it again); `_write_bundle_contents` reads
   the dock result's `applied` from `workflow_results.json`. Harness `docking_bounds`,
   `form_params`, `cli_parameter_issues`, `saved_bundle_metadata`. Pages moldina-runner
   (`applied`, 1.4.0), saved-bundle; contract schemas and examples.
7. **Records (EC8).** ADR 0004; changelog judgements per consumer; `tools/check_contracts.py`
   and `tools/ci_guard.py` green; `.scratch` issues closed.

### Seams and risks
- The type check runs on every Tool call of every service: the probes of Stages 13, 16, 17, 19
  and the contract suites declare `any`; the orchestrator sends `protein_id: None`. A5 pins both.
- The box check reads the receptor for every dock: the stand-in receptors of 12b/16/21 have no
  parseable ATOM, and EC2 lets them through.
- Removing a stale pose file before the process: `_check_unique_stems` already refuses two
  ligands sharing a stem, so a removal cannot hit another ligand of the same run.
- The CLI's clarification loop must ask again for a bounded Parameter rather than loop on an
  unknown name (`nlp_orchestrator._collect_missing_parameters`).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/24/`
- Characterisation: none new. The behaviour this stage changes is pinned by Stages 3, 12b and 16's
  characterisation, which the amendments update.
- Port contract suite: none (no new port). The contract tier's producer checks (`tests/contract/14`)
  gain the new examples through `contracts/`.
- Eval set: none (no LLM behaviour).

## Working notes
- 2026-12-25: `/amend-acceptance 3` done and committed (`0974140`). Stage 3 stays DONE; the
  amended rows need no new code (the chemistry tier measures 82 passed against this stage's
  build), so nothing was left to build but the stale docstring the acceptance-author noticed:
  `convert_docked_poses` still documented `formats` as "unrecognized values are ignored"
  (`d991849`). Waiting on the owner's `/approve-stage 3` to re-freeze; then the close report's
  one red row is the last item and the stage goes CLOSED.
- 2026-12-25, at the close: the chemistry tier on the `s24` images found a third frozen row in
  conflict with this stage, `tests/characterization/3/test_pose_conversion_unchanged.py::test_an_unknown_format_falls_back_to_all_three`
  (EC7). It is chemistry-tier only, so neither the host suite nor the approval-time sweep saw it.
  The stage stays open at `/amend-acceptance 3`; everything else is built and green, and the
  close report below records every check that ran.
- 2026-12-25, at the close: mutation testing measured only the seven small `common/` and status
  modules; the eleven larger changed files are left to R13's pass, as the close report says. The
  two real survivors it found (`box_holds_any`'s low face, `empty_request_error`'s verb) are
  killed by rows added to `tests/test_receptor_box.py` and `tests/test_empty_request_rule.py`.
- 2026-12-25, slice 1 (envelope types) built. Two frozen rows conflict with EC1 and need the owner
  (`/amend-acceptance`); neither can pass without changing the test:
  - `tests/acceptance/24/test_stage24_declared_types.py::test_every_array_and_object_argument_of_every_tool_is_type_checked[search_ligands]`
    and its Docker twin `test_stage24_docker.py::test_live_every_array_and_object_argument_is_refused_with_32602[search_ligands]`
    assert that every Tool declares an `array` or `object` parameter. `search_ligands` declares
    only `name: string` and `max_results: number`, so EC1 holds for it vacuously; the rows need
    the `assert declared` dropped for a Tool with none (`/amend-acceptance 24`).
  - `tests/characterization/16/test_16_requests_unchanged.py::test_a_deliberate_refusal_reaches_the_caller_with_its_message[max-results]`
    pins `max_results: "lots"` as the handler's `-32000`; EC1 makes a string where `number` is
    declared `-32602` before the handler (`/amend-acceptance 16`: another case, e.g. a negative
    `max_results`, keeps the row's promise that a handler's `ValueError` reaches the caller).
- 2026-12-25, slices 2-6 built: the box check (`common/receptor_files.py`, `box_holds_any`), one
  empty-request rule (`common/batch_status.empty_request_entry`), SDF file positions (checked at
  the chemistry tier in `mcp-ligand-preparer-test:r12`: 93 passed), stale poses and unwritable
  formats, and the bounds config with `applied`. Decisions taken while building, each recorded in
  the detailed design's "settled at approval" list: the type message's wording, `errors` for the
  downloader's entry, the empty-request sentence, EC7's `errors` entry with `format`, and the
  bundle's `parameters` carrying the applied numbers with `applied` beside them.
- Two things the spec tests caught that the design did not name: the orchestrator's
  `step_outcome._download_notes` had to read the downloader's new `errors` (Stage 14's frozen
  contract row), and `tools/list`'s `returns` maps had to gain `errors` and `applied` (Stage 14's
  frozen row). `APPLIED_PARAMS` lives in `common/docking_bounds.py` because import-linter keeps
  `llm_orchestrator` from importing `services.moldina_runner`.
- 2026-12-25: every slice of the Build order is built and committed; the host suite is 8685
  passed with only the two rows below red, the chemistry tier 93 passed
  (`mcp-ligand-preparer-test:r12`), the GUI tier 296 passed (`mcp-docking-ui-test:r12`),
  `tools/check_contracts.py` and `tools/ci_guard.py` clean. The close is waiting on the owner's
  `/amend-acceptance 24 16` (the two conflicts named above); nothing else is open. Still to run
  at close, on this stage's own images: `-m docker` (A9, A19) and the redocking validation (A42).
- Python edits on this Windows tree: write with `newline` kept (`open(..., newline="")`);
  `Path.write_text` writes CRLF, and Stage 18's check refuses CRLF in a file with `eol=lf`.
- 2026-12-25: started (the batch line typed again). Drift check against `098977d`: M1 (`common/mcp_base.py`,
  the four services, `common/docking_box.py`, `common/pdb_geometry.py`) is unchanged since the design. The
  front-end half moved with Stage 23 and the design absorbs it: the CLI's parameter validation is
  `WorkflowParser.validate_workflow` with `format_missing_prompt`, over Stage 23's table
  `workflow_definition.PARAMETERS`; the bundle's `metadata.json` is written by
  `interactive_session._write_bundle_contents` (both front ends), and the dock's result sits in the Job's
  `workflow_results.json`; `contracts/saved-bundle` gained fields in Stage 23.
- 2026-12-24, owner: R11-1..R11-4 as recommended; R10-13 as recommended (runner reports applied
  values, bounds in checked-in config). Its runner half is placed here.
- 2026-12-24, owner: all three forks settled as recommended - file positions for the SDF ids, a
  whole-run `-32000` when the box misses the receptor, a `-32000` for an empty dock.
- 2026-12-24: `/amend-acceptance 3 4 6b 12b 16` done and committed, one commit per stage. For the
  build:
  - `tests/test_ligand_preparer.py::test_prepare_ligands_from_file_skips_unparseable_records`
    (line 335) asserts the old behaviour - `errors == []` and ids `_1`, `_2` - with a docstring
    calling the silent skip deliberate. It is a unit test, not a spec test, so this stage's build
    updates it with the code (G2). The conflicts section above did not name it.
  - Where the box-against-receptor check goes matters: the runner's order today is unknown
    algorithm, then `require_docking_box` (shape, `services/moldina_runner/__init__.py:906`), then
    `validate_run_id`, then `_check_unique_stems`. A box check placed right after
    `require_docking_box` pre-empts the run-id and duplicate-stem refusals for any request that
    pairs an off-receptor box with a bad id or a duplicate stem. The frozen rows do not pair them,
    so either position passes; put it after those two refusals.
  - EC3 promises for `run_docking` only "`-32000` ... and starts no process", while this stage's
    own acceptance row also asserts `output_dir` stays empty (EC2 states that explicitly, EC3 does
    not). Stage 12b's re-pinned row asserts only what EC3 promises.
  - EC3 fixes the empty-request entry's shape (`tool: "request"`) but neither its id key nor its
    sentence; the amended rows in Stages 12b and 16 assert neither, so the build may choose.
  - `acceptance.md` still cites the three characterisation rows by their pre-amendment names (the
    conflicts list above carries the current ones). That file is the acceptance-author's to write,
    so it is left for whoever next runs it for this stage.
  - `.scratch/r11-findings/issues/08` still reads `Status: open (needs the owner: the behaviour is
    pinned by a spec test)`. The amendment has undone that: the spec test now requires EC4's
    behaviour, so only the code is left. Correct that line when this stage's build reaches the
    issue (`.scratch` counts as code to the hooks, so it cannot be committed before then). The
    issue already names the unit test at `tests/test_ligand_preparer.py:335-352`.

## Close report (2026-12-25)

**Delivered:** The envelope now refuses an argument that does not have its declared type
(`-32602`, naming the argument and the type), so `ligand_ids: "MK1"` is answered instead of
fetched one character at a time. `run_docking` refuses a box that holds no atom of the receptor
before it writes anything, refuses an empty `ligand_paths`, removes a stale pose file before each
unit, and reports the search numbers it ran with in `applied`. The four batch Tools answer an
empty request with one `tool: "request"` entry naming the missing input, the ligand preparer
reports every SDF record RDKit cannot read and keeps file positions as ids, and
`convert_docked_poses` reports a format it cannot write instead of replacing it with the three it
can. The five bounded docking parameters' ranges moved into `common/docking_bounds.json`, read by
the runner, the GUI form and the CLI alike, and the saved bundle records the applied numbers.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `8688 passed, 291 skipped, 262
deselected in 1146.80s` · spec tests: `tests/acceptance/24` 109 passed, 1 skipped, 13 deselected
(host) and 13 passed, 1 skipped (`-m docker`, `s24` stack `dockingtest-ffe836e5`);
characterisation — Stages 2, 3, 12b and 16's rows run in their tiers, all green once the owner
amended the one conflicting Stage 3 row (below) · chemistry tier
(`mcp-ligand-preparer-test:s24`) 250 passed ·
receptor tier (`mcp-protein-preparer-test:s24`) 108 passed · GUI tier
(`mcp-docking-ui-test:s24`) 296 passed · lint / types / architecture: `pre-commit run
--all-files` all Passed (gitleaks, ruff, import-linter, mypy); `tools/ratchet.py count` →
`ruff_baseline=88 importlinter_ignores=0`, unchanged; `tools/check_contracts.py` and
`tools/ci_guard.py` clean.
**Rewires:** none · **Harness:** `git diff --stat stage-24-start..HEAD -- tests/harness` →
`tests/harness/__init__.py | 133 +++` · `harness-ok` lines: none added (24 before, 24 after).
**Build mode:** in this session · main-session compactions: not measured.
**Mutation testing:** `tools/mutate.sh --tag s24 common/mcp_base.py common/docking_box.py
common/receptor_files.py common/docking_bounds.py common/batch_status.py
services/ligand_preparer/status.py services/protein_preparer/naming.py` → 648/719 killed
(90.1%; 54 survived, 16 no tests, 1 timeout) · not covered (budget): the eleven other changed
source files (`services/moldina_runner/__init__.py`, `services/ligand_preparer/__init__.py`,
`services/rcsb_downloader/__init__.py`, `services/protein_preparer/__init__.py`, the three
changed `services/llm_orchestrator/` modules, the two `server.py` files, `ui/core/form.py`,
`nlp_orchestrator.py`) · triage: 23 survivors in the functions this stage added or changed;
**7 killed by new tests**, 16 equivalent · elsewhere: 31, counts only (`common/mcp_base.py`'s
older functions — the pool, `_answer`, `_handle_tool_call`, `check_path_arguments`, `run` — which
the plan's Future Work already records as log-only or unobservable).
- Killed: `box_holds_any`'s `c - s / 2` → `c - s * 2` and `lo <= value` → `lo < value` (the low
  face was never measured: every case sat on or past the **high** face) — two rows added to
  `tests/test_receptor_box.py`; `receptor_atoms`'s four `errors="replace"` mutants (a receptor
  with a non-UTF-8 byte now has a test); `empty_request_error`'s `verb` → `None` (nothing
  asserted that the two ligand Tools pass their own verb).
- Equivalent (re-run of the three files: 103/129 killed, the 12 below the only survivors): nine
  `strict=True` → `False`/`None`/absent in `box_holds_any` (all three sequences are always
  length 3), three `encoding="utf-8"` variants in `receptor_atoms` and two in `load_bounds` (the
  container's default encoding is UTF-8, so no test can tell them apart), `_json_type`'s fallback
  branch (reached only by `None`, which `validate_arguments` treats as absent) and
  `_with_article`'s `'aeiou'` → `'XXaeiouXX'` (no declared type name begins with `X`).

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| A frozen Stage 3 characterisation row pins the behaviour EC7 replaces | `tests/characterization/3/test_pose_conversion_unchanged.py::test_an_unknown_format_falls_back_to_all_three` | chemistry tier on `mcp-ligand-preparer-test:s24`: `formats=("xyz",)` no longer yields `sdf_path`, `pdb_path`, `mol2_path` | **The owner types `/amend-acceptance 3`** — the row is a spec test and cannot be changed here (G2) | resolved the same day: amended and re-frozen (`0974140`, `1e505e9`); not a defect |
| The redocking affinity tolerance missed once on 1STP/moldina and passed on the re-run | `tests/validation/test_redocking.py::test_the_affinity_statistic_is_inside_its_committed_tolerance` | `DOCKING_IMAGE_TAG=s24 python3 -m pytest tests/validation -m validation`: first run `1STP/moldina: affinity -6.8 kcal/mol is outside the recorded -5.7 +/- 1.0` (repeats `[-6.9, -6.1, -6.8]`), second run 15 passed | Leave the gate as it is. It is the documented flake, not a regression: the RMSD gate held in both runs, the recorded baseline's own five repeats span -5.1 to -6.9 (its repeat 1, -6.9, is itself outside the band its median sets), and `common/docking_bounds.json` carries the same numbers the deleted `_*_BOUNDS` constants did, so nothing this stage changed can move a score. Worth a row, because the band is narrower than the method's own spread on this complex | plan Future Work |

**3. Docs updated:** `docs/API.md` (the `-32602` case, the request order, `formats`, the empty
`ligand_paths`, the box-against-receptor refusal, `applied`), `docs/DOCKING_PARAMETERS.md` (a
"Where the ranges live" section for the five bounded parameters),
`docs/LIGAND_PREPARATION.md` (the supplier keeps its `None`s; ids are file positions; an
unreadable record is reported), the six contract pages (`mcp-envelope` 1.3.0, `moldina-runner`
1.4.0, `ligand-preparer` 1.3.0, `protein-preparer` 1.3.0, `rcsb-downloader` 1.3.0, `saved-bundle`
1.2.0, each with its changelog row), `docs/architecture.md` (`receptor_files`,
`docking_bounds`), `docs/adr/0004-contract-tightening-as-a-minor-version.md` (new) · pre-existing
drift fixed: none found beyond the above · GLOSSARY: **Partial** no longer makes an empty dock an
exception; no new terms.

**4. Acceptance run sheet** (the two manual rows; A1-A40 are executable):

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A41 | each consumer the page lists is named in the judgement, with the reason it is unaffected | Read each changed page's Consumers row against its new changelog row. Four judgements named fewer consumers than their page lists, and each was extended after checking the code: the envelope's now names `benchmark_docking.py` (it sends `ligand_paths`, `center` and `box_size` as lists, `benchmark_docking.py:364-378`); the ligand preparer's names the Results and Comparison views, the pose viewer and the saved-bundle writer (none reads `molecule_index` or `molecule_count` — the keys appear nowhere outside the producer) and the redocking tier (`formats: ["sdf"]`, `tools/redocking_run.py:204`); the protein preparer's names the two views, the bundle writer and the redocking tier; the downloader's names the CLI's `search_ligands`, which the row does not touch; the saved bundle's judgement now matches its Consumers row (no code reads a bundle back). `python3 tools/check_contracts.py` clean afterwards |
| A42 | the three complexes stay inside the 2.0 Å gate (`docs/benchmarks/redocking.md`), so neither the box check nor the bounds config changed what a real dock does | `DOCKING_IMAGE_TAG=s24 python3 -m pytest tests/validation -m validation` → first run `1 failed, 14 passed` (the affinity tolerance on 1STP/moldina; the RMSD gate held), re-run as `docs/benchmarks/redocking.md` directs → `15 passed in 138.15s`. The RMSD gate held in both runs; the affinity miss is the row in "Unfixed issues" |

Executable acceptance tests: `python3 -m pytest tests/acceptance/24` → `109 passed, 1 skipped, 13
deselected`; `DOCKING_IMAGE_TAG=s24 python3 -m pytest tests/acceptance/24 -m docker` → `13 passed,
1 skipped, 109 deselected` · acceptance files unchanged since approval: amended on 2026-12-25
(`48c5927`, re-frozen the same day), nothing since.

**5. Real-data example:** a throwaway stack of the `s24` images, 1HSG and MK1 fetched through it
from RCSB, then the stage's claims against that real receptor and ligand:

```
--- 1. download_structures with ligand_ids: "MK1" (a string where an array is declared)
{"code": -32602, "message": "Invalid params: ligand_ids must be an array, not a string"}

--- 2. the real fetch of 1HSG and MK1
{"status": "ok",
 "protein_path": "/app/orchestrator_output/s24demo/downloads/1HSG.pdb",
 "ligand_paths": ["/app/orchestrator_output/s24demo/downloads/MK1.sdf"]}

--- 3. receptor prepared: /app/orchestrator_output/s24demo/prepared/1HSG.pdbqt
--- 4. ligand prepared:   /app/orchestrator_output/s24demo/prepared/MK1.pdbqt

--- 5. a box centred 60 A away from the real 1HSG receptor
{"code": -32000, "message": "Tool execution failed: the Docking box (center
 [73.07300000000001, 82.467, 65.557], size [24.9, 20.2, 20.0]) holds no atom of the receptor
 /app/orchestrator_output/s24demo/prepared/1HSG.pdbqt"}
    output_dir after the refusal: ls: cannot access '.../dock_off': No such file or directory

--- 6. the 1HSG crystal box, asked for with exhaustiveness 1000
{"status": "ok",
 "applied": {"energy_range": 100.0, "exhaustiveness": 64, "num_modes": 9, "population": 500},
 "successful": 1, "failed": 0}
    best affinity: -9.1

--- 7. convert_docked_poses asked for a format it never writes
{"status": "partial",
 "errors": [{"tool": "convert_docked_poses", "format": "pdbqt",
             "error": "pose format 'pdbqt' is not written (written: sdf, pdb, mol2)"}],
 "converted": [{"ligand_id": "MK1", "conversion_method": "meeko", "num_poses": 9}]}
```

EC4's half of the example (an SDF with one unreadable record) is shown by the chemistry tier
instead: a hand-written three-record SDF whose second record breaks the connection table is
rejected by `SDMolSupplier` as a whole file, so the record-level case needs the harness's
`sdf_with_unreadable_record`, which `tests/acceptance/24/test_stage24_sdf_records_chemistry.py`
runs against real RDKit (4 passed).

**6. Secrets scan:** `gitleaks detect --log-opts="stage-24-start..HEAD"` → 12 commits scanned, no
leaks found; `git diff stage-24-start..HEAD | grep -nE 'key|token|secret|password|BEGIN .*PRIVATE
KEY|Authorization:|sk-|ghp_|glpat-|AKIA'` matched only prose about the shared secret, no values.
`.gitignore` still covers `.env`, `ui_settings/` and the output folders.

**7. Commits in this stage:**

```
1e505e9 docs(3): re-freeze acceptance
8108055 docs(plan): stage 3 amended, waiting on its re-freeze
d991849 docs(m1): the pose converter's docstring states what it now does
0974140 test(acceptance): amend stage 3
5656f68 docs(24): close report
7974862 test(24): kill the mutation survivors and finish the close sweep
b8ebed3 docs(24,16): re-freeze acceptance
5a64ed8 docs(plan): re-freeze line for stages 24 and 16
d3dd424 test(acceptance): amend stage 16
48c5927 test(acceptance): amend stage 24
5c2e142 docs(24): build complete, the close waits on two amendments
c9935ad feat(m1): the dock reports the values it applied, from one checked-in bounds config
c171a1f fix(m1): a stale pose file is never this run's, and an unwritable format is reported
589fb8b fix(m1): an unreadable SDF record is reported and the records after it keep their ids
53314d5 feat(m1): one rule for a request with nothing in it
1710bb1 feat(m1): a dock refuses a box that holds no receptor atom
3b0dfef feat(m1): the envelope checks each argument against its declared type
2ef98d7 docs(24): detailed design
```

Status: CLOSED. No throwaway stack or image of this close is left behind (`docker compose ls`
shows no `dockingtest-` project).

**The one blocker, and how it cleared:** one frozen spec row contradicted EC7, found by the
chemistry tier (it never runs on the host, which is why the approval-time conflict sweep missed
it). `tests/characterization/3/test_pose_conversion_unchanged.py::test_an_unknown_format_falls_back_to_all_three`
asserted that `formats=("xyz",)` still yields `sdf_path`, `pdb_path` and `mol2_path` — "an
unrecognised value never produces nothing" — which is exactly the silent replacement EC7 removes
(issue r11-06). The owner typed `/amend-acceptance 3`; the `acceptance-author` re-aimed the row
(a named `errors` entry, nothing written, no `*_path` keys) and added a mixed-request row
(`("xyz", "sdf")` writes the sdf and reports the `xyz`), and `/approve-stage 3` re-froze them.
The row's promise survives: an unrecognised value now produces a named reason rather than
nothing. The amended set needed no new code — the chemistry tier on the same `s24` images reads
250 passed — and Stage 3 stayed DONE throughout.
