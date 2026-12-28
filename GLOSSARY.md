# Docking platform

Molecular docking of small-molecule ligands against a protein receptor, driven from a chat
request, a form, or the command line. Code, tests and docs use these terms; add a term here
before using it in code. Maintained with the `domain-modeling` skill.

## Molecules and inputs

**Receptor**:
The protein a docking run places ligands into, given as a PDB ID or a local structure file.
_Avoid_: target (in code), macromolecule

**Ligand**:
A small molecule docked against the **Receptor**, given as an RCSB chemical component ID, a
local file, or one entry of a **Ligand folder**.
_Avoid_: compound, drug, molecule

**Ligand folder**:
A local directory whose structure files are each taken as one **Ligand** of a batch. It must lie
under the output base or a folder in `DOCKING_LIGAND_FOLDER_ROOTS` (the CLI adds its working
directory) and hold at most 1000 ligand files.

**PDB ID**:
The four-character RCSB identifier of a **Receptor** structure.

**Input mode**:
The GUI form's choice of where the **Receptor** and **Ligands** come from: RCSB IDs (a **PDB
ID** and ligand IDs), Local Files (uploads), Batch Processing (a PDB ID with uploaded ligands or
a **Ligand folder**) or Mixed (a PDB ID or an uploaded receptor, with ligand IDs and uploads
together). A run docks only the sources its input mode shows.
_Avoid_: source mode, input type

**Prepared structure**:
A **Receptor** or **Ligand** converted to PDBQT (hydrogens, atom types, torsions) so the
**Docking engine** can read it.

**Receptor preparation method**:
How a **Receptor**'s **Prepared structure** was produced: *Meeko Polymer* (pdb2pqr/PROPKA
protonation at the requested pH, then Meeko's residue templates for AutoDock atom types and
partial charges) or *manual rigid* (the hand-written writer, which reports no charges and is
only a labelled fallback). Every preparation result names the one that really ran.
_Avoid_: conversion method (in prose; it is the result field's name)

**Deposited residue identity**:
How a structure's own file names one residue: its chain, its residue-number field (the insertion
code included, so `184A` is one field) and its residue name. A **Receptor preparation** result
speaks it in `dropped_residue_ids`, one object per residue pdb2pqr dropped, which tells a residue
lost from one chain apart from a name lost everywhere.
_Avoid_: residue id (ambiguous), residue number alone

**Renumbered residue**:
A residue whose residue-number field was not a plain integer - a deposited insertion code, in
practice - and was replaced by a free number of its own chain before Meeko read the protonated
structure, because Meeko reads that field with `int()`.
Chymotrypsin-numbered proteins (the serine proteases) carry such codes, and without this they
could reach only the *manual rigid* **Receptor preparation method**. The **Prepared structure**
carries the new number and the result's `renumbered_residues` maps it back to the
**Deposited residue identity**; a structure without insertion codes has none.
_Avoid_: renamed residue, reindexed residue

**Ligand preparation method**:
How a **Ligand**'s **Prepared structure** was produced: *Meeko* (AutoDock atom types,
Gasteiger partial charges and a torsion tree) or *Open Babel* (a labelled fallback used only
when Meeko is unavailable). *provided* means the caller supplied an already-prepared PDBQT,
which is used as-is. Every preparation result names the one that really ran, and a result
that names none was not prepared.
_Avoid_: conversion method (in prose; it is the result field's name)

**Ligand protonation**:
Which ionisable groups of a **Ligand** carry their hydrogens, decided by dimorphite-dl from
the requested pH before the **Prepared structure** is written. It changes the molecule that
is docked -- at pH 7.4 a carboxylic acid is an anion with one torsion fewer than at pH 2.0 --
so a result records both the pH method that ran and whether it ran at all.
_Avoid_: pH correction, hydrogen addition (adding hydrogens is a separate, later step)

**Preparation version**:
The version of a preparation pipeline -- receptor or **Ligand**, each versioned separately --
that produced a result. It changes when the chemistry changes in a way that makes
**Affinity** values from different versions incomparable, so the Comparison view can warn
instead of putting them side by side. A result with no preparation version predates
versioning.

**Fallback**:
The labelled second path a preparation takes when its trustworthy one cannot run: *manual
rigid* for a **Receptor**, *Open Babel* for a **Ligand**. A fallback result names itself in its
preparation method, says why in `fallback_reason`, and makes its batch *partial*.
_Avoid_: alternative method, backup

**Partial**:
The outcome of a batch -- ligand or receptor preparation, docking, pose conversion -- that
delivered less than it was asked for: some items failed, or some took a **Fallback**. Between
*ok* (everything came through the trustworthy path) and *failed* (nothing did, or nothing was
asked for). One rule decides it for every preparation, docking and pose-conversion **Tool**
(`common/batch_status.py`), including `download_structures`, which lists what it could not fetch
in `failed_ligands`. A request with nothing in it is *failed* carrying one entry that names the
missing input (`tool: "request"`); `run_docking`, whose result has no *failed*, refuses such a
call outright instead.

**Dropped residues**:
The non-standard residues -- ligands, cofactors, metal ions -- that **Receptor** preparation
removed, named in the result and in a warning when the caller did not ask for their removal.

**Repair**:
A change the ligand preparer makes to a **Ligand** so it can be prepared at all, named in the
result's `repairs` (today `metal_ligated_charge`: neutralising the formal charge of an atom
coordinating a metal).

## Docking

**Docking box**:
The rectangular search region on the **Receptor**, given by a centre and a size in ångström.
_Avoid_: grid box, search space

**Applied search numbers**:
The four search settings a dock reports it used (`exhaustiveness`, `population`, `num_modes`,
`energy_range`; `applied` in `run_docking`'s result, `common/docking_bounds.APPLIED_PARAMS`),
which **Saved results** record.

**Docking algorithm**:
The search the **Docking engine** runs: *Moldina* (particle swarm optimisation) or *Vina*
(Monte Carlo).

**Docking engine**:
The Moldina program, which runs either **Docking algorithm**.

**Docking budget**:
How long one `run_docking` call may take, estimated from the algorithm, the ligand count and the
exhaustiveness (`common/docking_budget.py`). The orchestrator's HTTP timeout for the call and
moldina-runner's refusal of a co-dock that would outlast `MAX_JOB_RUNTIME_SECONDS`
(`CoDockBudgetError`) both read it.

**Docking run id**:
The identifier of one docking run (one `run_docking` call) within a job's docking folder.
Every per-run file carries it in its name — the **Docking box** file `center_<id>.txt`,
`parameters_<id>.txt`, the progress file `docking_progress_<id>.json` and the stop flag
`STOP_REQUESTED_<id>` — so two runs into one folder never share them. The orchestrator mints
it and points `current_docking_run.json` at it before the call.
_Avoid_: job id (a job holds many runs), session id

**Docking seed**:
The random seed one docking run searches with (`seed`), which both **Docking algorithm** searches
honour, so the same inputs with the same seed give the same **Poses**. The orchestrator mints one per
run (`common/docking_seed.new_seed`, 1 to `MAX_SEED`); a `run_docking` call that names none, or
names 0 (the engine's own "choose one", which it never reports), is given a minted one, a seed it
does name is refused unless it is a whole number from 0 to `MAX_SEED` (`validate_seed`), and the
run records the seed it ran with either way — in its result, its progress file,
`parameters_<id>.txt` and a **Saved results** bundle's metadata.
_Avoid_: random state, seed value

**Pose**:
One placement of a **Ligand** in the **Docking box** produced by a docking run, with its
**Affinity**. A **Co-dock** pose holds one placement per ligand of the assembly, scored as one.
_Avoid_: mode (except where the engine's own output says "mode"), conformation

**Mode table**:
The table of **Poses** Moldina prints on stdout, one row per mode: its rank, **Affinity** and
RMSD bounds. `parse_mode_table` (`services/moldina_runner/pose_table.py`) is its one reader; a
table cut off mid-row keeps the rows above the cut and is marked truncated.

**Affinity**:
The engine's estimated binding energy of a **Pose**, in kcal/mol; lower is better. A
**Ligand**'s best affinity is that of its best **Pose**.
_Avoid_: score, binding energy

**Co-dock**:
A docking run that places every **Ligand** of one call in the same **Docking box** at once, in
one engine invocation; a ligand named n times is n copies. Asked for explicitly (`co_dock`);
without it every ligand is docked on its own. A **Ligand folder** is never co-docked. Its result
is one entry for the assembly, named `complex_<ligands>` (`complex_2xATP`).
_Avoid_: batch docking (that is many separate dockings), multi-ligand screening, repeats

**Assembly affinity**:
The **Affinity** of a **Co-dock** pose: the engine's estimate for the assembly as a whole, not
for any one ligand in it, and not comparable with a per-ligand affinity. Results label it
("ATP ×2, co-docked") and a **Comparison** including it warns.
_Avoid_: per-copy affinity, ligand affinity

**Skipped ligand**:
A requested **Ligand** that could not be fetched or prepared and so took no part in docking;
reported, never silently dropped.

## Workflow

**Workflow**:
The ordered **Steps** that turn a request into docked **Poses**: get input files, prepare
ligands, prepare protein, dock, visualize.

**Step**:
One part of the **Workflow**, which calls at most one **Tool** (getting the input files
calls none when every input is a local file). A Step runs only after the Steps it depends on.
The five Steps a docking run goes through are documented as `Step 1:` to `Step 5:` in
`docs/DOCKING_PARAMETERS.md`.
_Avoid_: stage (a stage is a unit of this project's plan, not a part of a docking run)

**Step table**:
The **Workflow**'s **Steps** as rows (name, the Steps whose results it consumes, its work), run
in order by one loop that applies the Stop check, the reload and the checkpoint to every row.
A services list that would leave an earlier result of a later Step stale is refused against it.

**Step outcome**:
What a **Step**'s result means for the user: its status as the **Tool** reported it, plus one
note per problem the result names (a refused **Ligand**, a **Fallback** reason, a ligand that did
not dock, a renamed input). A Step is reported as a success only when its outcome has no notes.
_Avoid_: step status (that is only half of it)

**Parameters**:
The settings a **Job** runs with (Receptor, Ligands, Docking box, Docking algorithm, pH,
exhaustiveness and so on).

**Job**:
One execution of the **Workflow** for one set of **Parameters**, with its own output folder
and ID.
_Avoid_: run (as a noun for the stored result), task

**Job Log**:
A **Job**'s `job.log`: a plain-text timeline of its Parameter changes, runs, Tool calls, saves
and errors, shown in the GUI's **Job Log** panel.
_Avoid_: Session Log

**Job folder**:
A **Job**'s own folder under the shared output volume (`job_<date>_<time>_<id>`), holding
every file its **Steps**, **Reruns** and **Saved results** write. Its layout and JSON files are an
**Interchange contract** (`docs/contracts/job-folder.md`).
_Avoid_: job dir, output folder (for this)

**Revision**:
A numbered, immutable entry in a **Job**'s history: a snapshot of its **Parameters** taken each
time they change, the state a **Step** leaves when it finishes, or an **Undo**. Only a Revision
that holds **Parameters** can be undone to.
_Avoid_: version, checkpoint (in user-facing text)

**Undo**:
Making an earlier **Revision**'s **Parameters** the current ones again. It is itself recorded as a
new Revision, so no history is lost; the **Parameters** the results on disk do not come
from become **Pending Parameters**.

**Pending Parameters**:
The **Parameters** whose current values the results on disk do not come from, read from the
**Run record**. While any are pending, **Saved results** are refused and a **Rerun** plans the
**Steps** they invalidate. A change a run started with stays pending until that run ends; if the
run is interrupted, a **Session** counts the change as taken over, and the next **Rerun** plans
that run's **Steps** instead.
_Avoid_: dirty, unsaved

**Draft Parameters**:
The GUI form's edits not yet made a **Revision** (`draft_parameters.json`); a Load prefers them,
and any new Revision drops them.

**Services list**:
The **Steps** a run is asked for, by name, in **Workflow** order. One that would leave an earlier
result of a later Step stale is refused before anything runs.

**Run record**:
The list of a **Job**'s runs (`run_record.json`): for each, when it started and ended, how it
ended, the **Steps** it ran and the **Parameters** **Revisions** it used. It answers which
**Parameters** the **Poses** on disk come from, and whether a run is still going or was
interrupted.
_Avoid_: run log, run history

**Rerun**:
Running again only the **Steps** that a **Parameters** change invalidates, inside the same
**Job**, plus the Steps a run that did not end or complete left undone. With none of these, a
Rerun runs nothing, and both front ends say which of the two reasons applies.
_Avoid_: partial rerun, retry

**Run lock**:
An operating-system lock on `.run.lock` in a **Job** folder, held for the whole of a run. A
second run of the same Job, from any front end or process, is refused before anything is written;
the lock dies with its process, so an interrupted Job runs again without a manual step.
_Avoid_: mutex, busy flag

**Redock**:
A **Rerun** that starts at the dock **Step**, used after a **Docking box** or docking
setting change.

**In-place RMSD**:
The root-mean-square distance between a docked pose and the crystal pose, measured where both
sit, with no superposition (`rdMolAlign.CalcRMS`, atoms matched by graph). An aligned RMSD
would score a pose docked outside the pocket as 0.
_Avoid_: best RMSD, aligned RMSD (for this measure)

**Redocking validation**:
Re-docking a known complex's own crystal ligand into its own receptor and measuring how far the
best pose lands from the crystal pose. The measure of whether preparation and docking produce
trustworthy geometry; not a **Redock**, which is a **Rerun** of the user's own **Job**.
_Avoid_: redock validation, self-docking

**Stop request**:
A request to end a running **Job**'s docking early. It comes from the user's Stop, from the
tool service when a call hits its timeout, or from the orchestrator when its own call fails.
It reaches only the run it names (its **Docking run id**). Ligands already docked keep their
results.
_Avoid_: cancel, abort, kill

## Conversation and sessions

**Request**:
The user's free-text description of what to dock, parsed into a **Workflow** and
**Parameters**.
_Avoid_: prompt, query

**Intent**:
What a follow-up message in a **Session** asks for: change Parameters, set the **Docking box**
from the protein, choose the **Docking algorithm**, rerun, undo, show the state or the history,
save results, search a ligand, a new Request, help, or end the Session (the full table:
`docs/LLM_ORCHESTRATION.md`). One module decides it for both front
ends (`services/llm_orchestrator/intent.py`: the rules, then the LLM classifier during an active
**Job**); each front end decides only what it does with it.

**Session**:
The ongoing conversation around one active **Job**, in which follow-up messages change
Parameters and trigger **Reruns**.

**Saved results**:
A named copy of a **Job**'s outputs that the user keeps apart from later **Reruns**.
_Avoid_: bundle (in user-facing text), export

**Save gate**:
The one check, shared by the CLI and the GUI, that decides whether the current **Job**'s
results may become **Saved results**: there is an active **Job**, its latest run has ended, no
**Parameters** change is waiting for a **Rerun**, the current **Parameters** have been run, and
the last run completed.
_Avoid_: save guard, save check

**Comparison**:
A side-by-side view of the best **Affinities** of the same **Ligands** across several **Jobs**.

## Platform

**Tool service**:
A separately deployed process that offers one or more **Tools**: the RCSB downloader, the
ligand preparer, the protein preparer and the Moldina runner.

**Tool**:
One named operation a **Tool service** offers over MCP, such as `run_docking` or
`prepare_ligands`.

**Orchestrator**:
The part that turns a **Request** into a **Workflow** and runs its **Steps** by calling
**Tools**.

**Tool-call port**:
The one way the **Orchestrator** calls **Tools**: `ToolServices` (`common/tool_port.py`), given
to it by each **Front end**'s composition root. `HttpToolServices` calls the **Tool services**
over HTTP; `FakeToolServices` answers in memory for tests.
_Avoid_: MCP client (for the port as a whole)

**Structure source**:
Where the RCSB downloader gets protein structures, ligand components and component searches:
the `StructureSource` port (`services/rcsb_downloader/structure_source.py`). `RcsbStructureSource`
asks RCSB; `FakeStructureSource` answers in memory for tests. A chemical component ID is 1–5
ASCII letters or digits (`is_probable_component_id`, which the CLI and the downloader share).

**Shared secret**:
`MCP_SHARED_SECRET`, at least 32 characters, which every `/mcp` request to a **Tool service**
carries as `Authorization: Bearer <secret>`; a request without it is refused with -32004.

**Allowed host**:
A name the GUI and the **Tool services** answer in a request's `Host` header: `localhost`,
`127.0.0.1`, `::1`, a **Tool service**'s Compose name, and the names in `DOCKING_ALLOWED_HOSTS`.
Any other host is refused with HTTP 400 (the Host rule), so a web page cannot reach them through
a rebound DNS name.

**Tool refusal**:
A **Tool**'s deliberate "no" (`MCPToolError` or `ValueError`), whose message reaches the caller as
written. Any other failure reaches the caller only as `internal error (ref <8 hex>)`, with the
detail in the service log under that ref.

**Path root**:
A folder under which a **Tool service** accepts paths: `/app/orchestrator_output`,
`/app/demo_output` and `/app/cache/validation`, or the folders in `MCP_PATH_ROOTS`.

**Work folder**:
A first-level folder under a **Path root** (a **Job folder** under `/app/orchestrator_output`).
Every path argument of one **Tool** call must lie in the same work folder; otherwise the call is
refused with -32602 before the Tool runs (path confinement).
_Avoid_: sandbox, jail

**Interchange contract**:
The written agreement for one thing two separately deployed parts exchange: a page in
`docs/contracts/`, a JSON Schema and examples in `contracts/`, checked by `tools/check_contracts.py`.
There are seven: the four **Tool** services' results, the JSON-RPC envelope, the **Job folder** and
the **Saved results** bundle.
_Avoid_: API spec, schema (for the whole agreement)

**Front end**:
A way a user drives the **Orchestrator**: the web GUI or the command-line interface.

**Throwaway stack**:
A compose project of its own (`dockingtest-<id>`) that a test or a person starts from the
platform's images, with its own ports and volumes, and removes afterwards; it never shares
containers, ports or job folders with a running stack. Built by `tools/stack_harness.py`.
_Avoid_: test stack, live stack (for this)

**Test image**:
A runtime image with the test runner layered on (`mcp-<image>-test:<tag>`, built from
`docker/test.Dockerfile` by `docker_build.sh --test`). The image tiers, `script-runner` and
`tools/mutate.sh` run in test images; a runtime image never carries pytest or git.
_Avoid_: dev image, debug image

**Host tier**:
The tests a plain `python3 -m pytest` runs: hermetic, with no socket, no `docker` process and
no new file in the repository allowed.

**Opt-in tier**:
Tests that run only when `-m` selects them: `integration` (RCSB or an LLM), `validation`
(redocking), `docker` (a **Throwaway stack** or built images) and `image` (inside a service
image).

**Image tier**:
Tests that need a service image's own libraries and run inside its **Test image** with
`--fail-on-skip`: the *GUI tier* (`mcp-docking-ui-test`, NiceGUI), the *chemistry tier*
(`mcp-ligand-preparer-test`, RDKit and Meeko) and the *receptor tier*
(`mcp-protein-preparer-test`, pdb2pqr and PROPKA); the *real-dock* tier runs the Moldina binary
in the ligand preparer's test image. `tools/tiers.py` is the one home of each tier's image,
pytest arguments and files (the tier manifest); CLAUDE.md, CI and the deployment page list the
same sets.

**Ratchet**:
The rule that the lint suppressions may only shrink: `tools/ratchet.py` reads every kind (the
per-file pairs in `ruff.toml`, its ignore, exclude and select entries, inline `# noqa` and
`# type: ignore` comments, whole-file switches, the import-linter exceptions and contracts) as
a set of the suppressions themselves, and CI fails a push that adds one or drops a selected rule
family or a contract.
_Avoid_: lint baseline (for the rule)

**Launcher**:
The script the installer writes next to the compose file (`docking-platform.bat`, `.command` or
`.sh`) that starts the stack again with `docker compose -f "<compose file>" up -d --remove-orphans`.

**Spec test**:
A test that defines "done" for a stage, written by the independent acceptance author and
frozen when the owner approves the stage: *acceptance* tests check the exit criteria,
*characterisation* tests pin behaviour a stage must not change.
