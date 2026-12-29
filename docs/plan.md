# Docking platform — Workplan

**Next step:** owner: choose the next milestone (security hardening is recommended; or ports and contracts). No work item is open: batch 26 27 28 with review R14 and the fix `fix-ci-ratchet-noqa` are all accepted (2026-12-29) and pushed. CI is green at `aaed7ab` (both workflows). Stages 12b, 13, 23, 24 and 28 are re-frozen (2026-12-29). To close with the next work item's first commit (issue files need an open one): `.scratch/stage28-findings/issues/01-stage-24s-changelog-row-check-follows-whatever-version-a-page-publishes.md`, resolved by `2e6a12a` (the test it names is in `test_stage24_records.py`); and `.scratch/stage28-findings/issues/02-server-py-cannot-be-mutation-tested-with-stage-28s-spec-folder.md`, resolved by `076dc8d` (the mutation run with `--acceptance 28` completes, 2026-12-29). **The plan's stage table ends at R14**, so there is no next stage to approve. See "Also waiting" for the commands that are still untyped, and the Future Work table and the issue tracker for what a new plan or batch could be drawn from — that choice is the owner's.

**Also waiting:** owner. **The plan's stage table ends at R14** — there is no next stage to approve, so a new plan, or a batch drawn from the Future Work table and the issue tracker, is the owner's call; the two issues marked `ready-for-human` are `.scratch/r0-baseline/issues/05-stage-c-ports-and-contracts.md` and `.scratch/r0-baseline/issues/06-stage-f-security-hardening.md`. Open decisions, none blocking: two of R14's four, which the report `docs/reviews/R14-2026-12-28.md` carries with a recommendation each (R14-2 the clarification filter's reach, and R14-S5 whether `parameters_<run_id>.txt` losing its PSO `cpu` line is acceptable as a minor version).

# Context
A molecular-docking platform: a chat request, form or CLI command becomes a docking Workflow
(get input files, prepare ligands, prepare protein, dock, visualize). The Workflow runs against
separately deployed MCP tool services, with Sessions that support Reruns, Undo and Saved results.
The codebase was built before the engineering playbook (Stage 0, legacy). The R0 baseline review
recorded its state, and this plan refactors from that review: correctness of the scientific output
first, then state integrity, then the ports and contracts an L3 system owes.

**Decisions already made**
- 2026-12-01 — Architecture level L3 with the Full process profile (owner, during R0; ADR 0001).
- 2026-12-01 — R0 triage accepted as proposed; refactor order is correctness first:
  T → A → B → D3/D1 → C → D2 → F → D → D5 → D7 → D8 (owner, during R0).
- 2026-12-01 — Docking scores must be trustworthy, not merely honestly labelled (owner): the
  receptor PDBQT gets real AutoDock types and partial charges through Meeko's `Polymer` receptor
  path, and `ph` is really applied — pdb2pqr/PROPKA for the receptor, Dimorphite-DL for ligands.
  The hand-written writer stays only as a labelled fallback that reports `charges: none`.
  Rejected: Open Babel `-p` alone (protonates by functional-group rules, with no regard for the
  local protein environment, so it cannot support a defensible exit criterion).
- 2026-12-01 — "Trustworthy" is proven by redocking, not by golden files alone (owner): Stage 5
  re-docks the native ligand of three known complexes and requires the best pose within 2.0 Å RMSD
  of the crystal pose. A complex that honestly misses stops for the owner with its measured number
  and the named options (swap the complex, raise exhaustiveness within the cost budget, or accept
  two of three with the third documented); the threshold is never relaxed to make a stage close (G2).
- 2026-12-01 — Every result records the `preparation_version` and the charge and pH method, and
  the Comparison view warns when it compares results produced by different versions (owner),
  because the preparation fix makes every earlier affinity incomparable.
- 2026-12-01 — The shared base image is split (owner): `mcp-docking-base` keeps the shared core,
  and each service Dockerfile installs its own pinned extras, so the chemistry additions grow only
  the two preparer images. Rejected: one shared `requirements.txt` for every image — it would
  grow `rcsb-downloader`, `moldina-runner` and the UI image for packages they never import, undoing
  part of the lean-install work. The split lands in Stage 1, before Stage 2 needs it, and carries
  per-image hashed pins from the start.
- 2026-12-01 — The orchestrator-to-service shared secret is written into Stages 13 and 14 (owner),
  so the JSON-RPC envelope contract is authored with authentication and X1 reviews it once.
  Rejected: adding it in Stage 17 — a newly required header is a breaking envelope change after
  the only compatibility review, which would need a second review and an envelope v2.
- 2026-12-01 — Cost ceiling (owner): the live LLM tier runs against the local Ollama by default;
  a paid provider is exercised only when the owner asks, on its cheapest model, with a few calls at
  most, and never in CI. The validation tier has a stated wall-clock budget per run (Q7).
- 2026-12-01 — Stage ids are flat numbers in the accepted order, with the R0 working letter in the
  stage name (owner); the R0 groups A, B, C, D and F are split so each stage closes in one pass.
- 2026-12-01 — Stage 1 (T) doubles as the playbook's Stage 0: test tiers and markers, the
  spec-test layout, the throwaway-stack harness, lint, types, mutation tooling, contract tooling,
  the docs tree and the architecture tool (owner).
- 2026-12-01 — Lint and types: ruff repo-wide with a baseline; mypy on `common/` and
  `services/llm_orchestrator/` only, reporting from Stage 1 and blocking from Stage 15 (owner).
  Rejected: repo-wide mypy — a baseline of thousands of errors on untyped code that nobody reads.
- 2026-12-01 — Four modules take a Tier-3 gate each: M1 tool services (the four services plus
  `common/mcp_base`, `mcp_client`, `pdb_geometry`, `docking_algorithm`, `docking_stop`, `schemas`),
  M2 orchestrator and state (`services/llm_orchestrator`, `common/file_io`, `job_log`, `param_diff`,
  `config`, `path_utils`, `utils`, `file_utils`, `http_retry`, `mcp_tooling`), M3 front ends (`ui`,
  `ui/core`, `ui_nice`, `nlp_orchestrator.py`), M4 entry points and tooling (`installer/`,
  `docker_build.*`, the example and benchmark scripts, CI workflows, the test and lint config, the
  docs tree). Every file in the repo belongs to exactly one module.
- 2026-12-01 — One contract stage produces all six MCP tool contracts, the shared JSON-RPC envelope
  and the job-folder tree (owner), because every tool goes through `common/mcp_base`; the producing
  stage writes its own result-field section as those fields land.
- 2026-12-01 — The import-contract ratchet is an exit criterion, not Future Work (owner): R0-A1's
  six lines are deleted by Stages 10 and 20, R0-A2's one line by Stage 11, reaching 0 at Stage 20
  (Stage 6b deleted one R0-A1 line early, 2026-12-05; R3).
- 2026-12-01 — Live validation runs as a throwaway compose project with its own output volume,
  never against the owner's running stack (owner).
- 2026-12-02 — Receptor cofactors (owner, during Stage 2 design): the Meeko `Polymer` path drops
  every non-standard residue, because pdb2pqr does — measured on 6LU7, whose N3 inhibitor
  (`PJE`, `02J`, `010`) is dropped entirely, with only water controllable. So `remove_heteroatoms`
  and `keep_residues` cannot be honoured on the trustworthy path. Stage 2 drops and *reports*: every
  result lists `dropped_residues`, and a non-empty `keep_residues` warns that it was not honoured.
  Rejected: falling back to the hand-written writer when `keep_residues` is set (it would return an
  untrustworthy receptor precisely when the caller asked for more chemistry), and failing the
  receptor outright (it removes a documented parameter's only behaviour without need).
  Cofactor-bearing receptors need Meeko residue templates — Future Work.
- 2026-12-02 — What the receptor fix actually changes (owner, during Stage 2 design): the engine is
  AutoDock Vina (`moldina --help`: `--scoring arg (=vina)`) and the Vina scoring function has no
  electrostatic term, so it ignores the PDBQT charge column; charges reach the score only under
  `--scoring ad4`. The affinity change therefore comes from the atom types (aromatic `A`: 0 → 213 on
  6LU7; backbone N: `NA` → `N`), not from the charges. Real charges are still produced and still
  asserted — a zero-filled column is a lie about what was computed, and `ad4`/`vinardo` stay
  available — but the design, the contract and `docs/API.md` say this plainly, so Stage 5's
  redocking is not read as evidence about charges.

- 2026-12-02 — Metal-coordinated ligands are supported (owner, during Stage 3 design): today's RCSB
  `HEM_ideal.sdf` puts `M CHG -1` on the two Fe-coordinated pyrrole nitrogens, which makes RDKit's
  valence model reject them during Gasteiger charging, after which Meeko 0.8 raises a bare
  `UnboundLocalError`. Setting the formal charge to 0 on an N/O/S that carries a negative charge and
  coordinates one of Fe, Zn, Mg, Mn, Cu, Co, Ni or Ca makes HEM prepare (types
  `{C: 34, N: 4, Fe: 1, OA: 4, HD: 2}`, `TORSDOF 10`) and the real Moldina binary docks that PDBQT
  (exit 0, best −5.388 kcal/mol). Those are the repair's own numbers; through the whole pipeline at
  the default pH 7.4 the two propionates ionise, giving `{C: 34, N: 4, Fe: 1, OA: 4}` and
  `TORSDOF 8`, which docks equally. Every applied repair is named in the result's `repairs` list, and
  the repair is narrow enough that counter-ion salts such as sodium acetate still fail. Rejected:
  a typed "unsupported: metal-coordinated ligand" error with the capability deferred (it would leave
  a common cofactor undockable although the fix is measured and works), and gating the repair behind
  a new parameter (a second code path, off by default, for something that works).
- 2026-12-02 — Ligand `ph` keeps the input's coordinates (owner, during Stage 3 design):
  Dimorphite-DL 2.1.0 is SMILES-in/SMILES-out, so the protonation is computed on the molecular graph
  at `precision=0.0` (one deterministic state per pH) and written back onto the input molecule
  through a charge-stripped canonical ordering, which maps every atom exactly. A ligand handed in at
  its crystal pose therefore keeps that geometry. Rejected: rebuilding 3D from the protonated SMILES
  (it would discard every input's coordinates, a new integrity problem in a stage that exists to
  close them), and failing on an ambiguous site (common ligands would fail at physiological pH).
  Ligand `ph` is a functional-group and pKa-table rule, weaker evidence than the receptor's PROPKA
  titration, and the docs, the contract and every result say so.
- 2026-12-02 — The hand-written ligand PDBQT writer is deleted, not labelled (agent, during Stage 3
  design, under the owner's "trustworthy, not merely labelled" rule): the real Moldina binary
  refuses its output outright (`PDBQT parsing error: Unknown or inappropriate tag found in flex
  residue or ligand`), so there is no degraded-but-usable result to label. Open Babel stays as a
  labelled fallback that forces the batch to `partial`.
- 2026-12-03 — Per-run docking files carry a run id (owner, during Stage 4 design): `center_<run_id>.txt`,
  `parameters_<run_id>.txt`, `docking_progress_<run_id>.json` and `STOP_REQUESTED_<run_id>`, with
  the orchestrator minting the id, writing `docking_results/current_docking_run.json` before the
  call, and the GUI and `benchmark_docking.py` finding the run through that pointer (old folders
  read through the fixed names). `moldina-runner` also refuses a second live run per `output_dir`,
  because the per-ligand pose and log files keep their stem names. Rejected: keeping the fixed
  names and relying on the refusal alone (the agent's recommendation; it leaves a later run able to
  overwrite an earlier run's Docking box and a stale stop flag able to stop the next run).
- 2026-12-03 — The orchestrator stops its own docking run when its `run_docking` call fails (owner,
  during Stage 4 design): on any exception, including its HTTP timeout, it writes that run's stop
  flag. That is needed because the client timeout (at least 300 s) usually fires long before the
  server's tool timeout (3600 s). This brings an M2 change into Stage 4. Rejected: deferring it to
  Stage 15.
- 2026-12-03 — The validation set is 1HSG, 6W63 and 1STP (owner, during Stage 5 design), replacing
  the 6LU7 and 3PTB of the 2026-12-01 decision, because neither can carry the evidence that
  decision asked for. 6LU7's N3 inhibitor is a six-residue chain (HETATM `02J`/`PJE`/`010` plus
  ALA-VAL-LEU, 49 heavy atoms) covalently bonded to Cys145 (`LINK SG CYS A 145 — C20 PJE C 5`,
  1.79 Å): no single RCSB ideal SDF can rebuild it, Vina docks non-covalently, and pdb2pqr would
  keep its ALA-VAL-LEU in the receptor. 3PTB's receptor can only be built by the labelled fallback
  (`charges: none`), because pdb2pqr writes trypsin's insertion-coded residues 184A/188A/221A and
  Meeko 0.8's `Polymer.from_pqr_string` parses that field with `int()`. 6W63 keeps the Mpro
  chemistry with a non-covalent single-component ligand (X77, 34 heavy atoms) and 1STP keeps the
  small-rigid-ligand case (biotin, 16 heavy atoms); both reach `meeko_polymer` with `charges: amber`
  and `ph_method: propka`, and both measured well inside 2.0 Å. Rejected: fixing the insertion-code
  fallback first (M1 preparation code that Stage 5 is scoped out of, and 3ERT shows a second
  fallback cause), and keeping either complex as a documented miss (the gate would then cover two
  complexes, not three). Both fallback causes are filed in `.scratch/stage5-findings/issues/`.
- 2026-12-04 — The redocking gate is a best-of-three, and the affinity tolerance is ±1.0 on the
  median (owner, during Stage 5 design, replacing the per-complex tolerance decided the day before
  on numbers that turned out to be optimistic). A redocking RMSD must be measured in place
  (`rdMolAlign.CalcRMS`), not after superposition (`GetBestRMS`), which the first draft of the
  design used: aligned, a pose with the right conformation in the wrong place scores 0.0. With the
  corrected measurement the default PSO search fails outright about one run in five on 1HSG
  (5.95 Å) and 1STP (7.83 Å), while every complex's best of five repeats stayed ≤ 1.27 Å, and
  raising `population` to 8000 shrank the outlier without changing its rate. So the gate is: at
  least one of three repeats of the product-default PSO search within 2.0 Å, with the median of the
  three recorded as the drift signal, ±1.0 kcal/mol on the median affinity (the spread among runs
  that found the pose was ≤ 0.8; a failed search drops the affinity 1.5–2.3) and ±0.5 on the single
  Vina run (spread ≤ 0.31). Rejected: a median-of-three gate (≈ 11% flake per complex at the
  measured miss rate) and an every-repeat gate (fails today). Vina mode is gated per complex —
  1HSG and 1STP at 2.0 Å, 6W63 recorded without a mode-1 gate, because Vina ranks an X77 pose
  6.19–6.23 Å from the crystal pose first in 8 of 10 runs at an unchanged affinity (its best of
  nine modes is 1.1–1.7 Å), and exhaustiveness 32 did not change it.
- 2026-12-09 — Copies dock **together in one Docking box** (owner, during Stage 12b design): one
  `run_docking` call, one Moldina invocation with the copies on one `--ligand` flag, and **one**
  affinity for the assembly, marked `affinity_scope: "assembly"` so it is never read as a ligand's.
  Verified against the committed binary that day: two copies of ATP land 10.0–11.6 Å apart with one
  `REMARK VINA RESULT` per mode, and four copies of ATP no longer fit a 24 Å box (−0.1 kcal/mol).
  When a run co-docks, every ligand in that call shares the box, copies and distinct ligands alike.
  Co-docking is cheap in the PSO default (3 s → 7 s for one → two copies) and expensive in Vina mode
  (33.7 s → 1008 s), so the stage bounds the copy count and refuses a call whose estimated budget
  passes the service's `MAX_JOB_RUNTIME_SECONDS` instead of letting it be killed at the limit.
  Rejected: independent repeats of the same dock (that is a `repeats` parameter, not a repeated
  ligand id — Future Work).
- 2026-12-09 — Co-docking happens **only when the caller asks** (owner, during Stage 12b design):
  `co_dock` is an explicit Parameter, default false, so Batch Processing and Ligand folders keep
  screening ligands one invocation each with comparable per-ligand affinities. Rejected: inferring
  it from the input mode (the input mode would decide the science) and co-docking every run (it
  would end ligand screening and make the Comparison's per-ligand rows meaningless).
- 2026-12-08 — "Two ATP" should dock two copies (owner, during Stage 12 design): a new Stage 12b, before
  Stage 14 because it changes the `run_docking` contract; Stage 12 refuses repeated ligand IDs until then.
  A CLI file flag that contradicts an ID the LLM read is refused (owner). Rejected: docking a repeated
  ligand once with a notice, and letting the flag win.
- 2026-12-27 — The batch of Stages 26, 27 and 28 is drawn from the open issues and Future Work
  (owner, during the triage that followed R13): in goes what can give a wrong or misleading result,
  block or confuse a user, risk security or data loss, or is cheap in code the batch opens anyway.
  Cosmetic items, mutation survivors and refactors with no defect behind them stay where they are.
  `.scratch/r0-baseline/issues/05` and `/06` close as bookkeeping: every finding they list is
  claimed by a stage that is DONE (R0-18, R0-20, R0-21, R0-58, R0-59 and R0-62 by Stage 12; R0-13,
  R0-14, R0-44 and R0-85 by Stage 13; R0-46 by Stage 14; R0-86 by Stage 20; R0-43, R0-A2 and R0-61
  by Stage 11; SEC-11 and R0-93 by Stage 18; SEC-04 by Stage 19).
- 2026-12-27 — A first interactive-CLI request that starts with "dock" is read as a workflow
  request (owner, during the batch triage): with no active Job, a `rerun_steps` intent whose text is
  not a bare run command goes to the workflow parser, as the GUI already does with "run 6lu7".
  Rejected: narrowing the intent regex — it is pinned by frozen rows in Stages 7, 9, 11 and 23, and
  it would also change what the rule means while a Job is active.
- 2026-12-27 — A dock's seed is minted, passed and recorded (owner, during the batch triage): the
  orchestrator mints a seed per run, the runner passes it to the binary, and the result, the
  progress file and the saved bundle record it, so a bundle can be re-docked to the same Poses.
  Whether the product-default PSO search honours `--seed` is Stage 27's one open fork, settled by a
  probe before the design is approved; if PSO ignores it, the stage records the seed the binary logs
  and the owner decides what else to do. Rejected: recording the seed without passing it (a bundle
  still could not be reproduced) and taking a caller's seed as well (the widest contract surface for
  a need nobody has reported).
- 2026-12-27 — Per-chain dropped residues get a field of their own (owner, during the batch triage):
  `dropped_residues` keeps its name-only meaning and a second, additive field carries
  (chain, number, name) triples. Rejected: retyping `dropped_residues` to triples — a major version
  of `prepare_proteins` and a full compatibility review, for a field whose readers all tolerate the
  names it carries today.
- 2026-12-27 — The redocking gate stays at three complexes (owner, during the batch triage): 3PTB,
  which Stage 28's insertion-code fix makes preparable on the trustworthy path for the first time,
  and 3ERT are each measured once and recorded in the stage file. Rejected: a fourth complex in the
  gate — it raises the `-m validation` wall clock by about a third and needs a re-baseline, for
  evidence a single measurement already gives (Q7).
- 2026-12-03 — Duplicate ligand stems are refused, not suffixed (agent, during Stage 4 design): a
  suffix would change the ligand id that results, pose files and Comparison rows are keyed by, and
  the workflow itself never produces duplicates.

**Quality attributes** (each checkable, each mapped to a stage or review)
| ID | Attribute | Target | Proven by |
|---|---|---|---|
| Q1 | Scientific integrity | No tool reports success for output its own validator would reject; a parameter that is not applied says so in the result; the receptor PDBQT carries real AutoDock atom types and partial charges | Stages 2, 3, 4 exit criteria; Stage 5 redocking (best pose ≤ 2.0 Å in-place RMSD, affinity within the recorded tolerance); correctness pass of every Tier-2; R11 |
| Q2 | State integrity | A corrupt, concurrent or interrupted write never loses Revision history, and no Pose is ever labelled with Parameters that did not produce it | Stages 6, 6b, 7, 8, 9, 10 exit criteria; R2, R3; R9 |
| Q3 | Front-end parity | The same Session command yields the same decision in the CLI and the GUI, proven by one shared suite run against both front ends | Stages 10, 20 exit criteria; R10 |
| Q4 | Portability | Adding an LLM provider or faking the tool services is a new adapter, a passing contract suite and a config entry — no use-case change | Stages 11, 13, 14, 22 exit criteria; architecture pass of every Tier-2 |
| Q5 | Localhost-desktop security | No unauthenticated caller can write outside its own Job folder; no stored credential reaches a browser client; every base image and action is pinned | Stages 13, 16, 17, 18 exit criteria; R6; R11 |
| Q6 | Suite trustworthiness | The default `pytest` invocation opens no socket and writes no repo state; ruff and scoped mypy run in pre-commit and CI (mypy blocking from Stage 15); the ruff baseline and the `.importlinter` exception count can only shrink, reaching 0 exceptions at Stage 20 | Stage 1 exit criteria (socket guard, CI growth check); Stage 15 (mypy blocking); Stage 20 (ratchet 0); the close checklist of every stage |
| Q7 | Cost and runtime ceiling | Live LLM calls use the local Ollama unless the owner asks otherwise, and a paid provider's suite uses its cheapest model with at most a few calls, never in CI; one `-m validation` run finishes inside its stated wall-clock budget on the owner's host | Stage 1 (markers and the CI guard that no paid provider is configured there); Stage 5 (budget recorded and met); Stage 11 (providers exercised named in the close report); the mechanical-runs line of every review |

**Architecture level:** L3 — evidence: four tool services and the GUI each run in their own container and runtime, talking MCP JSON-RPC over HTTP; plus long-running services, external RCSB and LLM APIs, and CLI, GUI and MCP inbound adapters. ADR: `docs/adr/0001-architecture-level.md`.
**Process profile:** Full (follows the level; workplan guide §10)
**Process:** follows playbook v2.4.8; deviations: (0) X1, the compatibility review, is carried by
R5 inside the batch of Stages 13 and 14 (owner, 2026-12-11) rather than opened by `/compat-review`:
R5 runs X1's scope by the compatibility-review method (§5), writes its findings to their own report,
and both reports are accepted at the R5 stop. Why: the batch's review runs without an owner command
while only one work item is open, R5's scope already overlaps most of X1's, and inside the batch X1
runs right after Stage 14 authors the contracts. A later breaking contract change still gets its own
`/compat-review`; (1) the contract *documents* are completed at
Stage 14 rather than alongside the first producing stage, because the owner's accepted order fixes
the scientific output first — Stages 2, 3 and 4 each write the result-field section of their own
tool contract as those fields land, so Stage 14 assembles rather than invents; (2) acceptance tests
for the stack-dependent stages (5, 13, 14, 16, 17, 18, 19) run at close against a throwaway stack
and not in CI, because they need the Moldina binary and real containers.

# Part 1 — Critical findings
| # | Finding | Why it matters | Resolution |
|---|---|---|---|
| CF-1 | The 10 high R0 findings all report success for wrong output or lost state; the suite passes with every one of them present (R0-41) | A green suite is currently no evidence of correct behaviour | Every **defect** stage fixes its named findings test-first, each with a regression test (G2, tdd); R0-41 is discharged by that rule, not by one stage |
| CF-2 | "Trustworthy scores" had no checkable definition — R0 recommended either real chemistry or an honest "not applied" flag, and the plan cannot leave that open | Without a measured criterion, Stage 2 could close with output nobody can defend | Owner decided real chemistry; Stage 5 makes it checkable (2.0 Å in-place best-pose RMSD on 1HSG, 6W63, 1STP, best of three repeats of the default search) with an affinity tolerance on the median and a pre-agreed stop-and-decide branch on a miss |
| CF-3 | Fixing the receptor changes every affinity the platform has produced; saved bundles from before and after would sit side by side with nothing to tell them apart | A silent comparison across preparation versions is a new scientific defect introduced by the fix | Stage 2 records `preparation_version` plus the charge and pH method in every result and warns in the Comparison view |
| CF-4 | R0 planned behaviour-unchanged refactor stages, but groups T, A and B exist to change behaviour | One exit-criteria template cannot serve both, and "characterisation green" would forbid the fixes | Every stage is labelled **tooling**, **defect** or **structural** (see the Stages legend) |
| CF-5 | Every image is built `FROM mcp-docking-base`, which installs one shared `requirements.txt`, so the new chemistry dependencies would grow five images — including `rcsb-downloader`, `moldina-runner` and the UI, which never import them | A silent image regression would undo delivered lean-install work, and a criterion that only *records* a size delta can never fail | Stage 1 splits the base and gives each service its own pinned extras; Stages 2, 3 and 18 carry a size *ceiling* per image, with the two non-chemistry services and the UI image required not to grow |
| CF-6 | No interchange contract exists for any of the six MCP tools, although the level is L3 (R0-46) | The contract is what makes separately deployed parts safe to change | Stages 2–4 write their own result-field sections; Stage 13 lands the envelope's authentication; Stage 14 assembles all seven contracts; X1 reviews both sides |
| CF-7 | The shared job folder is a real interchange contract that no document covers, and the mount path differs per container | Four services and both front ends read and write it; a shape change breaks them silently | Part 2 lists the whole tree — manifest, checkpoints, results, progress, `job.log`, the Stage 9 run record, `docking_box.json`, `metadata.json`, the per-run files and the per-ligand logs — plus the saved bundle as its own contract |
| CF-8 | ~20 deferred items from Phases 11–19 sat in the archive as one untriaged row | Deferred work with no trigger is work forgotten | Re-triaged into Future Work below, one row each; two are absorbed by R0 findings (the `FileLock` stale-lock item by R0-11 → Stage 6, the `workflow_results.json` merge staleness by Stage 15) |
| CF-9 | `nlp_orchestrator.py` (1691 lines) cannot be checked by import-linter, and it holds Session logic that has already drifted from `ui/core` (R0-8, R0-47) | The one file the architecture tool cannot see is the one that drifted | Stage 10 moves the Session rules into one module both front ends use, with a mechanical proxy (an allow-list of CLI-adapter function names and a line-count bound); R10 reviews the file by hand |
| CF-10 | The plan commits reviewers to live LLM calls across five adapters and repeated real redockings, with no bound on spend or runtime | A reviewer following the plan would spend the owner's credit and hours of CPU, and nothing would call it a violation | Q7, mapped to Stage 1's CI guard, Stage 5's budget, Stage 11's named providers and every review's mechanical-runs line |
| CF-11 | The plan's own architecture target ("L2 inside each part") is scheduled by no stage: Stage 20 takes the ratchet to 0 but adds no A1/A2 contract and no slices | After Stage 22 the stated target would still be unmet, and the next reviewer would read the silence as an oversight | Deliberate: the parts stay flat-module L2-minus inside, recorded as a Future Work row with its trigger (a third inbound adapter, a second docking engine, or a second use-case family in either part). Stage 20's close notes it in ADR 0001 rather than leaving it implied |
| CF-12 | Stage 2's whole narrative rests on the Meeko version the image happens to resolve (`requirements.txt` says `meeko>=0.5.0`, unpinned), and it commits a golden PDBQT file while pinning was deferred to Stage 18 | An approved design could be invalidated by a surprise (G8), or the golden file could break on an unrelated rebuild | Stage 1's per-service extras pin the chemistry stack to exact versions; Stage 2's design records the resolved versions before approval and its golden file carries them. The probe on 2026-12-01 found Meeko 0.8.0, RDKit 2026.09.1, gemmi 0.7.5 and Open Babel 3.1.0 in `mcp-protein-preparer:latest`; pdb2pqr, PROPKA and Dimorphite-DL are absent, and their packaging cost is unverified until Stage 1 installs them |

# Part 2 — Interchange contracts
| Contract | Producer | Consumers | Format | Version | Location | Compatibility policy |
|---|---|---|---|---|---|---|
| JSON-RPC envelope (`/mcp`, `tools/list`, `tool_call`, error codes, the shared-secret header) | `common/mcp_base` in all four services | orchestrator via the tool-call port; any MCP client | JSON-RPC 2.0 over HTTP | v1 (authenticated from Stage 13) | `docs/contracts/mcp-envelope.md` | Additive only; a new error code is a minor version; codes follow the spec (-32700/-32600/-32602). A change to the authentication requirement is a major version and needs a compatibility review |
| `search_ligands`, `download_structures` | `rcsb-downloader` | orchestrator | JSON schema + examples | v1 | `docs/contracts/rcsb-downloader.md` | Additive fields; a removed or retyped field is a major version with both sides in one stage |
| `prepare_ligands`, `convert_docked_poses` | `ligand-preparer` | orchestrator | JSON schema + examples | v1 | `docs/contracts/ligand-preparer.md` | As above; `preparation_version`, `ph_applied` and a `partial` status are required result fields from Stage 3 |
| `prepare_proteins` | `protein-preparer` | orchestrator | JSON schema + examples | v1 | `docs/contracts/protein-preparer.md` | As above; `charges`, `ph_applied` and `preparation_version` are required result fields from Stage 2 |
| `run_docking` | `moldina-runner` | orchestrator | JSON schema + examples | v1 | `docs/contracts/moldina-runner.md` | As above; from Stage 4 `run_id`, `failed_ligands` and a `partial` status are result fields, and a terminal progress state (`completed`/`failed`/`stopped`) is required. From Stage 12b the optional request field `co_dock` and the result fields `affinity_scope`, `co_dock`, `ligand_ids`, `ligand_paths` are part of v1 (additive); a co-dock result is one entry for the assembly |
| Job folder tree: `workflow_manifest.json`, `checkpoints/`, `workflow_results.json`, `job.log`, the run record (Stage 9), `docking_box.json` (Jobs from before Stage 10), the per-run files (`center_<run_id>.txt`, `parameters_<run_id>.txt`, `docking_progress_<run_id>.json`, `STOP_REQUESTED_<run_id>`, and the pointer `current_docking_run.json`; fixed names before Stage 4) and `docking_results/*_moldina_output.log` | orchestrator and `moldina-runner` | both front ends, Comparison, Results view, the pose parser | JSON and text files on the shared volume, mounted at a different path per container (`common/path_utils`) | v1 | `docs/contracts/job-folder.md` | Additive keys only; every reader tolerates unknown keys and missing optional ones; a shape or filename change needs a compatibility review. The run-id-suffixed per-run filenames are part of the contract from Stage 4 (readers keep the fixed-name fallback), and the log format from Stage 21. From Stage 12b a per-ligand file may be named for a co-docked assembly (`complex_2xATP_out.pdbqt`, `complex_2xATP_moldina_output.log`, `complex_2xATP_poses.sdf`): new values, not a new shape |
| Saved results bundle: `saved_results/<name>/` with `metadata.json`, `docking_box.json`, poses and the results snapshot | the save gate (`ui/core/save_results`, shared with the CLI from Stage 10) | people; no code reads a bundle back (the Results view's downloads skip `saved_results/`) | JSON + pose files | v1 | `docs/contracts/saved-bundle.md` | Additive keys only; `preparation_version` is required from Stage 2, and readers warn rather than fail on an older bundle |

# Part 3 — Tooling and architecture
Decided at Stage 1 (which plays the playbook's Stage-0 role; the rows below are its target state).
- Local dev: Docker Compose, Python 3.12 · CI: GitHub Actions — `tests.yml`: `test` (Linux and
  Windows), `gui-tier`, `chemistry`, `receptor-chemistry`, `real-docking`; `ci.yml`: `lint`,
  `types`, `ratchet`, `architecture`, `contracts`, `ci-guard`, `secrets`, `accepted-push` ·
  Runtime: Docker Compose, one container per tool service
- Dependencies: a split base — `mcp-docking-base` installs the shared core, each service Dockerfile
  installs its own extras, every file pinned to exact versions with hashes (CF-5); the chemistry
  stack (rdkit, meeko, gemmi, pdb2pqr, propka, dimorphite-dl) lives only in the two preparer images
- Stack: Flask + waitress (MCP services), NiceGUI (GUI), RDKit/Meeko/gemmi + pdb2pqr/PROPKA/
  Dimorphite-DL (chemistry, from Stage 2), Moldina binary (docking); lint `ruff` (pinned via
  pre-commit, baseline that can only shrink), types `mypy` on `common/` and
  `services/llm_orchestrator/` (reporting from Stage 1, blocking from Stage 15), mutation testing
  `mutmut` with `paths_to_mutate` configured in Stage 1 and run per stage close
- Test tiers: unit · contract and integration against fakes and recorded fixtures (hermetic, what
  CI runs) · spec tests per stage (`tests/acceptance/<id>/`, `tests/characterization/<id>/`,
  `tests/contract/<id>/`, written by the acceptance-author) · GUI tier and chemistry tier in their
  images · live tier, opt-in (`-m integration`) · redocking validation, opt-in (`-m validation`,
  Stage 5). The default invocation selects none of the opt-in tiers and opens no socket (Stage 1's
  socket guard). The throwaway-stack harness (its own project name, its own output volume,
  teardown on pass and on failure) is a Stage 1 deliverable used by every stack-dependent stage
- Contract tooling: JSON Schema per tool plus committed request/response examples, validated by
  `jsonschema` in the `contracts` tier; each side keeps its pinned copy of the examples and CI
  checks both against the schema (chosen in Stage 1)
- Architecture: parts stay flat-module inside (CF-11); ports — `BaseLLMClient` (true external,
  Stage 11 gains fake + contract suite), tool-call port (remote but owned, Stage 13),
  `StructureSource` (true external, Stage 22); composition roots `services/*/server.py`,
  `ui_nice/app.py`, `nlp_orchestrator.py::main`; enforcement `lint-imports` (`.importlinter`,
  no ratchet exception left since Stage 20), in pre-commit and the CI `architecture` job, with a
  check that the exception count cannot grow
- Process: engineering playbook v3 (adopted 2026-12-11, after Stage 12b's acceptance). Work runs
  in batches of up to three stages and the review that ends them (Stages 13 and 14 are the first, ended by R5, which carries X1),
  accepted together at that review. Why: two owner commands per batch instead of two per stage,
  and the remaining stages already form review-ended groups. The spec gate
  (`.playbook/spec_gate.py`, loaded by the root `conftest.py`) skips the spec tests of a stage
  that has no `stage-<id>-start` tag, so stages planned ahead don't fail the suite.
  `PLAYBOOK_RUN_ALL_SPECS=1` runs them all. Every CI job that runs pytest checks out with
  `fetch-depth: 0`, because a shallow clone is an error for the gate. Spec tests build what they
  need through `tests/harness/`, which the builder owns and which holds construction only (the gate
  lints it), so a refactor changes the harness or rewires an import, not the frozen test
  file. Done stages move their construction into the harness only when a planned stage would
  break their spec tests (owner decision, 2026-12-11): /plan-stage for the batch of Stages 13 and 14 names
  those stages, and one `/approve-fix v3-harness` migrates them before the batch is approved.
  Why: about 130 spec files across 14 done stages, most of which no planned change touches
- Docs tree: README, docs/install.md, docs/architecture.md, docs/security.md, GLOSSARY.md,
  docs/contracts/, docs/adr/, docs/reviews/, docs/stages/, docs/devlog.md, docs/benchmarks/

# Stages
Kind: **tooling** = build, test and docs infrastructure; no product behaviour changes.
**defect** = the named findings get regression tests, everything else stays characterisation-green.
**structural** = behaviour unchanged, characterisation green, named ratchet lines deleted.
The stage-close checklist (Tier 1) applies to every stage, review stages included; Full profile
adds mutation testing on each stage's changed files.

| ID | Delivers | Status | File |
|---|---|---|---|
| 0 | Legacy: the platform as built before the playbook | DONE (2026-12-01) | [stage](stages/0/stage.md) |
| R0 | Baseline review: as-is architecture, glossary, level ADR, import-contract ratchet, triaged report | DONE (2026-12-01) | [stage](stages/R0/stage.md) |
| 1 | T — foundations: tiers, markers, spec-test layout, split base with pinned extras, throwaway-stack harness, ruff, mypy, mutmut, contract tooling, docs tree (tooling) | DONE (2026-12-02; check amended and re-approved 2026-12-05) | [stage](stages/1/stage.md) |
| 2 | A1 — receptor preparation integrity: real types and charges, applied pH, `preparation_version` (defect) | DONE (2026-12-02) | [stage](stages/2/stage.md) |
| 3 | A2 — ligand preparation integrity: Meeko failures, fallbacks, applied pH (defect) | DONE (2026-12-03) | [stage](stages/3/stage.md) |
| R1 | Review: Stages 1–3 (Tier 2) | DONE (2026-12-03) | [stage](stages/R1/stage.md) |
| 4 | A3 — docking runner and RCSB result integrity: terminal states, per-run isolation, cache atomicity (defect) | DONE (2026-12-03) | [stage](stages/4/stage.md) |
| 5 | A4 — redocking validation harness: 1HSG, 6W63 and 1STP, ≤ 2.0 Å, affinity baseline (defect) | DONE (2026-12-04) | [stage](stages/5/stage.md) |
| 6 | B1 — file I/O and Revision allocation: corrupt vs missing, lock ownership, one locked section (defect) | DONE (2026-12-04; spec amended 2026-12-05 and 2026-12-06) | [stage](stages/6/stage.md) |
| R2 | Review: Stages 4–6 (Tier 2) | DONE (2026-12-04) | [stage](stages/R2/stage.md) |
| 6b | B1b — orchestrator inputs, config bounds and tolerant readers (defect) | DONE (2026-12-05) | [stage](stages/6b/stage.md) |
| 7 | B2 — GUI form and run guards (defect) | DONE (2026-12-05) | [stage](stages/7/stage.md) |
| 8 | B3 — CLI gates and Session commands (defect) | DONE (2026-12-06) | [stage](stages/8/stage.md) |
| R3 | Review: Stages 6b–8 (Tier 2) | DONE (2026-12-07) | [stage](stages/R3/stage.md) |
| 9 | D3 — persisted Job run record: the Revision each completed run used (structural) | DONE (2026-12-07) | [stage](stages/9/stage.md) |
| 10 | D1 — one Session module for both front ends (structural) | DONE (2026-12-07; check amended and re-approved 2026-12-07) | [stage](stages/10/stage.md) |
| 11 | C1 — LLM port: typed errors, fake, contract suite (structural) | DONE (2026-12-07) | [stage](stages/11/stage.md) |
| R4 | Review: Stages 9–11 (Tier 2) | DONE (2026-12-08) | [stage](stages/R4/stage.md) |
| 12 | C2 — LLM-boundary validation and parser hardening (defect) | DONE (2026-12-09; acceptance amended and re-accepted, no code change; delivered 2026-12-08) | [stage](stages/12/stage.md) |
| 12b | Copies of a ligand dock: co-docking in one box ("two ATP") (feature) | DONE (2026-12-09) | [stage](stages/12b/stage.md) |
| 13 | C3 — tool-call port, fake, JSON-RPC error codes, shared secret, injected config (structural) | DONE (2026-12-15, with review R5) | [stage](stages/13/stage.md) |
| 14 | C4 — interchange contracts: six tools, the envelope, the job folder, the saved bundle (structural) | DONE (2026-12-15, with review R5; acceptance amended and re-approved 2026-12-15) | [stage](stages/14/stage.md) |
| X1 | Cross-module compatibility review: both sides against the contracts | DONE (2026-12-15, carried by R5; `docs/reviews/compat-orchestrator-services-2026-12-15.md`) | [stage](stages/X1/stage.md) |
| R5 | Review: Stages 12–14 (Tier 2), with X1's compatibility checks | DONE (2026-12-15) | [stage](stages/R5/stage.md) |
| 15 | D2 — step-table Workflow runner; mypy becomes blocking (structural) | DONE (2026-12-17) | [stage](stages/15/stage.md) |
| 16 | F1 — credential exposure, Host checks and mounts (defect) | DONE (2026-12-17) | [stage](stages/16/stage.md) |
| 17 | F2 — path confinement and input bounds (defect) | DONE (2026-12-17) | [stage](stages/17/stage.md) |
| R6 | Review: Stages 15–17 (Tier 2) | DONE (2026-12-17) | [stage](stages/R6/stage.md) |
| 18 | F3 — supply chain and image slimming (defect) | DONE (2026-12-18) | [stage](stages/18/stage.md) |
| 19 | D — installer, build and example scripts (defect) | DONE (2026-12-18) | [stage](stages/19/stage.md) |
| 19b | D — docs pass: every docs-auditor item, no open item left in a code comment (defect) | DONE (2026-12-18) | [stage](stages/19b/stage.md) |
| R7 | Review: Stages 18–19b (Tier 2) | DONE (2026-12-18) | [stage](stages/R7/stage.md) |
| 20 | D5 — one Intent recognition module; ratchet to 0 (structural) | DONE (2026-12-22) | [stage](stages/20/stage.md) |
| 21 | D7 — one Pose table parser (structural) | DONE (2026-12-22) | [stage](stages/21/stage.md) |
| 22 | D8 — `StructureSource` port for RCSB (structural) | DONE (2026-12-22) | [stage](stages/22/stage.md) |
| R8 | Review: Stages 20–22 (Tier 2) | DONE (2026-12-22) | [stage](stages/R8/stage.md) |
| R9 | Review: M2 orchestrator and state — Tier 3, the module's acceptance gate | DONE (2026-12-22) (M2 declared done 2026-12-27, after Stage 23 and R13) | [stage](stages/R9/stage.md) |
| R10 | Review: M3 front ends — Tier 3, the module's acceptance gate | DONE (2026-12-23) (M3 declared done 2026-12-27, after Stage 23 and R13) | [stage](stages/R10/stage.md) |
| R11 | Review: M1 tool services — Tier 3, the module's acceptance gate | DONE (2026-12-23) (M1 declared done 2026-12-27, after Stage 24 and R13) | [stage](stages/R11/stage.md) |
| R12 | Review: M4 entry points and tooling — Tier 3, the module's acceptance gate | DONE (2026-12-24) (M4 declared done 2026-12-27, after Stage 25 and R13) | [stage](stages/R12/stage.md) |
| 23 | M2 hardening: R9's remaining gaps (structural, defect) | DONE (2026-12-27, with review R13; closed 2026-12-24; batch 23 24 25 → R13, stop after close; R9's decisions taken 2026-12-23, R10's 2026-12-24) | [stage](stages/23/stage.md) |
| 24 | M1 hardening: R11's Q1 gaps (box vs receptor, an empty dock, dropped SDF records) and the envelope type check | DONE (2026-12-27, with review R13; closed 2026-12-25; batch 23 24 25 → R13, approved 2026-12-24; R11's decisions taken 2026-12-24; forced `/amend-acceptance 3` and 24, 16, all re-frozen) | [stage](stages/24/stage.md) |
| 25 | M4 hardening: the Q6 guards, the ratchet, the installer under WSL, mutation over the image tiers | DONE (2026-12-27, with review R13; closed 2026-12-26; batch 23 24 25 → R13, approved 2026-12-24; R12's decisions taken 2026-12-24) | [stage](stages/25/stage.md) |
| R13 | Review: Stages 23–25 (Tier 2), with the compatibility checks of Stage 24's envelope change | DONE (2026-12-27) | [stage](stages/R13/stage.md) |
| 26 | The request path says what the user said: a clarification answer changes only the parameter it names, and a first CLI "dock …" request starts a Job (defect) | DONE (2026-12-29, with review R14; closed 2026-12-28; batch 26 27 28 → R14, approved 2026-12-28) | [stage](stages/26/stage.md) |
| 27 | A dock can be reproduced: a minted seed passed to the binary and recorded in the result, the progress file and the saved bundle (defect) | DONE (2026-12-29, with review R14; closed 2026-12-28; batch 26 27 28 → R14; acceptance amended and re-frozen 2026-12-28) | [stage](stages/27/stage.md) |
| 28 | A receptor is prepared trustworthily, or says exactly why: insertion-coded residues renumbered, dropped residues reported per chain (defect) | DONE (2026-12-29, with review R14; closed 2026-12-28; batch 26 27 28 → R14, approved 2026-12-28) | [stage](stages/28/stage.md) |
| R14 | Review: Stages 26–28 (Tier 2), with the compatibility checks of the `run_docking` seed field and the `prepare_proteins` additions | DONE (2026-12-29; ended batch 26 27 28) | [stage](stages/R14/stage.md) |

Fixes between stages: [devlog](devlog.md). Ids are unique in the repo.

# Known issues
Open defects live in the issue tracker: every folder under `.scratch/` (`r0-baseline/issues/`
holds one file per R0 stage group; the `stage<id>-findings/`, `r<n>-findings/` and topic folders
one file per issue). Each stage header names the issue file and the finding ids it closes; the issue file's
`Status:` line moves when the stage closes.

Aliases from the R0 report, so no id looks unassigned: SEC-06 is R0-57 and SEC-12 is R0-56 (both
Stage 17); SEC-04 is Stage 19. Four findings are deliberately split across two stages, each noted
in the stage headers: R0-8 (symptom in Stage 8, root in Stage 10), R0-76 (protein in Stage 2,
ligand in Stage 3), R0-A1 (2 ratchet lines in Stage 10, 3 in Stage 20) and SEC-02 (authentication in
Stage 13, path confinement in Stage 17). R0-41 ("a regression test per fix") is discharged by CF-1's
rule for every defect stage rather than owned by one stage.

| Issue | Where | Found in | Recommendation |
|---|---|---|---|
| R0-78, accepted as a documented risk: `MoldinaRunner` is built lazily without a lock, so two threads can both probe | `run_docking_handler` in `services/moldina_runner/server.py` | R0 | Leave: the duplicate work is a benign double probe. Revisit only if construction gains a side effect |

# Future Work
| Item | Reason deferred | Trigger to revisit | Links |
|---|---|---|---|
| `services/protein_preparer/server.py`'s first mutation measurement: 260 mutants, 59 killed, 165 survived, 36 reached by no test. Besides description texts, the survivors include changed defaults (`ph` 7.4 to 8.4, `add_hydrogens`, `remove_waters`, `remove_heteroatoms`) and `keep_residues` not being passed on | Measured in the base image against the host tier and Stage 28's specs, where the tests that need RDKit skip (`tests/test_mcp_contract.py` among them), so some survivors may die in the chemistry or receptor tier; not triaged | The next change to the protein preparer's server: run it again with `--tier chemistry` or `--tier receptor`, then pin the defaults that still survive | `docs/stages/28/stage.md`; `docs/reviews/R14-2026-12-28.md` (R14-6) |
| The validation launcher's six `E402` suppressions and three more in frozen spec files (`tests/acceptance/27/stage27_support.py` BLE001, both stage-28 files' `stage28_support` import): five of them are what reddened the batch's acceptance push | `tools/redocking_run.py` runs as `python -I …`, and `-I` implies `-E`, so `PYTHONPATH` is ignored and the cwd is off `sys.path`: the `sys.path.insert` and the imports after it are the file's correct pattern, and dropping `-I` or merging the imports to lower a counter would be worse code | The next change to the launcher's invocation (with R12-41); the three frozen ones need `/amend-acceptance 27 28` | `docs/devlog.md` (fix-ci-ratchet-noqa); `.scratch/r13-findings/issues/01-frozen-spec-files-add-suppressions-the-ci-ratchet-refuses.md` (the same class at R13) |
| Stage 5's frozen check `test_the_benchmark_note_explains_the_two_measured_properties_the_gates_rest_on` calls the redocking search "seedless" in its docstring; since Stage 27 every repeat is docked with a minted seed of its own, which the report records | Only the docstring is stale: what it asserts (the note explains the repeats and 6W63's ranking) is unchanged and still true, and a spec file is amended only on the owner's word | The next `/amend-acceptance 5` | `tests/acceptance/5/test_stage5_baseline_and_harness.py`; `docs/benchmarks/redocking.md` |
| A receptor that falls back to the manual RDKit writer reports neither `dropped_residue_ids` nor `renumbered_residues`, so what that arm dropped is still only a list of names | Both fields are optional and the fallback renumbers nothing; reporting its drops means reading the RDKit arm's own loss, which Stage 28 kept out of scope | The next stage that changes the fallback writer, or a user asks what the fallback dropped | `docs/stages/28/stage.md`; `services/protein_preparer/receptor.py` |
| 23 surviving mutants in `nlp_orchestrator._collect_missing_parameters_hybrid` whose per-mutant diffs the runner did not print, and ~820 more in the file's older functions (`_main` 172, `_process_workflow` 116, the help text and the command handlers); 1595 of 2578 killed, 69 timeouts | Triaging the 23 needs a run scoped to one function, which `tools/mutate.sh` cannot do (it takes files), and a second whole-file run costs about 2 h 40 min. The branch the stage added to `_dispatch_intent` has no survivor at all | The tooling can scope a run to a function (with R13-29), or the next stage that changes the clarification filter | `docs/reviews/R14-2026-12-28.md` |
| R14-8: with no Job, `rerun the dock`, `run all steps` and `rerun everything` reach the request parser instead of "No active job yet", because the anchored run-command filler list does not hold `dock`, `steps`, `all` or `everything` | Widening the list widens EC6, which the owner approved as `run`, `rerun`, `start docking`, and a frozen characterisation table of 48 intent rows reads the regex | The stage that takes R14-2's conversation decision; the two are the same conversation | `docs/reviews/R14-2026-12-28.md`; `services/llm_orchestrator/intent.py` `_RUN_COMMAND_RE` |
| R14-S6: a source line truncated between columns 21 and 26 contributes no dropped residue, where the name-only reader before Stage 28 contributed its name (both dropped-residue fields now read atom lines at `len(line) >= 27`) | Accepted: such a line stops inside the residue field and is malformed, and the two fields agreeing about what they can read is the point of the stage | The next change to receptor cleaning, with R2-9 | `docs/reviews/R14-2026-12-28.md`; `services/protein_preparer/receptor.py` `_residue_triples` |
| R14-Std6: the `(chain, number, name)` residue triple travels through four functions as a bare tuple in an untyped `set`, and `_write_receptor_pair` takes two path-and-text pairs as four `Any` parameters | A type for the triple is a small refactor with no defect behind it today, and mypy does not cover `services/protein_preparer/` | The fallback arm reports its own dropped residues, which gives the triple its third caller | `docs/reviews/R14-2026-12-28.md` |
| R5-8: a co-dock copy of a ligand RCSB resolves from a name collapses to one dock, because copies are counted by the downloaded file's stem | Unreachable today: the Workflow always sends `enable_name_resolution: False`, so a name never resolves on that path | The stage that turns name resolution on in the Workflow | `docs/reviews/R5-2026-12-15.md`; `services/llm_orchestrator/ligand_inputs.py` `downloaded_per_copy` docstring |
| R5-18: `tools/stack_harness.py up` generates the stack's secret and discards it, so driving a CLI-made stack by hand needs `docker inspect` | It changes the harness's CLI, which a review should not | The owner next drives a throwaway stack by hand | `docs/reviews/R5-2026-12-15.md` |
| R5-19: the JSON-RPC codes have two homes (`common/tool_port` and `common/mcp_base`), and the fake writes a literal -32601 | A Flask-free module both import touches every service's imports | The next stage that changes the envelope's codes | `docs/reviews/R5-2026-12-15.md` |
| R5-20: about 90 builder tests use a `Mock` port rather than the contract-tested `FakeToolServices`, so they skip the port's own promises | About 90 call sites; Stage 15's new tests use `FakeToolServices` | A stage of its own, or the next review that finds a `Mock` hiding a port promise | `docs/reviews/R5-2026-12-15.md`; `tests/tool_doubles.py` |
| R5-21: 45 mutation survivors in `tools/check_contracts.py`'s older functions (`check`, `main`, `_load`, `_pointer`, `_schemas`); the ones in `check`'s branches matter, since the checker is a CI gate | R5-3's tests killed the survivors around the validator choice; the rest need tests of `check`'s own branches | The next stage that changes the checker | `docs/reviews/R5-2026-12-15.md`; Stage 14 close report |
| R5-22: Step 1 copies the download's status, so a mixed local/remote Step reports `failed` although it delivered every local input | Needs a design decision about what `partial` means for a Step with local and remote inputs | A stage that decides what `partial` means for mixed inputs, or a user reports the wrong line (Stage 15 moved the Step into a table row and left it: structural stage) | `docs/reviews/R5-2026-12-15.md`; `services/llm_orchestrator/step_table.py` `get_input_files` |
| R5-23: broad `except Exception` around port calls that now raise typed errors (`nlp_orchestrator.py:369`, `orchestrator.py` `call_tool`) | Both re-raise or print and continue, so nothing is swallowed silently; narrowing changes nothing a caller sees (Stage 15 left it) | The next stage that touches the CLI's search command | `docs/reviews/R5-2026-12-15.md` |
| R6-A2: one ligand-identity key (case, whitespace, sanitising) for `run_sources._repeated`, `distinct_ligand_ids`, `_file_stem`, `request_copies` and `copies_text`, which give four slightly different answers | Small, but touches the copies rule of ADR 0003 in five modules | Ride along with R6-A1, or the next co-docking change | `docs/reviews/R6-2026-12-17.md`; architecture candidate 2 (R5-25) |
| R6-A3: one record per service (name, compose host, port, env-var names) from which `common/config`'s five tables, `tool_port.SERVICE_NAMES` and the harness's names derive | Four services and no fifth planned; low drift risk | A fifth service, or a service renamed | `docs/reviews/R6-2026-12-17.md`; architecture candidate 3 (R5-25); R12-37 (the tooling copies: build scripts, `image_inputs`, `stack_harness`, installer) |
| R6-A4: `call_mcp_tool` and `HttpToolServices.call` repeat post-and-map; one private send-and-map step would put the scripts' path under the Stage 13 port contract | About 12 lines each; the shared helpers carry the depth | The next stage that touches `common/mcp_client.py` | `docs/reviews/R6-2026-12-17.md`; architecture candidate 4 (R5-25) |
| R6-A6: `StepContext` carries an unused `tools` and seven callables that do nothing when not passed, so a Step test can pass on defaults | Test-design change across the Step tests | The next stage that adds a Step or rewrites Step tests (with R5-20) | `docs/reviews/R6-2026-12-17.md`; architecture candidate 6; issue `.scratch/r6-findings/issues/04` (`_context` survivors) |
| R6-9: Stage 15 spec tests pin structure (line count of `execute_workflow`, no Step-name literal, absent helpers, which module spells `renamed_from`, the import-linter exception count), so harmless refactors break them | Frozen as approved; they follow EC4, EC5 and EC7 | Those files are next amended | `docs/reviews/R6-2026-12-17.md` |
| R6-D9: stale relative defaults `save_dir="./data"` (`RCSBDownloader.download_structures`) and `output_dir="./data/prepared"` (`LigandPreparer.prepare_ligands`) | Not reachable over MCP (the Tools require the argument); frozen Stage 3/4 checks call the methods directly | The next stage that changes either method's signature | `docs/reviews/R6-2026-12-17.md`; docs audit D9 |
| R6-S: standards judgement calls: `orchestrator.py` re-exports for tests; `StartupConfigError` skips its parents' constructors; `load_path_roots` alone requires `environ` | Style, carried over from `orchestrator.py`; no defect | The next stage that edits `orchestrator.py`'s exports or `mcp_bootstrap` | `docs/reviews/R6-2026-12-17.md`; code-review standards axis |
| Remove `FakeTools.__call__` (the old `call_mcp_tool` signature) from `tests/characterization/9/session_driver.py` | Kept for Stages 11 and 12 during the v3-harness migration; unused once they were amended, and removing it needs another `/amend-acceptance 9` | Stage 9's spec tests are amended for another reason, or Stage 13 removes `call_mcp_tool` | `docs/devlog.md` fix-v3-harness; `docs/stages/9/stage.md` |
| The GUI upload accept and label strings, and the protein extensions in `services/protein_preparer`, re-state the local-file extension sets (R3-25, rest) | User-facing text that GUI-tier tests may pin; the parser already uses the shared ligand set | The accepted extensions change | `docs/reviews/R3-2026-12-06.md`; `ui_nice/setup_tab.py` (`LIGAND_ACCEPT`, `_protein_upload`) |
| 70 mutation survivors in `tools/stack_harness.py` (timeout values and message strings the runner seam cannot observe) | The file was never measured: its test imported the module by file path, so mutmut stopped early; Stage 5 changed that import and found them | A tooling pass touches the harness, or a timeout becomes observable | Stage 5 close report; `tools/mutate.sh --tag <tag> tools/stack_harness.py` |
| 413 mutation survivors in Stage 12b's six measured files (1946/2371 killed, 82.1%): `services/moldina_runner/__init__.py` (359 then; Stage 21 moved the Mode table parser to `pose_table.py`, 0 survivors, and deleted the log parser; the runner's 304 left outside the changed `_build_unit_result` are WSL/host detection, the process steps and logging), `job_comparator.py` (36) and `run_sources.py` (10), all older than the stage; a re-run of the two files the stage added, after the close's tests, left 3 of 138 (97.8%), each equivalent (`max(1,…)` under a floor that dominates, a `.get` default the loop cannot reach, an empty insertion) | Reported, not a gate; the stage's own behaviour is pinned by its acceptance and unit tests, and mutmut does not run `tests/acceptance`, which checks part of the rest | The next stage that changes the runner or the Comparison | Stage 12b close report |
| Mutation survivors in `workflow_llm_parser.py` (273 when last measured, intent rules included) and `workflow_parser.py` (118); the intent rules moved to `intent.py` at Stage 20 and were triaged there (9 equivalent left); `common/mcp_client.py`'s 23 were killed at Stage 13's close (0 left) | Mostly prompts and texts; mutmut does not run `tests/acceptance`, which checks part of them | The next stage that changes the parsers | Stage 11, 12 and 20 close reports |
| The GUI asks the LLM classifier for a free-text message during a Job before its parameter parse (Stage 20, fork 2), though only undo, save, history, the geometry and algorithm commands (their names checked) and a bare run from the classifier change what the GUI does; with a CPU Ollama each call took 28–78 s at Stage 20's close | One decision in both front ends was worth it; the input shows "Parsing with LLM..." meanwhile | The owner finds the GUI chat slow during a Job (then: skip the classifier when its answer cannot change the GUI's handler, or merge it into the parse call) | `ui/core/chat.py::recognize`; Stage 20 close report |
| The redocking affinity band on 1STP/moldina is narrower than the method's own spread: Stage 24's close measured -6.8 kcal/mol against the recorded -5.7 +/- 1.0, and the re-run passed | The recorded baseline's five repeats span -5.1 to -6.9, so its own repeat 1 sits outside the band its median sets; the RMSD gate held in both runs, and nothing in the platform moves a score | A second red affinity run on this complex, or the next re-baseline (`docs/benchmarks/redocking.md` says the choice is the owner's, with the measured number in hand) | Stage 24 close report; `docs/benchmarks/redocking_baseline.json` |
| 19 mutation survivors in `common/mcp_base.py` that tests cannot see: 15 log-only (log lines, `exc_info`, the logger's name, the timeout text only the log carries) and 4 in the tool pool (`max_workers`, `thread_name_prefix`); 9 more are equivalent | Seeing them needs `caplog` assertions on log text or a timing test of the pool's size, neither worth its brittleness today | A stage that makes the server's logs or its pool size part of its contract | Stage 13 close report |
| Vertical slices inside `services/llm_orchestrator` and `ui/core` (the plan's "L2 inside each part" target; CF-11) | The parts have one use-case family each; slices would add structure that nothing varies across | A third inbound adapter, a second docking engine, or a second use-case family in either part | A1/A2, ADR 0001 |
| Bump the GitHub actions that target Node.js 20 (`actions/checkout@v4`, `actions/setup-python@v5`, `gitleaks/gitleaks-action@v2`) | Only a deprecation warning: the runners force Node 24 and every job runs | A job fails on the forced runtime, or the next change to `.github/workflows/` | `.scratch/stage1-findings/issues/02-ci-red-after-stage1-push.md` |
| `ui/results.py::make_affinity_chart_figure` has 57 surviving mutants (the whole plotly figure: axis titles, colours, hover text, the height formula) | Nothing asserts the figure's contents, only that one is produced; it is presentation with no decision in it, and neither Stage 2 nor Stage 3 touched it. Stage 3's close reproduced the same 57, so the count is stable and plotly's absence from the host tier is the cause | The chart gains a decision (a threshold line, a colour that means something), or a rendering bug is reported | Stage 2 close report; Stage 3 close report; `tests/test_ui_results_rendering.py` |
| Repeats of a run: dock the same ligand n times separately to see the search's run-to-run spread | Stage 12b made a repeated ligand id mean co-docking (owner, 2026-12-09), so repeats need their own `repeats` parameter rather than a repeated id | A user asks for the spread, or a stage needs it outside `-m validation` (Stage 5 already repeats a dock three times in the validation harness) | Stage 12b design, Approach |
| Whether a co-docked assembly fits the Docking box | Stage 12b bounds the copy count and documents the limit, but judges no geometry: four copies of ATP in a 24 Å box scored −0.1 kcal/mol and still exited 0 | A user is misled by a well-formed co-dock whose assembly cannot fit (a box with no receptor atom in it is refused since Stage 24, `.scratch/r3-findings/issues/02`; a box that holds receptor atoms but not the assembly is not) | Stage 12b design, Risks |
| Rebuild a Job's manifest from its checkpoints | Stage 6 refuses a corrupt or missing manifest and keeps the history intact, but the Job stays blocked until someone restores the file by hand | A corrupt or missing manifest is seen on real data | Stage 6 design, Risks |
| R1-29's remainder: two `tool_versions` probes, hand-sliced PDB columns beside `common/pdb_geometry`, the fallback's wide public RDKit steps (narrowing them needs `/amend-acceptance 2`) | No defect behind them | When the files are next touched (with the R0 standards row below) | R1 report; deepening candidates R1-A-5, R1-A-6 |
| R1-35: Stage 3's Docker-tier byte checks fail on images built after `stage-3-done` (they compare with Stage 3's recorded sizes) | They still prove EC12 on `:stage3`; only an all-folders `-m docker` run on new images trips them | A later stage needs `-m docker` over every acceptance folder on its images: `/amend-acceptance 3` so they skip unless the image was built from `stage-3-done` | R1 report |
| A docking progress file left at `running` by a killed `moldina-runner` container (SIGKILL skips Stage 4's `finally`) | Needs the container killed mid-run; the next run gets a new run id and its own progress file | A stale `running` is seen in the GUI: add a heartbeat or the process id to the snapshot so readers can tell a dead run | Stage 4 design, Risks |
| 208 surviving mutants in Stage 7's eight `ui/core` and bridge files (2022/2235 killed, 90.5%; four later tests target 12 more, not re-measured). About 150 are in functions Stage 7 did not change: `chat.apply_parsed_message` (28), `chat.parse_message` (14), `run_control.plan_redock`'s unchanged lines (21), `uploads.save_upload` (8), `state.form_defaults` (8) and the session-history formatters. The rest are equivalent: unreachable `.get` defaults, `zip(strict=…)`, falsy `""`/`None` swaps | Reported, not a gate. The changed behaviour is pinned by the acceptance and unit tests | The next stage that changes `ui/core/chat.py` or `plan_redock` | Stage 7 close report |
| 576 surviving mutants in Stage 4's changed files (72.8% killed): about 180 are killed only by `tests/acceptance/4`, which `[tool.mutmut]` does not run; 97 are Windows/WSL host-detection paths; the rest are log texts, equivalents and pre-existing code | Reported, not a gate; the stage's behaviour is pinned by its acceptance and unit tests | The next stage that runs mutation on these files: let `mutate.sh` include that stage's acceptance folder, then work the remainder. Stage 6b's close did it with a scratch copy of `mutate.sh` (75% → 86% for its files); Stage 7's close again (84.6% → 90.5%): `tools/mutate.sh --acceptance 4` now does it (Stage 25). Older survivors seen there: `ui/settings.build_llm_client`'s four arguments unchecked by any test (12), `list_completed_and_failed_jobs`'s cache pruning (5) | Stage 4 close report; Stage 6b close report |
| The amended Stage 4 characterisation stop-flag test's docstring still says "no run id" | Spec files are the acceptance-author's; a docstring alone does not justify an amendment. The trigger fired at the 2026-12-18 `/amend-acceptance 4 21` and was missed: the brief named only the parser call site | The next amendment of Stage 4's spec files | `tests/characterization/4/test_moldina_runner_unchanged.py` |
| R2-6: Stage 4's "other" survivor group: `_handle_tool_call`'s error paths are neither killed nor argued (the stdout parser's loop flags went with Stage 21's `parse_mode_table`, 0 survivors, `8861cef`) | Reported at R2; the error paths are pinned by the contract checks | Any change to `common/mcp_base.py::_handle_tool_call` | R2 report |
| R2-9 with R1-A-2: the receptor-cleaning rule is stated three times (`clean_protein`, `fallback_dropped_residue_names`, `receptor.dropped_residue_names`) | Stage 28 put the two text-based rules behind one `_residue_triples`, which leaves the fallback's own RDKit reading as the third statement; joining that one is a medium refactor of the protein preparer | The next change to the fallback writer's cleaning, or to the reported dropped residues | R1 and R2 reports; `services/protein_preparer/__init__.py::fallback_dropped_residue_names` docstring |
| R2-22: `request_docking_stop` with no run id and no pointer writes only the legacy flag, which no current run polls | Only runs started without the orchestrator meet it; documented in the moldina-runner contract | A front end that starts runs without the pointer, or a Stop seen to do nothing | R2 report; `common/docking_stop.py::request_docking_stop` docstring |
| R2-32 (rest): the per-ligand download loop carries an error across three branches (the top-hit half went with Stage 22's `_top_hit`) | Clarity only | The next change to the per-ligand download loop | R2 report |
| `tests/acceptance/4/test_stage4_docs_and_contracts.py::test_the_contract_checker_passes_on_this_repository` fails inside `mcp-docking-base`, which has no `jsonschema` | `common` deliberately has no extra runtime dependencies, and no CI job or documented command runs `tests/acceptance/4` in the base image; it passes on the host and in CI's `contracts` job. A skip would change a frozen spec test (`/amend-acceptance 4`) | A CI job or documented command runs `tests/acceptance/4` inside the base image | R2 report, close report item 2 |
| The ruff baseline's remaining suppressions | Stage 1 adopts ruff with today's violations suppressed so new ones fail | Each suppression goes when its file is next touched; the count can only shrink (Stage 1's CI check) | `ruff.toml` baseline |
| R0 standards items with no defect behind them: f-string logging, trailing whitespace, unused imports, emoji in CLI output, prompt text in logic files, the four over-long modules | Mechanical or stylistic; ruff's baseline covers the mechanical ones | When the file is next touched; the over-long modules shrink as Stages 10, 15 and 20 move code out | R0 report "Standards" |
| R0-66: job-history cache prunes by string prefix | Low impact (needless re-parses) | Next change to `ui/job_history.py` | R0 report |
| R0-72: rename does not hold `controller.busy` | Small race window | Next change to `ui_nice/sessions_tab.py` | R0 report |
| R0-73: `ui_nice` task boundaries without handlers; off-loop read of mutable Session | Rare, recoverable on next sync | Next change to sessions/settings/results views | R0 report |
| R0-74: cancelled Job labelled "failed" | Cosmetic | Next change to `ui_nice/results_tab.py` | R0 report |
| R0-75: settings load and LLM client build on the event loop | Unverified whether the build does I/O | A slow page open is observed, or `app.py` changes | R0 report |
| R0-79: RCSB search candidate `name` equals the component ID | Cosmetic | The port did not make it a one-liner (a second call per hit, or the chem-comp core API; Stage 22 fork 2) | The next change to ligand search | R0 report |
| R0-83's remainder: no direct tests for `job_log`, `param_diff`, `mcp_tooling`, `mol_viewer.js` | Covered indirectly (the installer and script gaps close in Stage 19) | When the file is next changed | R0 report |
| R0-87's remainder: the vendored 3Dmol asset lives in `ui/` although only `ui_nice` uses it | No functional impact (Stage 18 records its version and checksum) | Next 3Dmol upgrade | R0 report |
| R0-92: benchmark baseline row and probe timeouts | Benchmark-only | Next benchmark run | R0 report |
| Receptor pH beyond PROPKA defaults (alternate protonation states, metal sites, non-standard residues needing Meeko templates) | Stage 2 covers the standard path; exotic sites need case-by-case chemistry judgement | A validation complex fails Stage 5's criterion for a protonation reason | Stages 2, 5 |
| Cofactor-bearing receptors (HEM, NAD, ATP, metal sites): `remove_heteroatoms=False` and `keep_residues` keep nothing, because pdb2pqr drops every non-standard residue | Keeping them needs Meeko residue templates per cofactor; Stage 2 reports the drop instead of hiding it (owner, 2026-12-02) | A receptor whose function depends on a bound cofactor must be docked, or Stage 5 fails for a dropped-cofactor reason | Stage 2 design; `.scratch/stage1-findings/issues/01-hem-fails-rdkit-sanitization.md` |
| Multi-user authentication for the GUI, and un-binding the compose ports from 127.0.0.1 with TLS behind a reverse proxy | Needs the owner's deployment decision; Stage 16 closes the credential and Host paths for localhost use | The platform is wanted off localhost | Stage 16; archive (Phase 11) |
| Settings "Download a model" needs Enter before Download | A workaround passed tests and headless checks but changed nothing in the owner's browser | Next Settings-dialog stage; the fix must be reproduced in the owner's browser, not only headless | archive; `ui_nice/settings_dialog.py::_on_download` |
| Box-centring commands (`set_protein_geometry`) have no LLM-classifier fallback: a paraphrase outside its two regexes falls through to `update_parameters`, which refuses to invent a centre but gives no hint the feature exists | Every other intent has the two tiers; this one was not needed yet (the computation stays deterministic either way) | Real use shows a common phrasing the regexes miss | `services/llm_orchestrator/intent.py` (`detect_protein_geometry_command`) |
| A model download's Cancel waits for Ollama's next stream line | Ollama sends status lines throughout a normal pull | A Cancel is seen to hang | archive; `llm_adapters.py::pull_ollama_model` |
| Intent kinds are bare strings (`"rerun_steps"`, …) switched on in `ui/core/chat.py::_act_on` and the CLI's `_dispatch_intent`; `chat.submit` takes `intent=_RECOGNISE` and a bare `context` tuple | Two front ends and one table of kinds; a type would add structure nothing varies across yet (review R8, R8-21) | A third front end, or a new Intent kind that one of the two switches misses | `services/llm_orchestrator/intent.py` (`Intent`) |
| `RCSBDownloader(http=)` stays beside `source=` as the seam tests answer RCSB's wire through (`tests/service_stubs.RcsbHttp`, the Stage 4 and 22 characterisation) | Removing it changes how frozen spec files construct the downloader: `/amend-acceptance 4 22`, not a rewire (review R8, R8-9) | A second way to build the default source is needed, or the stubs move to `FakeStructureSource` for another reason | `services/rcsb_downloader/__init__.py` (`RCSBDownloader.__init__`) |
| A pose click re-sends every ligand's pose to the viewer (~1 MB per click on 300 ligands) | Not noticeable on normal batches | A click on a large batch is noticeably slow | archive; `ui_nice/results_tab.py::ResultsView._redraw_poses` |
| Auto-resume after a browser refresh (`app.storage.tab`) | A new feature, deliberately outside parity scope | The owner asks for it | archive (Phase 16) |
| Run Docking / Confirm redock / Save Job do file work on the shared event loop (150–600 ms) | Owner's decision while the GUI is single-user on 127.0.0.1 | The GUI serves more than one user, or a stall is noticed | archive; `ui/core/run_control.py::run_docking` |
| Every Sessions row is rebuilt on any listing change (~2,500 elements at 190 sessions) | Not seen by hand | A click is lost during a redraw, or a stall is noticed | archive; `ui_nice/sessions_tab.py::SessionsView._draw_rows` |
| The parameters summary lists every ligand file and redraws per Docking Box keystroke | Only hurts large batches | Typing lags after a large Batch Processing drop | archive; `ui/core/form.py::params_summary` |
| A redock stopped with Stop hides the earlier run's results | Same in both GUIs, so not a parity gap; needs an owner decision | The owner decides a stopped redock should keep the previous results in view | archive (Phase 16) |
| A prep job ending any other way drops a pending geometry command silently | Unreachable: nothing stops the prep job today | Whichever stage adds a Stop for the prep job | archive; `ui/core/box_picker.py::process_box_picker_bridge` |
| Adaptive concurrency and auto-tuned worker count | Refinement, not breakage; the clamp is safe | The measured default proves wrong for real batches | archive (Phase 14); [[parallel-docking-future-work]] |
| Re-benchmark and profile per-worker memory after the `cpus: '10'` / `memory: 8G` change | The safety margin is a guess but the clamp holds | `cpus`/`memory` change again, or jobs fail under memory pressure | archive (Phase 14) |
| Ask moldina-runner for its worker cap instead of parsing `docker-compose.yml` | The compose read works on this host | moldina-runner stops running on this host with this compose file (remote/HPC, renamed service) | archive; `ui/worker_cap.py` |
| Exact peak memory per benchmark configuration via cgroup `memory.peak` | Caption-only today | The per-worker memory figure starts deciding a limit | archive; `benchmark_docking.py` |
| Engine-neutral names for `moldina-runner`, `MCP_MOLDINA_RUNNER_URL`, `*_moldina_output.log` | Churn across compose, config, orchestrator and installer | A second docking engine is added, or the contracts are versioned past v1 | archive (Phase 15) |
| Vina-only options (`--scoring`, `--min_rmsd`, `--max_evals`) | Out of scope by decision; the binary already supports them (`--seed` is Stage 27's) | Someone needs a non-default scoring function | archive (Phase 15); Stage 5 |
| Configurable padding percentage via chat | Unrequested scope; the signature already accepts `padding_fraction` | The owner asks for it | archive (Phase 12) |
| One module-level `runner` fixture in `tests/test_moldina_runner.py` (six copies) | No defect behind it | The file is restructured, or a seventh copy is about to be added | archive (Phase 15) |
| Cross-container MCP service log aggregation into `job.log` | Needs a shared writer in every service and cross-container append coordination; per-ligand docking logs cover the failures actually seen | A failure is traced that the per-ligand logs cannot explain | archive (Phase 11) |
| Session rough edges around the run record: Ctrl+C in the CLI leaves moldina-runner docking; a value set back still gets the CLI's "Type 'rerun'" hint and a staged dock plan in the GUI; a save already copying is not stopped by a change or run that starts in another Session | Only the last can save Poses under Parameters not theirs, and its window is one copy | R10, or a report of one of them | Stage 9 design Risks and close report |
| R3-22's rest: the unused `output_base` argument of `save_block_reason` and `plan_save` | Clarity only; the frozen Stage 8 and 9 suites pass it | The next amendment of those suites | Stage 10 design, "Decided" |
| 154 surviving mutants in Stage 9's changed functions (1357/1512 killed, 89.7%): printed and logged text, defaults for fields every writer sets, and small logic older than the stage (`list_revisions`' timestamp, a non-dict draft, `plan_redock`'s checkpoint source, `resume_session`'s viewed Job) | Reported, not a gate; the run record's rules are pinned by acceptance and unit tests | The next stage that changes one of them | Stage 9 close report |
| 111 surviving mutants in Stage 10's three Session files (1294/1443 killed, 38 timeouts): logged and returned text, equivalents, and small logic older than the stage (`save_results_bundle`'s restore condition, `_write_bundle_contents`' box with only one of centre and size, `state_snapshot`, `format_state_summary`). `nlp_orchestrator.py` and `ui/core` were not measured | Reported, not a gate; none is in a rule Stage 10 moved, equivalents aside | The next stage that changes the bundle writer | Stage 10 close report |
| 1897 surviving mutants in Stage 8's 13 changed files (3107/5712 killed, 586 no tests): almost all in code Stage 8 did not change. The largest groups: `nlp_orchestrator.process_workflow` (169), `main` (156), `_execute_partial_rerun` (90), `_print_interactive_help` (71), `_dispatch_intent` (64), the tool services' `setup_tools` (moldina 156, rcsb 119), `WorkflowParser.format_missing_prompt` (63), `interactive_session._write_bundle_contents` (59) and `save_results_bundle` (52). In the functions Stage 8 wrote or changed, a re-run after the close's tests left 128 of 807 (675 killed or timed out): message strings, plus a few with logic in older lines, `_handle_save_results`' bundle arguments (`revision`, `scope`, `overwrite`) and `_collect_missing_parameters`' `coords or validate_coordinates(...)` | Reported, not a gate. The changed behaviour is pinned by the acceptance and unit tests; the surviving logic mutants sit in save and prompt code older than Stage 8 | The next stage that changes the CLI's prompts | Stage 8 close report |
| In a Job from before the run record, a second open Session can have a Rerun of later Steps count for a change it did not run | Needs an old Job, two Sessions at once, and its first run since | A report of such a Job saved with the wrong Parameters | R4-1; comment on `WorkflowStateManager.recorded_pending_parameters` |
| Two Sessions changing one Job's Parameters at the same moment: one change is lost | Needs the same instant | A lost change reported | R4-12; comment on `InteractiveSession.change_parameters` |
| 103 surviving mutants in code Stage 15 moved verbatim into `step_table.py` (the five rows: `dock` 45, `get_input_files` 26, `visualize` 14, `prepare_protein` 6, `prepare_ligands` 4; helpers 8) and 12 in `ligand_inputs.py`: logger text, NORMAL-only log lines, defaults for keys the Tool contracts always return, and a few older logic lines (`docking_timeout_seconds`' `> 1`, the pose-conversion timeout) | Reported, not a gate; the rows' behaviour is pinned by characterisation 15 | The next stage that changes a Step row | Stage 15 close report |
| A Rerun reports an earlier run's preparation warnings as its own | Still true of the files used; a behaviour change, so Stage 15 (structural) left it. The step table makes the fix one row's change | An `/approve-fix` after R6 | R4-13 |
| Damage no writer produces in `run_record.json` or the manifest raises at Load | Contrived | A Job that cannot be loaded for it | R4-15; comment on `workflow_state_manager._is_run` |
| The settings dialog's base-URL field goes by provider name | Five providers, all covered | A sixth provider | R4-17; comment in `llm_factory.py` |
| Three logic mutants in the bundle writer | Reported, not a gate | The next change to the bundle writer | R4-18 |
| User-facing "checkpoint" and "partial rerun", which the glossary avoids | Spec tests pin some of the wording | The next amendment that touches that wording (with R9-28) | R4-23 |
| Two test files build their own model-server stub beside `FakeModelServer` | Clarity only | The next change to either | R4-29 |
| `example_complete_workflow.py`'s `main` has no unit coverage (628 no-test mutants); only `require_success` and `convert_poses` are unit-tested | A demo script; its whole run is the docker-tier A13 check in a throwaway stack | The next change to the example's steps | R7-5; `docs/reviews/R7-2026-12-18.md` |
| The image table (image, Dockerfile, user) lives in five places: `docker_build.sh`, `docker_build.ps1`, `tools/image_inputs.py` `IMAGE_DOCKERFILES`, `tools/stack_harness.py` and the installer's base Dockerfile path; adding an image edits all of them | Three short tables, kept in step by Stage 18's and 19's checks | A new image | R7 standards pass; R12-37 (shape: a `docker/images.tsv` the three languages read) |
| The installer test image adds `python3` with an unpinned `apk add` (`tests/docker_stub.py`); the lock and mutation containers are pinned by digest and hash | A developer-only container, nothing shipped | The next change to that image | R7 stage-reviewer (passed on) |
| R9-25: log lines carry no correlation id or structured fields; concurrent GUI runs share one process | Repo-wide; no correlation-id mechanism exists | A stage where logs are read across runs | `docs/reviews/R9-2026-12-22.md` |
| R9-28: "Bundle name" and "partial rerun" in user-facing text and docstrings, which the glossary avoids | Spec tests may pin the save wording | The next amendment that touches the save wording | `docs/reviews/R9-2026-12-22.md`; R4-23 |
| R9-36's rest: a 750-line `WorkflowStateManager` and `WorkflowResults` a shallow reader (the enums, the typed `state_manager`, the one field table, the adapter-free `__init__`, the `isinstance` gate and `WorkflowParser`'s Revision write are done) | Deepening, no wrong result | The next stage that deepens the state manager | `docs/reviews/R9-2026-12-22.md` (deepening candidates 3–6) |
| R9-34 (D-10): an API table in `docs/LLM_ORCHESTRATION.md` for the public interfaces the front ends use (`parse_followup_with_llm`, `extract_updates_*`, `start_job`/`NewJob`, `save_session_results`, `describe_rerun_plan`, `find_prunable_jobs`/`delete_jobs`, …) | Not small | The next docs pass on the orchestrator | `docs/reviews/R9-2026-12-22.md` |
| R10-45: the box picker reads the prepared receptor by path, following symlinks | Needs a second local user on a Linux host; the download route it shares a threat with is fixed | The picker's read path is next touched | `docs/reviews/R10-2026-12-22.md`; comment on `_read_text` in `ui_nice/box_picker_panel.py`; `.scratch/r6-findings/issues/05` |
| R10-35: the test harness infers a "no_llm" turn instead of recording it (`tests/harness/__init__.py:533-534,594`) | Harness scope, no wrong result; the real fix is in M3 (`submit` reports its reply kind), and the turn drivers move out of the harness with it (R12-42) | Stage 23 opens `submit`, or the harness drivers are next changed | `docs/reviews/R10-2026-12-22.md` |
| R10-39, R10-43: duplication with no behaviour difference — the CPU floor and worker clamp restated in the view, the two save flows and two `SAVE_REFUSALS` tables, `prompt_order` and the validate block, the CLI context clump, two re-export middle men, `ui/job_history.py`'s name, "sessions" for stored Jobs, "target" for centre and box size, three policies in code | The duplicated save flow goes away with R10-21; the rest are judgement calls | R13 checks which remain after Stage 23 (the save flow and its refusal table are one), or the next amendment that touches each file | `docs/reviews/R10-2026-12-22.md` |
| R10-41: logs carry no structured fields and no correlation id anywhere in the project | An architecture decision with no helper to build on | One Session's work has to be followed across services | `docs/reviews/R10-2026-12-22.md` |
| R10-44: nine deepening candidates in M3 — CLI-only command chains, the prepared-receptor chain rebuilt in four places, `GuiSession.job_id` mirroring, comparison caveats in three places, the CLI context object, `results_tab._save_key`, `chat.parse_message`'s test-only seam, "a provider needs a model" in two homes | None changes behaviour and C4 would need `/amend-acceptance 10` | The next stage that touches each | `docs/reviews/R10-2026-12-22.md` |
| The user docs' prose still says "session" for a stored Job in places (the GUI's labels and the docs' label names say "Job") | Wording only; the labels users click match | The next docs pass on GUI_GUIDE and GETTING_STARTED | Stage 23 close report |
| A Run refused because the Job is already running shows as "Job failed: Job … is already running; …" in the GUI | The refusal is correct and named; "failed" comes from the bridge's one error path, and changing its interface ripples into the GUI-tier fakes | The next GUI stage that touches the bridge | Stage 23 Working notes, slice 1 |
| 352 surviving mutants in `ui/` and `ui/core/` (3275/3735 killed, 87.7%) and 899 in `nlp_orchestrator.py` (1648/2621 killed, 62.9%): printed and help text in both, and in the CLI the handlers' return values and guard branches, which the fast tiers reach only through their output (`main` 178 and `process_workflow` 131 not at all) | The behavioural survivors all sit in functions R10-17 and R10-21 already name | The next stage that changes `ui/core/chat.py` or the CLI's handlers | `docs/reviews/R10-2026-12-22.md` |
| R11-8: the Windows/WSL launcher split runs through seven `MoldinaRunner` functions and is reachable only past the interface (37 test references patch `platform.system`, `subprocess` or the private `_find_moldina_executable`; `service_stubs.py` overrides the private `_run_process`) | A launcher module with two real adapters and a test adapter needs the runner's tests rewritten, and whether WSL mode is kept at all is an owner question, since Docker runs the binary directly | The next stage that opens the launcher, or the owner decides WSL mode's future | `docs/reviews/R11-2026-12-23.md`; 153 of R11's 217 behavioural mutation survivors sit in these six functions |
| R11-26: each Tool's request shape is stated in up to four places and the `tools/list` `returns` dicts have no reader and have drifted from the schemas (`prepare_ligands` and `run_docking`) | The cheap half -- a contract test that each Tool's declared parameters equal its `<tool>_request` schema -- is a slice of its own; declaring the Tools from the schema needs `jsonschema` in the base image and the contracts shipped inside it, and `returns`' shape belongs to mcp-envelope v1 | The next stage that changes a Tool's parameters | `docs/reviews/R11-2026-12-23.md`; `.scratch/r9-findings/issues/01` |
| R11-27: `common/mcp_tooling.py` and `common/schemas.py` are shallow, and pydantic is pinned in `requirements/base.in` for `schemas.py` alone, so all five images carry it | Dataclasses plus one `add_tool` method would delete a dependency from five images, but about ten spec-test files import `MCPToolParameter`, so it needs the name and keywords kept and `tests/test_schemas.py` replaced | A stage that touches tool registration, or an image-size pass | `docs/reviews/R11-2026-12-23.md` |
| R11-28, R11-30: three pass-through layers in the ligand batch path, each re-threading the same five preparation options, and the protein preparer's two paths filling in a caller's `entry` dict | `tests/acceptance/3` and `tests/characterization/3` call the wide methods, so the ligand half needs `/amend-acceptance 3`; the protein half fits with R2-9 | The next stage that opens either preparer | `docs/reviews/R11-2026-12-23.md`; the R2-9 row above |
| R11-29: the composition root leaks -- `MoldinaRunnerServer.__init__` and `structure_source.py:148` read environment variables although `mcp_base` says a server reads none itself, the runner is built lazily inside the handler, and the four `main()` functions repeat about twelve lines each | A5 says config is read once in the composition root; moving the reads is small but touches all four services' startup, and the repeated default ports are R6-A3 | The next stage that changes a service's startup | `docs/reviews/R11-2026-12-23.md`; the R6-A3 row above |
| R11-32, R11-33, R11-34, R11-35, R11-37: a bare `RuntimeError` from the downloader's `_save` caught broadly at four sites; the per-ligand Moldina timeout `3600` written three times and the other thresholds and policies in code rather than config; the four docking defaults in four places and `ph=7.4` in about nine signatures; `_linux_path` re-implemented inline twice, two `tool_versions` probes, a `"manual_rigid"` literal, the algorithm switch in five places, an unread `cache_dir` argument and two unused URL constants; and comments written as history ("the same way `max_workers` already is", "(new Moldina interface)") | None changes behaviour; each is cheapest in the next slice that opens its file, and the declaration half of R11-34 goes away with R11-26 | The next stage that opens each file | `docs/reviews/R11-2026-12-23.md` |
| R11-39, R11-40, R11-41: the shell-only environment variables are listed incompletely in three pages; `HttpToolServices.call`/`.healthy`, `RcsbStructureSource`'s methods and `docking_stop`'s five run-file functions have no docstring or no mention; `common/mcp_client.service_is_healthy` and `common/config.get_max_co_dock_ligands` have no production caller, the first frozen by `tests/characterization/13`; and `VALIDATION_ERROR`/`RESOURCE_NOT_FOUND` are in no contract and used nowhere | Deleting a frozen public function needs `/amend-acceptance 13`, and the docstrings read better written with that pass; the two unused codes are cheapest deleted with the codes' one home (R5-19) | The next change to the envelope's codes, or the next amendment of Stage 13 | `docs/reviews/R11-2026-12-23.md` |
| R11-23, R11-24: Stage 22's frozen checks pin internal structure (which module an `ImportFrom` names, that a regex lives in one module, the contents of two documents) rather than a promise, so R8-8's own recommended fix cannot be made without an amendment; and its close report's equivalence reason for the two `file_format` default survivors does not hold -- no test in any tier omits the format | Frozen; restating them as promises belongs to the amendment that unblocks R8-8 | The owner decides R8-8, or Stage 22 is next amended | `docs/reviews/R11-2026-12-23.md`; `docs/stages/22/stage.md` close report |
| R11-20: the four Tool services have no `cap_drop`, `no-new-privileges` or `read_only`, and `./cache` is mounted read-write into all four although only `rcsb-downloader` writes there | One pass over every service's limits is cheaper than one service at a time | The owner schedules the compose hardening as a stage, with R10-20 and the rest of r6-08 (R12-22: also `ui` and `ollama` without limits, and the opt-in Ollama reachable by DNS rebinding, unverified) | `docs/reviews/R11-2026-12-23.md`; `.scratch/r6-findings/issues/08` |
| R12-27: installer binaries are uploaded with no checksum file or provenance | No release has been published (R12-24, the checkout token, closed with R13: `persist-credentials: false`) | The first published release | `docs/reviews/R12-2026-12-24.md` |
| R12-28, R12-29: the Moldina binary's recorded SHA-256 is not checked at image build; `.dockerignore` misses `ui_settings/`, `.env.*`, `*.pem`/`*.key`, `.claude/`, `.scratch/` | Each changes an image input hash; no Dockerfile copies the whole context today | The next change to an image's inputs, or a Dockerfile that copies broadly | `docs/reviews/R12-2026-12-24.md` |
| R12-35, R12-38: the validation gate's `BOX_TOLERANCE_A` and `ECHO_FLOOR_A` live in code, not in `redocking_baseline.json`; `benchmark_docking` ignores `MCP_MOLDINA_RUNNER_URL`, says Python 3.8+, and its flags are documented nowhere; `benchmark_gui_browser` names its image by tag | The Stage 5 checks read the baseline, so moving the thresholds needs their re-run; benchmarks have no CI caller | The next change to the validation launcher or a benchmark | `docs/reviews/R12-2026-12-24.md` |
| R12-41: `tools/redocking_run.py` has its own URL table and re-reads the secret per call | Medium cost; the installer half (R12-40) closed with Stage 25's host seam | The next change to the validation launcher | `docs/reviews/R12-2026-12-24.md` (architecture W2) |
| R12-44, R12-45: pytest-asyncio warns that `asyncio_default_fixture_loop_scope` is unset in every image run; `tests/acceptance/19b` asserts `len(links) >= 50` | The host has no pytest-asyncio, so the ini key needs checking against strict config on both sides; the 19b check is frozen | A pytest-asyncio upgrade; the next 19b amendment | `docs/reviews/R12-2026-12-24.md` |
| mutmut 3.9.0 warns that `paths_to_mutate` and `tests_dir` in `[tool.mutmut]` are deprecated (every `tools/mutate.sh` run); `tools/mutation.py apply` rewrites those keys with a regex over the whole `pyproject.toml`, not scoped to the `[tool.mutmut]` table | Both work today: the keys still apply, and each key occurs once in the file | A mutmut upgrade that drops the old keys, or another table gains a key of the same name: move to `source_paths` and parse the table | Stage 25 close report |
| R13-29: a mutation run does not say which mutants no test reaches, so Stage 25's 527 "no tests" over the four tooling files are unlocated; and M2's eleven changed files are 5249 mutants in one run, far past the 15-minute per-file budget (R9-38) | Both need the runner's selection narrowed to the functions a stage changed, which is a tooling change | The next change to the mutation tooling, with the row above | `docs/reviews/R13-2026-12-26.md`; `docs/reviews/R9-2026-12-22.md` (R9-38); `docs/stages/25/stage.md` close report |
| R13-j: the services list is checked before the run lock is taken, so a run that ends between the two can add an earlier result the check did not see | Needs two runs of one Job within milliseconds, and checking only inside the lock would create a folder for a refused run | A Job is found with a stale later result after two front ends ran it at once: check again inside the lock | `docs/reviews/R13-2026-12-26.md`; comment in `services/llm_orchestrator/orchestrator.py::execute_workflow` |
| R13-k: a required argument sent as `null` counts as present and reaches the Tool, rather than being refused as missing | Refusing it tightens the envelope contract; the docs state today's rule | A Tool fails on a `null` instead of naming it, or the next envelope version | `docs/reviews/R13-2026-12-26.md`; comment in `common/mcp_base.py::validate_arguments`; `docs/contracts/mcp-envelope.md` |
| R13 standards smells: `DockingBounds.is_whole` is used by a test only; `load_bounds()` reads its JSON on every call; `SCOPE_STEPS`, an Intent name and two run statuses are bare strings beside their enums; `_pending_by_record` and `refused_parameters` reach into other objects; `with_default_parameters` is called in four Steps; `prepared_pdb_path` and `NewJob.save_parameters` only forward; GUI identifiers (`TAB_SESSIONS`, `SessionsView`, `session_label`) say session for a Job | None changes behaviour; each is cheapest when its file is open, and some names are used by frozen tests | The next stage that opens each file | `docs/reviews/R13-2026-12-26.md` |
| R13: three installer functions answer whether Docker is usable (`docker_problem`, `is_docker_installed`, `is_docker_running`), over one shared probe | They answer different questions; one function returning a state would replace all three but changes frozen call sites | With `.scratch/r13-findings/issues/05` | `docs/reviews/R13-2026-12-26.md` |

Absorbed, not deferred: the archive's `FileLock` stale-lock item is R0-11 (Stage 6), and its
`workflow_results.json` merge-staleness and `execute_workflow()` cancellation-guard items are
Stage 15's reason to exist.
