# LLM Workflow Orchestration

Natural-language interface for molecular docking workflows using modular LLM providers and MCP services.

---

## Overview

This system lets you control the full molecular docking pipeline with plain-language commands. A provider-configured LLM parses each request, extracts parameters, and orchestrates calls across MCP services.

### Key Features

- **Natural Language Input** - Describe workflows in plain English.
- **Modular LLM Architecture** - Provider interface + adapters (none configured by default; pick a cloud provider or a local Ollama).
- **Runtime Model Switching** - Change model with flags/env vars, no rebuild required.
- **MCP Integration** - Coordinates all services through a single workflow.
- **Smart Defaults** - Applies defaults when optional parameters are omitted.
- **Validation** - Checks required parameters and prompts for missing values.
- **Docker Deployment** - The MCP services and GUI start with `docker compose up -d`; a local LLM is one opt-in profile away.

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                    User Input                       │
│  "Download ATP, HEM and protein 6lu7, prepare      │
│   and dock with center 10,20,30 and box 25,30,35"  │
└───────────────────┬─────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────────────────┐
│      LLM Provider Adapter (chosen provider)         │
│  - Provider interface (BaseLLMClient)               │
│  - Adapter implementations (Ollama, OpenAI, ...)    │
│  - Factory-based selection (create_llm_client)      │
└───────────────────┬─────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────────────────┐
│           Workflow Parser & Validator               │
│  - Validates parameters                             │
│  - Applies defaults                                 │
│  - Checks for missing required params               │
└───────────────────┬─────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────────────────┐
│          Workflow Orchestrator                      │
│  - Sequences MCP service calls                      │
│  - Manages file paths                               │
│  - Handles errors                                   │
└──────┬──────┬──────┬──────┬──────────────────────────┘
       │      │      │      │
       ▼      ▼      ▼      ▼      ▼
    RCSB  Ligand Protein Moldina Ligand
    Down   Prep   Prep   Docking Prep (poses)
```

  ### Centralized Workflow Metadata

  Workflow structure lives in two modules:
  - [services/llm_orchestrator/step_table.py](../services/llm_orchestrator/step_table.py):
    the Steps as `WorkflowOrchestrator` runs them, the rows of `DEFAULT_STEPS` (their order, the
    Steps each one reads from, and its work).
  - [services/llm_orchestrator/workflow_definition.py](../services/llm_orchestrator/workflow_definition.py):
    the Step names (`WORKFLOW_STEPS`) and labels, the required parameters per Step, the default
    Parameters, and the map of which Steps a changed Parameter invalidates for a Rerun.

  The MCP service endpoints are in neither: their defaults and the `MCP_*_URL` overrides live in
  [common/config.py](../common/config.py).

  `WorkflowParser` and `rerun_planner` read `workflow_definition`; `WorkflowOrchestrator` runs the
  step table.

---

## Quick Start

### 1. Start All Services

```bash
docker compose up -d
```

### 2. Choose an LLM

No LLM provider is configured by default (`LLM_PROVIDER=none`), and every
natural-language command needs one. Without it the CLI prints how to set one
up and exits; `--check-health` reports the LLM as "not configured".

**A cloud provider** (no download; see [Supported LLM Providers](#supported-llm-providers)):

```bash
LLM_API_KEY=sk-... python nlp_orchestrator.py --llm-provider openai --llm-model gpt-4o-mini "Download 6lu7 and ATP"
```

**A local Ollama** (opt-in container, ~4.8 GB image plus a model):

```bash
docker compose --profile local-llm up -d ollama

# Download a model (one-time; persists in the ollama-data volume)
docker exec -it mcp-llm ollama pull gemma3:4b            # ~3.3 GB, lighter
# docker exec -it mcp-llm ollama pull qwen2.5-coder:7b-instruct-q4_K_M   # ~4.7 GB
# docker exec -it mcp-llm ollama pull phi3               # ~2 GB, fastest
```

The GUI's Settings can download these too, with a progress bar (see
[GUI_GUIDE.md](GUI_GUIDE.md)); the models land in the same volume, so the
CLI sees them.

To avoid repeating flags, set `LLM_PROVIDER`, `LLM_MODEL` (and
`LLM_API_KEY`) in `.env` (see `.env.example`). Docker Compose passes them to
`script-runner` and `ui`; a `python nlp_orchestrator.py` run on the host
doesn't read `.env`, so export them in your shell there. Such a run also needs
`MCP_SHARED_SECRET` exported (every call to a tool service carries it), and `MCP_*_URL` when the
services are not on `localhost`.

### 3. Check Service Health

```bash
python nlp_orchestrator.py --check-health
```

### 4. Optional: Select Provider/Model at Runtime

```bash
# Ollama with a given model
python nlp_orchestrator.py --llm-provider ollama --llm-model mistral "Download 6lu7 and ATP"

# Explicit endpoint (e.g. an Ollama app on the host, or a GPU workstation)
python nlp_orchestrator.py --llm-provider ollama --llm-endpoint http://localhost:11434 --llm-model phi3 "Download 6lu7"
```

### 5. Run Your First Workflow

```bash
python nlp_orchestrator.py "Download ligands ATP, HEM and protein 6lu7, prepare them for docking and perform docking with center 10,20,30 and box size 25,30,35"
```

---

## Usage

### Command-Line Mode

**Basic usage:**
```bash
python nlp_orchestrator.py "YOUR_NATURAL_LANGUAGE_COMMAND"
```

**Examples:**

```bash
# Simple download
python nlp_orchestrator.py "Download protein 6lu7"

# Download and prepare
python nlp_orchestrator.py "Download ATP and 6lu7, then prepare them"

# Full workflow
python nlp_orchestrator.py "Download ligands ATP, HEM and protein 6lu7, prepare them for docking and dock with center 10,20,30 and box size 25,30,35"

# With custom parameters
python nlp_orchestrator.py "Download 1ABC and ligand NAD, prepare at pH 5.0, dock with exhaustiveness 16"
```

### Local File Input

Use `--protein-file` and/or `--ligand-files` to dock against local structures instead of
(or alongside) RCSB downloads. Local files are copied into the Job's `local/protein/` and
`local/ligands/`; whatever is given as an ID is downloaded from RCSB.

```bash
# Local protein file, ligand still downloaded from RCSB
python nlp_orchestrator.py --protein-file /data/6lu7.pdb \
  "prepare and dock ATP, center 10 20 30 box 25 30 35"

# Local ligand file(s), protein still downloaded from RCSB
# (repeat --ligand-files once per file; it takes a single path each time)
python nlp_orchestrator.py --ligand-files /data/ATP.sdf --ligand-files /data/HEM.sdf \
  "download 6lu7, prepare and dock, center 10 20 30 box 25 30 35"

# Both local — no RCSB download at all
python nlp_orchestrator.py --protein-file /data/6lu7.pdb --ligand-files /data/ATP.sdf \
  "prepare and dock, center 10 20 30 box 25 30 35"
```

Accepted protein extensions: `.pdb`, `.cif`, `.mmcif` (mmCIF is converted to PDB with
gemmi during protein preparation). Accepted ligand extensions: `.sdf`, `.mol`, `.mol2`,
`.pdbqt`. The CLI checks these flags at startup, before it connects to an LLM, asks
anything or creates a Job folder: a path that doesn't exist, a wrong extension, or a
`--ligand-folder` that is not a directory prints one line naming the flag and the path, and
the CLI exits with code 1. A multi-model
protein file (an NMR entry) is docked against its first model.

A single `.sdf` path given to `--ligand-files` may itself contain multiple molecules
(`$$$$`-delimited records) — all of them are docked, not just the first. See
[Multi-Molecule SDF Files](LIGAND_PREPARATION.md#multi-molecule-sdf-files) for naming and
partial-failure behavior.

These flags also work with `--interactive` mode and apply to every `new_workflow` request
issued in that session.

What may be given together (the same rule for the CLI, the GUI and every run):

| Given together | Result |
|---|---|
| `--ligand-files` and ligand IDs | Both are docked |
| A protein file and a PDB ID | Refused (`Protein: …`) |
| A ligand folder and ligand files or ligand IDs | Refused (`Ligands: …`) |
| One ligand ID twice (letter case ignored), also after a name was resolved to an ID | Refused (`Ligands: …`) |

This includes a flag and what the LLM read in the request: `--protein-file x.pdb "download 6lu7
…"` prints `❌ Failed to process workflow: Protein: …` and exits 1, without leaving a Job folder.
When both give a path for the same thing, the flag's is used. A source given *later*, in a Session
command, a clarification answer or a chat message, replaces the one it contradicts: after
`--protein-file`, `set protein to 6lu7` docks 6lu7.

For docking one protein against every ligand file in a folder, see
[Batch Docking from a Folder](BATCH_DOCKING.md) (`--ligand-folder`).

### Interactive Mode

This section describes `nlp_orchestrator.py`'s interactive terminal
session. The web GUI (`ui_nice/`, logic in `ui/core/`) runs on the same
`InteractiveSession`/`WorkflowStateManager` and covers part of it with its
own controls: redocking after a parameter change, Load/resume, revision
history/undo, and named result bundles. GUI chat also accepts `show
history`, `undo N` and `save results/docking/visualization as <name>`,
resolved deterministically without an LLM call. See
[docs/GUI_GUIDE.md](GUI_GUIDE.md). See
[docs/STATE_PERSISTENCE_STRATEGY.md](STATE_PERSISTENCE_STRATEGY.md) for the
persistence layer these features are built on.

```bash
python nlp_orchestrator.py --interactive
```

Then type commands interactively:
```
🧬 > Download 6lu7 and ATP, prepare and dock
🧬 > state
🧬 > change ligand to HEM
🧬 > set center to 10, 20, 30
🧬 > save results as hem_box_a
🧬 > show history
🧬 > new Download 6lu7 and ADP, prepare and dock
🧬 > end session
```

#### Session behavior

1. First natural-language request starts the active session job.
2. After completion the CLI blocks and waits for a follow-up command.
3. Use `state` to inspect the active job (disk-backed parameters).
4. Use `new <request>` to explicitly start a fresh workflow in the same session. A `new` whose
   run starts and then fails or is stopped still becomes the active Job (the prompt shows its
   ID, and `state` shows the failure). A `new` that fails before its run starts (the
   clarification is not resolved, the ligand choice is cancelled, or an error before the run)
   leaves the session with no active Job and removes the empty Job folder it created; Job
   commands then answer "No active job" until the next `new`. In a command chain, either case
   stops the chain.
5. Use `end`/`quit`/`exit` or "end session" to stop. Ctrl+C, Ctrl+D, or the end of piped input (`printf '<request>\n' | python nlp_orchestrator.py -i`) also ends the session, with exit code 0. Ctrl+C while a run is going does not stop it: the dock keeps running in moldina-runner, and saving that Job's results is refused until a `rerun` completes.

#### Multi-intent command sequencing

A single input line may chain more than one follow-up command with `and`,
`then`, or `and then`:

```
🧬 [job_abc123] > state and save results as hem_box_a
🧬 [job_abc123] > show history then undo 14
🧬 [job_abc123] > change ligand to HEM and rerun docking
```

Each recognized step is printed as a numbered plan, then executed in order
after one confirmation for the whole sequence:

```
Multi-step command detected (2 steps):
  1. change ligand to HEM
  2. rerun docking
Execute these 2 steps in order? [Y/n]: y

[Step 1/2] change ligand to HEM
...
[Step 2/2] rerun docking
...

Multi-step command summary: 2/2 steps completed.
```

Execution **stops at the first step that fails** — the effects of any
earlier, already-completed steps are kept (they were already persisted to
disk before the failing step ran). The summary explains where it stopped:

```
Multi-step command summary: 1/2 steps completed. Stopped after step 2 ("rerun docking") failed.
```

An `end_session` step anywhere in the chain (e.g.
`save results as x and end session`) ends the session immediately after
running, same as typing it alone.

**How splitting works:** a boundary word (`and`/`then`) is only treated as a
split point when the text right after it independently looks like a
complete command on its own (deterministic pattern match — the same one
used for single-command classification, see below). This is what lets
`"set center 5,6,7 and box 20,20,20"` — a single compound
`update_parameters` command whose second half (`"box 20,20,20"`) isn't a
command on its own — run exactly as it always has, as one command, while
`"change ligand to HEM and rerun docking"` correctly splits in two (its
second half, `"rerun docking"`, is a recognizable command by itself).

For a `then`-containing input the deterministic splitter can't parse (e.g.
free-form phrasing like `"please show me the state then save it as trial
one"`), one additional LLM call is tried as a second pass — it proposes a
plain-text split, which must hold exactly the words of the input (apart from
"and"/"then"); each piece is then re-validated with the normal classifier
before being trusted, and the result is discarded (falling back to the
single-command path) if that validation fails. This second pass is **not**
attempted for `and`-only input, since "and" appears too often in ordinary
single commands to justify an LLM call on every occurrence. If even the
`then` case can't be split, a short guidance note is printed and the whole
input is dispatched as one command, unchanged:

```
🧬 [job_abc123] > dock it then somehow fix it
Note: treating this as a single command — chain complete commands with 'and'/'then', e.g. 'state and save results as trial_a'.
```

Splitting only ever applies to follow-up commands in an already-active
session — a `new <request>` (or the very first command before any job
exists) is always treated as one atomic natural-language request, since its
own text may legitimately contain "and"/"then"/"dock" as ordinary workflow
vocabulary (e.g. `"new Download 6lu7 and ADP, prepare and dock"`).

#### Intent classification for follow-up commands

Both front ends recognise a message with one module, `services/llm_orchestrator/intent.py`
(`recognize_intent`), so the same message has the same intent in the CLI and in the GUI chat. The
CLI also cuts a chained message into its commands with `split_commands`; the GUI takes a message as
one command. Each front end decides only what it does with it: the CLI acts on
every intent below; the GUI acts on history, undo, save, the geometry and algorithm commands and a
bare run, and gives anything else to its parameter parse. When a job is active, every command is
classified into one of these intents before dispatch:

| Intent | Example inputs | Behavior |
|---|---|---|
| `show_state` | `state`, `show state` | Print disk-backed parameters and status |
| `show_history` | `history`, `show history` | Print revision history table |
| `end_session` | `end`, `end session`, `quit session` | Exit the session cleanly |
| `new_workflow` | `new <request>` | Start a fresh workflow |
| `update_parameters` | `change ligand to HEM`, `set center to 10,20,30` | Extract updates via LLM, persist to disk, invalidate affected services |
| `set_protein_geometry` | `set up box center as protein center`, `look across all protein` | Compute `center`/`box_size` from the loaded protein's own bounding box, persist to disk, invalidate affected services ([below](#set-protein-geometry)) |
| `set_docking_algorithm` | `use vina`, `switch to PSO`, `dock with vina` | Switch the docking search; the "dock with …" forms rerun too ([below](#set-docking-algorithm)) |
| `search_ligand` | `search adenosine`, `find ligand heme` | Search RCSB ligands by name and pick one, which becomes the session's ligand ([below](#search-a-ligand-by-name)) |
| `save_results` | `save results as hem_box_a` | Save named result bundle from current docking/visualization outputs |
| `undo_revision` | `undo 14` | Restore parameters/state to a prior revision |
| `rerun_steps` | `rerun`, `dock`, `rerun docking` | Re-execute invalidated steps with pre-flight validation |
| `help` | `help`, `?` | Print command reference |

Recognition has two tiers. The rules (`deterministic_intent`, in this order: state, history, end,
help, undo, save, new, search, algorithm, rerun, geometry, then the `change|set|use|update|switch`
prefix) answer without an LLM call; "change ligand to HEM" is an `update_parameters` by its prefix.
During an active job, a message no rule matches is classified by the LLM
(`workflow_llm_parser.classify_intent_with_llm`); a failed call is `unknown`. With no job, an
unmatched message is a new Workflow request, and so is a `rerun_steps` that names what to dock
(`dock MK1 into 1HSG …`, `run 6lu7`): with nothing to re-execute it is read as the request it is.
A bare run word (`run`, `rerun`, `start docking`) names nothing, so with no job it answers
`No active job yet. Start a workflow first.` Both front ends apply this rule.

#### Update parameters

After classifying `update_parameters`, the system:
1. Calls the LLM to extract the concrete field → value mapping.
2. Merges the changes with the current persisted parameters. A source replaces the one it contradicts (see [Local File Input](#local-file-input)); sources that cannot be docked together print `❌ <reason>`, change nothing and stop a command chain.
3. If anything changed, saves a new checkpoint revision to disk, drops a GUI draft older than it, and marks the changed keys as not yet run.
4. Prints a confirmation with a hint to `rerun`.

#### Set protein geometry

`set_protein_geometry` is classified deterministically, like the other
common keywords — never sent to the LLM, since the LLM has no access to
the protein's atom coordinates and this codebase never lets it guess
`center`/`box_size` (`intent.py::detect_protein_geometry_command()`,
checked in `deterministic_intent()` just before the generic
`update_parameters` prefix match, so "set up box center as protein
center" isn't swallowed by it). After classifying, the system:
1. Reads the current session's last `prepare_protein` result
   (`InteractiveSession.last_results`) for the prepared receptor PDB path,
   translating it from the MCP service's own container mount to this
   process's local one (`common.path_utils.from_container_path`); a path
   outside the output folder is not read.
2. If no prepared protein exists yet, prints a message asking the user to
   run protein preparation first — no error, no guess.
3. Computes `center` (bounding-box midpoint) or `box_size` (bounding-box
   extent, +10% margin) from the file's `ATOM` records
   (`common.pdb_geometry.read_protein_geometry`).
4. Persists the result exactly like `update_parameters` does (both
   call `InteractiveSession.change_parameters()`), invalidating
   `dock`/`visualize` and printing a `rerun` hint.

The GUI's chat (`ui/core/chat.py`) uses the same `detect_protein_geometry_command()`
function ahead of its own chat-parsing call, so both commands work
identically from the browser — see
[GUI_GUIDE.md](GUI_GUIDE.md#auto-filling-the-docking-box-from-the-protein).

#### Search a ligand by name

RCSB downloads a ligand by its component ID (`ATP`, `HEM`, `NAD`). When you
only know a name, the CLI searches RCSB's chemical component dictionary
(the `search_ligands` tool, [API.md](API.md#tool-search_ligands)) and lets
you pick the ID. It does this in two places.

**A name in a new request.** In the first request of a session, or a
`new <request>`, a ligand that doesn't look like a component ID (more than
four characters, or not only letters and digits) is searched before
anything runs, and you must choose:

```
🧬 > Download 6lu7 and adenosine, prepare and dock with center 10,20,30 and box 25,25,25

Detected ligand name 'adenosine' in workflow input. You must choose a specific RCSB ligand before execution.

Found 10 ligand candidate(s) for 'adenosine':
  1. A1II9 - A1II9 score=1.000
  2. ADN - ADN score=0.959
  3. AMP - AMP score=0.917
  ...
 10. 5FA - 5FA score=0.879
Choose ligand by index or component ID (blank to cancel): 2
```

At most 10 candidates are listed, best first; RCSB returns only the IDs, so
each one's "name" is its ID again. Answer with the number or a component ID
typed directly. Any other answer (a number not in the list, or text that is not a
component ID of 1–5 letters or digits) is refused with a message quoting it, and the
question is asked again. A blank answer, or
a name with no match, cancels the workflow. The same name used twice is
asked once. IDs in the same request (`ATP`, or a five-character one such as `A1II9`)
are used as they are. Ligand names typed as an
answer during clarification go through the same search and choice before the run.

**A follow-up `search`.** In an active session, `search <name>`,
`find <name>` or `lookup <name>` (optionally `search for ligand named …`)
runs the same search and list. With no name it asks for one. The chosen ID
**replaces all of the session's ligands**: it is saved as a new parameters
revision (source `search_ligand`, so `history` and `undo` see it), the
download, `prepare_ligands`, `dock` and `visualize` are marked for rerun, and `rerun` then downloads and docks it.
A blank answer cancels without changing anything. A follow-up
`change ligand to <name>` is *not* searched, so use `search` instead (see
below for what happens to a name used as an ID).

**What a search finds.** It matches `chem_comp.name`, which is usually the
systematic name: "adenosine" finds ADN and AMP, but "aspirin" finds nothing
(its entry is named "2-(ACETYLOXY)BENZOIC ACID"; its ID is `AIN`). With no
match the CLI prints "No ligands found for '…'". The `rcsb-downloader`
service keeps each query's results in memory (case-insensitive) until it
restarts.

**The GUI has no ligand search.** Its chat and form take component IDs only.
A name there is downloaded as if it were an ID; that download fails, the
ligand is left out of the run and named in the run's warnings ("… not found
on RCSB -- not docked"), and if it was the only one the run fails with "No ligand could
be downloaded from RCSB: …". Search in the CLI, or on
[rcsb.org](https://www.rcsb.org/), then enter the ID.

#### Set docking algorithm

`set_docking_algorithm` is also classified deterministically
(`intent.py::detect_docking_algorithm_command()`). It is checked in
`deterministic_intent()` before the `rerun|run|dock|execute` prefix, because
otherwise "dock with vina" would rerun with the old algorithm. It is
anchored over the whole command, so a longer sentence that only mentions an
algorithm ("dock 6lu7 with ATP", "dock with vina and visualize") doesn't
match. Recognised forms (case-insensitive, with an optional trailing
"algorithm"/"search"/"mode"):

| Command | Effect |
|---|---|
| `use vina`, `switch to PSO`, `change to moldina` | switch only |
| `set docking_algorithm vina`, `set the docking algorithm to monte carlo`, `algorithm: vina` | switch only |
| `dock with vina`, `redock using moldina`, `rerun with pso` | switch, then rerun |

Algorithm names: `vina`, `autodock vina`, `monte carlo`, `vina (monte carlo)`
→ `vina`; `moldina`, `pso`, `moldina (pso)` → `moldina`
(`common/docking_algorithm.py`). An unknown name ("use gnina") isn't
matched. It reaches the LLM `update_parameters` extraction, and
`_handle_update_parameters()` rejects it with "Docking algorithm 'gnina' is not
recognised…" instead of persisting it.

In the CLI, a switch persists a checkpoint (unless the session already uses
that algorithm) and invalidates `dock`/`visualize`. "dock with …" then goes
straight to the rerun plan (dock and visualize only, `[Y/n]`), also when the
session already uses that algorithm (a plain redock). If the LLM intent
classifier, rather than the detector, returns this intent, its name is
normalised the same way and an unknown one is rejected. The GUI
chat runs the same detector before its LLM parse. "use …" only switches;
"dock with …" switches and then does what **Run Docking** does.

#### GUI run command

A bare run command, `run`, `start docking`, `redock it again`, `go ahead`, is a
`rerun_steps` in both front ends (`intent.py::detect_run_command()`, one of the
rerun rules of `deterministic_intent()`). It is anchored over the
whole message, and only filler words (`it`, `the`, `docking`, `job`,
`again`, `now`, …) may follow the verb, so "dock ATP into 6lu7" or
"run 6lu7" still go to the LLM parse. In the GUI it does what **Run Docking** does
(`PageController.run_docking`): it starts a new session or stages the
redock plan for the Confirm redock dialog, and any refusal is the chat's
reply. A `rerun_steps` that names something ("run 6lu7", from the broader
`rerun|run|dock|execute` prefix) is rerun by the CLI and parsed by the GUI.

A GUI chat message changes only the form fields it names. The parser fills
every default (`docking_algorithm`, `cpu`, `exhaustiveness`, `ph`, …), and
a follow-up carries the previous turn's values, but neither reaches the
form, so the user's own choices survive the message. The first-parse prompt doesn't show `ph`/`exhaustiveness`/`cpu`/
`population` at their defaults in its examples, so the model doesn't echo
them as if the user had named them. An algorithm the LLM names but nobody
recognises is reported once ("…is not recognised, so Moldina (PSO) stays
selected") and is not carried into later follow-ups.

#### Rerun steps

`rerun`, `dock`, or `rerun docking` triggers a partial re-execution:

1. Required parameters for all planned steps are validated before the plan is shown.
2. When something changed or is unfinished, only steps not yet successfully executed (or invalidated by a parameter change) are included.
3. User confirms the plan before execution starts.
4. On success the executed set is updated; `last_status` returns to `completed`.

`last_status` shows `parameters_changed` whenever parameters have been updated but not yet re-executed.
Only a Rerun that completes clears the pending changes. A Rerun that fails, is stopped, or is
declined at `Execute partial rerun?` keeps them (and stops a command chain), so `save` stays
refused until a Rerun completes.

With nothing changed, a bare `rerun` in the CLI runs every Step again. The GUI's **Run Docking**
then runs only Steps the last run did not finish, or answers that there is nothing to redock.

#### Revision history and undo

`history` prints a table of all checkpoint events for the active job:

```
Revision history for job job_abc123:
    Rev  Timestamp                   Type                    Details
  -------------------------------------------------------------------------------
      1  2026-04-24T10:00:00.000...  parameters_update       source=initial_parse [params]
      2  2026-04-24T10:05:00.000...  state_update            step=dock [state]
      3  2026-04-24T10:10:00.000...  parameters_update       source=interactive_update [params]

  Parameters are currently at revision 3.
  Use 'undo <revision>' to restore any prior revision.
```

The number is the revision of the current *parameters*, the same one the
GUI's `show history` reports. A `state_update` revision (e.g. 2 above)
doesn't move it.

`undo <revision>` restores that revision's parameters/state to the latest files, clears any GUI draft, and creates a new `undo_restore` revision so the action is auditable. After undo, what differs from the last run is marked as needing re-execution (everything, in a Job without a run record); use `rerun` to apply. If the results already come from the restored parameters, there is nothing to rerun. Only revisions marked `[params]` can be restored: a `state_update` revision alone (e.g. 2 above) is refused, because it would roll the prepared inputs back under Parameters they no longer match, as the GUI's revision panel also refuses.

A Job whose Revision history cannot be read (a corrupt or missing `workflow_manifest.json`, or a
corrupt checkpoint) is never written over. `show history` and `undo` print one line,
`❌ Cannot read the revision history: <path>: <reason>`, and change nothing. A history another
writer holds locked prints `❌ The revision history is busy: …`. See
[STATE_PERSISTENCE_STRATEGY.md](STATE_PERSISTENCE_STRATEGY.md).

#### Save named result bundles

`save results as <name>`, `save docking as <name>`, or `save visualization as <name>` copies the current job artifacts into a named bundle:

```
orchestrator_output/job_<id>/saved_results/<name>/
  metadata.json
  docking_results/        ← scope: docking or all
  visualization/          ← scope: visualization or all
  docking_box.json        ← generated from current parameters
```

The job folder keeps every earlier run's output files, so a bundle copies only the per-ligand
files (`<ligand>_out.pdbqt`, `<ligand>_out.log`, `<ligand>_moldina_output.log`,
`<ligand>_poses.<format>`) of the ligands the last run's dock Step lists in
`workflow_results.json`, and of the per-run files (`center_<run>.txt`, `parameters_<run>.txt`,
`docking_progress_<run>.json`, `STOP_REQUESTED_<run>`) only those of the run
`current_docking_run.json` names. Other files in those folders are copied as they are.

**Save is blocked**, before any question, when there is no active Job, while a run of the Job is going anywhere or was interrupted, when parameters have been changed but not yet re-executed (`last_status = parameters_changed`), when the current parameters have not been run, or when the last run did not complete (`❌ Cannot save: the last run did not complete (status: failed).`). This prevents saving results that don't match the current parameter state. Run `rerun` first, or `undo` to revert. The CLI and the GUI use the same check (`save_block`; see [STATE_PERSISTENCE_STRATEGY.md](STATE_PERSISTENCE_STRATEGY.md#interactive-guardrails)).

Save scope keywords:

| Command | Scope |
|---|---|
| `save results as <name>` | docking + visualization (all) |
| `save docking as <name>` | docking results only |
| `save visualization as <name>` | visualization only |

If the bundle name already exists, the CLI asks `Overwrite? [y/N]`. Overwriting replaces the whole old bundle. Declining saves under `<name>_HHMMSS` instead (`_2`, `_3`, ... appended if that is taken too), and the success line prints that final name. The GUI offers the same two choices as buttons (see [docs/GUI_GUIDE.md](GUI_GUIDE.md#saving-results-bundles)).

Valid bundle names: `[A-Za-z0-9][A-Za-z0-9._-]{0,63}` (max 64 characters) — no path separators, no `..`, no reserved names.

### Options

```bash
python nlp_orchestrator.py --help

Options:
  --interactive, -i         Run in interactive mode
  --llm-provider NAME       LLM provider name (default: LLM_PROVIDER, else none)
  --llm-endpoint URL        LLM API endpoint URL (default: LLM_ENDPOINT, else http://localhost:11434)
  --llm-model MODEL         LLM model name (default: LLM_MODEL)
  --llm-api-key KEY         Deprecated (visible in the process list): set LLM_API_KEY instead
  --llm-base-url URL        Base URL for openai_compatible servers (e.g. http://localhost:1234/v1 for LM Studio)
  --output-dir DIR          Output directory (default: ./orchestrator_output)
  --protein-file PATH       Local protein .pdb/.cif/.mmcif file instead of downloading from RCSB
  --ligand-files PATH       Local ligand file; repeat the flag for multiple ligands
  --ligand-folder DIR       Directory of local ligand files, scanned recursively (instead of --ligand-files or ligand IDs in the command)
  --check-health            Check all services and exit
  --list-models             List available models from selected provider
  --verbose {low,normal,mcp_demo}  Verbosity level (default: low)
  --clarification-mode MODE Missing-parameter mode: hybrid (default) or legacy
  --debug                   Enable debug logging
```

Environment variable alternative:

```bash
CLARIFICATION_MODE=legacy python nlp_orchestrator.py "Download 6lu7 and ATP, prepare and dock"
```

An unknown `CLARIFICATION_MODE` value stops the CLI at startup with a usage error naming it
(exit code 2).

---

## Natural Language Examples

### What You Can Say

**Download structures:**
- "Download protein 6lu7"
- "Download ligands ATP and HEM"
- "Get protein 1ABC and ligand NAD from RCSB"

**Preparation:**
- "Prepare them for docking"
- "Prepare at pH 7.4"
- "Prepare protein and ligands with hydrogens"

**Docking:**
- "Dock with center 10,20,30 and box size 25,30,35"
- "Run docking with exhaustiveness 16"
- "Dock using 8 CPUs and population 1000"

**Complete workflows:**
- "Download ATP, HEM and protein 6lu7, prepare and dock"
- "Get 1ABC and NAD, prepare them, then dock with center 15,25,35 and box 30,30,30"
- "Dock all ligands in the folder into 6lu7 at pH 5.0" (with `--ligand-folder`; see [BATCH_DOCKING.md](BATCH_DOCKING.md))

### Supported Services

The LLM can identify these workflow stages:

1. **`get_input_files`** - Get protein/ligand structures (downloaded from RCSB, or copied from local files)
2. **`prepare_ligands`** - Prepare ligands for docking
3. **`prepare_protein`** - Prepare protein for docking
4. **`dock`** - Run molecular docking
5. **`visualize`** - Convert docked poses to PDB/SDF/MOL2 for the GUI's in-browser 3Dmol.js viewer (see [GUI_GUIDE.md](GUI_GUIDE.md))

### Supported Parameters

**Structure selection:**
- `protein_id` - PDB ID (e.g., "6lu7", "1ABC")
- `ligand_ids` - List of ligands (e.g., "ATP", "HEM", "NAD"); a count is written out as copies
  ("two ATP" → `["ATP", "ATP"]`)
- `co_dock` - `true` to dock every ligand together in one box (one affinity for the assembly,
  not comparable with a per-ligand one); default `false`. The parser sets it when the request
  names copies of a ligand ("two ATP", "a pair of", "copies of") or asks for ligands together, in
  one box or co-docked, and leaves it false for one ligand, a plain list of different ligands,
  "separately", a screen and a ligand folder (a folder is never co-docked). A repeated ligand ID
  without `co_dock` is refused, naming co-docking as the way to dock copies. The shape gate keeps
  only a JSON boolean. All four prompts that read Parameters (the workflow, the follow-up, the
  command extractor and the session intent) state the rule. After the first message's reply,
  the parser checks it against the request's own words (`request_copies.read_copies`): a
  ligand the reply named fewer times than the request counts ("two ATP", "2 HEM molecules")
  gets its copies and `co_dock: true`; "together", "copies", "co-dock" or "one box" set
  `co_dock` true; "each on its own", "separately" or "screen" set it false; and a `co_dock`
  true with neither copies nor such a word becomes false. A ligand the reply left out stays out

**Preparation:**
- `ph` - pH value (default: 7.4)
- `add_hydrogens` - Add hydrogens (default: true)
- `remove_waters` - Remove waters (default: true)

**Docking (critical):**
- `center` - Docking box center [x, y, z]
- `box_size` - Box dimensions [x, y, z] in Angstroms
- `docking_algorithm` - `moldina` (PSO, default) or `vina`
- `exhaustiveness` - Search thoroughness, Vina mode only (default: 8)
- `cpu` - CPUs per ligand, Vina mode only (default: 1)
- `population` - PSO population size, PSO mode only (default: 500)
- `num_modes` - Poses per ligand (default: 15)
- `energy_range` - Max energy difference from the best pose, kcal/mol (default: 100.0)
- `parallel` / `max_workers` - Dock several ligands at once (default: off / 1)

**Download:**
- `formats` - The file formats the RCSB download asks for, as a dict: `protein` (default `pdb`) and `ligand` (default `sdf`). The download reads it, so changing it re-runs every Step.

**Visualization:** the `visualize` Step converts the docked poses into all three of `sdf`, `pdb` and `mol2` for the GUI's 3Dmol.js viewer and downloads (PDBQT is the docked poses' own format); no parameter chooses them.

---

## Hybrid Clarification Parser

When required fields are missing or invalid, clarification runs in one of two modes:

- `hybrid` (default): LLM + deterministic safety checks
- `legacy`: deterministic prompts only

### What Hybrid Is

Hybrid clarification keeps validation deterministic, but uses the LLM to improve interaction quality:

1. Parse request with LLM and validate against required schema.
2. Ask one short follow-up for one missing/invalid field.
3. Convert the user answer into strict JSON parameter updates.
4. Re-validate the whole workflow after every turn.
5. Repeat until complete or clarification limit is reached.

### What Hybrid Does

- Uses LLM to generate concise clarification questions.
- Uses LLM to extract structured updates (JSON only).
- Parses `center` and `box_size` from natural-language answers with the LLM.
- Applies an answer only to the parameter the question asked about and to any other parameter the
  answer names itself, so an answer of `13 22.5 5.5` to the box-centre question cannot also set the
  box size. The words each parameter is named by are checked-in config,
  `services/llm_orchestrator/parameter_words.json`; a word that only qualifies another parameter
  does not name it, so "box center 13 22.5 5.5" names the centre alone.
- Never bypasses validation; updates must satisfy required parameter rules.

### Failure Safety

- If an answer cannot be parsed into valid updates, user is prompted to try again.
- Clarification is bounded (`max_turns=8` in hybrid flow).
- If required fields are still unresolved after the loop, workflow execution is stopped.

### How To Use Hybrid

Hybrid is default, so no flag is required:

```bash
python nlp_orchestrator.py "Download 6lu7 and ATP, prepare and dock"
```

Explicitly request hybrid:

```bash
python nlp_orchestrator.py --clarification-mode hybrid "Download 6lu7 and ATP, prepare and dock"
```

Example (missing docking box):

```text
Please provide docking box center as x,y,z: center 10,20,30 and box size 25,30,35
```

### How To Use Legacy Mode

Use legacy mode when you want deterministic prompts only:

```bash
python nlp_orchestrator.py --clarification-mode legacy "Download 6lu7 and ATP, prepare and dock"
```

Or via environment variable:

```bash
CLARIFICATION_MODE=legacy python nlp_orchestrator.py "Download 6lu7 and ATP, prepare and dock"
```

Legacy behavior characteristics:

- No LLM follow-up question generation for missing fields.
- No LLM JSON extraction from clarification replies.
- Docking box prompts: with a `--protein-file` (`.pdb`), the CLI offers that protein's centre
  and a box covering it; otherwise there is no centre default and the centre must be typed as
  three numbers. The box-size offer without a protein file is `DEFAULT_BOX_SIZE`
  (`services/llm_orchestrator/workflow_definition.py`, `[25, 30, 35]`); declining an offer
  asks for numbers.

---

## Output

Each workflow execution creates a job directory:

```
orchestrator_output/
└── job_20261029_070450_7a1a17/
    ├── downloads/                 (RCSB downloads only)
    │   ├── 6LU7.pdb
    │   ├── ATP.sdf
    │   ├── HEM.sdf
    │   └── 6lu7_download_meta.json
    ├── local/                     (copies of local input files, when given)
    │   ├── protein/rec.pdb
    │   └── ligands/ATP__2.sdf     (renamed: the download already uses ATP)
    ├── prepared/
    │   ├── ATP.pdbqt, ATP_prepared.pdb
    │   ├── HEM.pdbqt, HEM_prepared.pdb
    │   ├── receptor/6LU7.pdbqt, receptor/6LU7_prepared.pdb
    │   └── preparation_meta.json
    ├── docking_results/
    │   ├── ATP_out.pdbqt
    │   ├── HEM_out.pdbqt
    │   ├── ATP_moldina_output.log, HEM_moldina_output.log
    │   ├── center_<run_id>.txt, parameters_<run_id>.txt
    │   ├── docking_progress_<run_id>.json
    │   └── current_docking_run.json
    ├── visualization/
    │   ├── ATP_poses.sdf
    │   ├── ATP_poses.pdb
    │   └── ATP_poses.mol2
    ├── saved_results/
    │   ├── atp_box1/
    │   │   ├── metadata.json
    │   │   ├── docking_results/
    │   │   ├── visualization/
    │   │   └── docking_box.json
    │   └── hem_trial_b/
    │       ├── metadata.json
    │       └── docking_results/
    ├── checkpoints/            (rev_XXXXXX_parameters.json / _state.json)
    ├── workflow_parameters.json, workflow_state.json, workflow_manifest.json
    ├── workflow_results.json
    ├── run_record.json         (every run and the revisions it used)
    └── job.log
```

The session files and `checkpoints/` back `state`, `history` and `undo`; see
[STATE_PERSISTENCE_STRATEGY.md](STATE_PERSISTENCE_STRATEGY.md).

**workflow_results.json** contains:
```json
{
  "job_id": "job_20261029_070450_7a1a17",
  "job_name": "",
  "status": "completed",
  "services_executed": ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"],
  "results": {
    "get_input_files": {...},
    "prepare_ligands": {...},
    "dock": {...}
  },
  "errors": []
}
```

`results.get_input_files.input_renames` lists each ligand that had to be renamed because
another input already used its id: `source` (the input path), `ligand_id` (the id it is docked
as, e.g. `ATP__2`) and `renamed_from` (its own stem).

`job_name` is an optional, non-unique display label — `job_id` remains the
sole unique identifier and is unaffected by it. It defaults to `""` when not
supplied. The GUI sets it from the **Session name** field at submission time
(or via the Jobs tab's **Rename** button afterward — see
[docs/GUI_GUIDE.md](GUI_GUIDE.md#naming-a-session)); the CLI (`nlp_orchestrator.py`)
does not currently set it, so CLI-run jobs always persist `"job_name": ""`
unless `execute_workflow(..., job_name=...)` is called directly.

`status` is one of `"completed"`, `"failed"`, or `"cancelled"` —
the last one written when a caller passes `execute_workflow(...,
cancel_event=...)` and that event gets set (e.g. the GUI's **Stop** button,
[docs/GUI_GUIDE.md](GUI_GUIDE.md#stopping-a-running-session)) before the
next step starts; `errors` then includes `"Workflow cancelled by user
request"`. A cancelled job's `services_executed`/`results` reflect whatever
actually finished before cancellation, exactly as a partial run's would.

`execute_workflow()` **merges** into any
`workflow_results.json` already on disk for that `job_dir` instead of
overwriting it: `results` dicts are merged per-step (the new call's step
results win on a repeat), `services_executed` lists the steps this call
executed plus the earlier ones it was not asked to run, and an existing
non-empty `job_name` survives a call that didn't supply one. This means a
session that runs every step, then later redocks (`dock` and `visualize`)
after a box change, still has its inputs and preparations on disk next to
the new dock — a fresh `job_dir` with nothing to merge with simply gets the
new call's results.

Before anything runs, `execute_workflow()` checks the services list against
the step table (`step_table.check_services_list`) and raises
`ServicesListError` for a name the table does not hold, or for a list that
reruns a step but leaves out a later one that consumes its result and has
an earlier result in the job (`dock` alone over a job with a `visualize`
result, for example): merged, that later result would describe inputs that
are gone. Rerunning `get_input_files` is exempt, because a re-download keeps
the files of the input kind that did not change. Every list
`rerun_planner.compute_rerun_steps` returns passes.

**job.log** is a plain-text, append-only narration of a
session's whole timeline in one file — the one place a multi-redock session
reads end-to-end, since `workflow_results.json` only ever holds the current
merged snapshot and the revisioned checkpoints under `checkpoints/` are
structured data, not prose. Each line is
`<UTC ISO timestamp> [LEVEL] <message>`, written by both
`WorkflowOrchestrator.execute_workflow()` (workflow start, one line per step
completion with its duration, one line per MCP tool call, a full traceback
on failure, workflow finish + total elapsed time, and a pointer to the
per-ligand `docking_results/<ligand_id>_moldina_output.log` files rather
than duplicating their content) and `WorkflowStateManager` (a parameter-diff
line on every `save_parameters_checkpoint()` call, a one-liner on every
`save_execution_state_checkpoint()`/`restore_revision()` call) and
`save_results_bundle()` (one line per named-bundle save, success or
failure). See `common/job_log.py::append_job_log()`.

---

## Hardware Requirements

Only for a local LLM; a cloud provider needs none of this.

- **RAM:** 8–16 GB for `gemma3:4b`, 16 GB recommended for
  `qwen2.5-coder:7b-instruct-q4_K_M`
- **Storage:** about 8–9.5 GB (the Ollama image plus one model)
- **GPU:** optional. The Ollama container runs on the CPU (its GPU block in
  `docker-compose.yml` is commented out); the Ollama app on the host uses
  the GPU, or Apple Metal on a Mac.

---

## Model Selection

### Available Models

| Model | Size | Speed | Quality | Use Case |
|-------|------|-------|---------|----------|
| **gemma3:4b** | ~3.3GB | Fast | Good | Recommended, lighter; 8–16 GB RAM |
| **qwen2.5-coder:7b-instruct-q4_K_M** | ~4.7GB | Medium | High | Recommended, strong instruction following |
| **mistral** | ~4GB | Fast | High | Alternative |
| **phi3** | ~2GB | Very Fast | Good | Resource-constrained systems |

The GUI's Settings dialog offers the two recommended models; any other
Ollama model name works too.

### Download Models

```bash
# Qwen 2.5 Coder 7B Q4
docker exec -it mcp-llm ollama pull qwen2.5-coder:7b-instruct-q4_K_M

# Mistral (alternative)
docker exec -it mcp-llm ollama pull mistral

# Phi-3 (lightweight)
docker exec -it mcp-llm ollama pull phi3
```

### List Available Models

```bash
python nlp_orchestrator.py --llm-provider ollama --list-models

# OR
docker exec -it mcp-llm ollama list
```

### Use Different Model

```bash
python nlp_orchestrator.py --llm-provider ollama --llm-model mistral "Download 6lu7"

# Qwen 2.5 Coder 7B Q4
python nlp_orchestrator.py --llm-provider ollama --llm-model qwen2.5-coder:7b-instruct-q4_K_M "Download 6lu7"
```

### Switch Models Without Rebuild

```bash
# Pull model once
docker exec -it mcp-llm ollama pull qwen2.5-coder:7b-instruct-q4_K_M

# Use it immediately (no docker image rebuild)
python nlp_orchestrator.py --llm-provider ollama --llm-model qwen2.5-coder:7b-instruct-q4_K_M "Download 6lu7 and ATP, prepare and dock"
```

---

## Troubleshooting

### Ollama Not Starting

Ollama is opt-in; a plain `docker compose up -d` doesn't start it.

**Start it:**
```bash
docker compose --profile local-llm up -d ollama
```

**Check if running:**
```bash
docker ps | grep ollama
```

**View logs:**
```bash
docker logs mcp-llm
```

**Restart:**
```bash
docker compose --profile local-llm restart ollama
```

### Model Not Found

**Download the model:**
```bash
docker exec -it mcp-llm ollama pull gemma3:4b
```

**Check available models:**
```bash
docker exec -it mcp-llm ollama list
```

### GPU Not Detected

The Ollama container's GPU block in `docker-compose.yml` is commented out;
uncomment it first. Then:

**Check NVIDIA Docker support:**
```bash
docker run --rm --gpus all nvidia/cuda:11.8.0-base-ubuntu22.04 nvidia-smi
```

**If not working:**
- Install NVIDIA Container Toolkit: https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html
- Restart Docker Desktop

### Slow Inference

**Use smaller model:**
```bash
docker exec -it mcp-llm ollama pull phi3
python nlp_orchestrator.py --llm-provider ollama --llm-model phi3 "..."
```

**Check GPU usage:**
```bash
nvidia-smi
```

### The LLM Does Not Answer

A failed request is one line beginning `❌ Failed to process workflow: ` in the
CLI (exit code 1; an interactive session goes on), and a reply beginning
`Sorry, I couldn't parse that: ` in the GUI chat. After it comes the reason,
with the provider's own message where it sent one.

### LLM Returns Invalid JSON

A reply without JSON, or whose `services` or `parameters` has the wrong shape, is refused with a
line naming the field. A single parameter of the wrong shape (say, a string where the list of
ligands belongs) is left out, as if the LLM had not given it, and asked for if it is needed.

**Try different model:**
```bash
python nlp_orchestrator.py --llm-provider ollama --llm-model mistral "..."
```

**Enable debug mode:**
```bash
python nlp_orchestrator.py --llm-provider ollama --llm-model gemma3:4b --debug "..."
```

### Empty Docking Coordinates From LLM

Some models may return empty arrays for docking coordinates, for example `center: []` or `box_size: []`.
The orchestrator flags these for clarification (instead of running docking with invalid values) and asks follow-up questions.

Accepted input format at the prompt:
```text
10,20,30
[10,20,30]
```

If an answer cannot be parsed, the question is asked again. There is no default centre.

### Invalid Protein ID Clarification

If the LLM extracts an invalid protein ID (for example `6lu`), it is reported as invalid (not missing) and the orchestrator asks for a corrected 4-character PDB ID before continuing.

### Service Connection Errors

**Check all services:**
```bash
python nlp_orchestrator.py --check-health
```

**Restart services:**
```bash
docker compose restart
```

---

## Best Practices

### Do

- **Be specific** with protein and ligand IDs
- **Provide docking parameters** (center, box_size) when possible
- **Check service health** before running workflows
- **Use appropriate model** for your hardware
- **Review workflow summary** before execution
- **Keep Ollama updated** for best performance

### Do Not

- **Use vague descriptions** ("dock some ligands")
- **Omit critical parameters** without being prepared to enter them
- **Run multiple heavy workflows** simultaneously
- **Run Ollama on the CPU** if you have a GPU (much slower; use the Ollama app on the host, or enable the container's GPU block)
- **Ignore error messages** (they contain useful info)

---

## API Integration

### Python API

You can use the orchestrator programmatically:

```python
from common.config import load_tool_service_settings
from common.mcp_client import HttpToolServices
from services.llm_orchestrator import (
    WorkflowOrchestrator, OllamaAdapter, WorkflowParser, parse_workflow_with_llm,
)

# Initialize components (the tool services at MCP_*_URL, with MCP_SHARED_SECRET)
settings = load_tool_service_settings()
llm_client = OllamaAdapter(endpoint="http://localhost:11434", model="gemma3:4b")
orchestrator = WorkflowOrchestrator(
    output_base="./my_output", tools=HttpToolServices(settings.urls, settings.secret))
parser = WorkflowParser()

# Parse user input
user_input = "Download 6lu7 and ATP, prepare and dock"
parsed = parse_workflow_with_llm(llm_client, user_input)

# Validate workflow
workflow = parser.validate_workflow(parsed)

# Check for missing parameters
if parser.has_missing_parameters():
    print(parser.format_missing_prompt())
    # Handle missing parameters...

# Execute workflow (job_name is optional and purely a display label). A Job id from
# generate_job_id() has the Job-folder form, which `cleanup-jobs` recognises.
from common.utils import generate_job_id
results = orchestrator.execute_workflow(workflow, job_id=generate_job_id(), job_name="My batch run")

print(f"Status: {results['status']}")
print(f"Output: {orchestrator.output_base / results['job_id']}")
```

`parse_workflow_with_llm` raises `LLMReplyError` (a `ValueError`; its `field` is `"services"`,
`"parameters"` or, without any JSON, `None`) when the model's answer is not a workflow, and
`validate_workflow` raises `SourceError` (a `ValueError`) for sources that cannot be docked
together. `parse_workflow_with_llm` raises `LLMError` when the provider gives no usable
reply. Its subtypes, also exported by `services.llm_orchestrator`:

| Error | What the provider did |
|---|---|
| `LLMTransportError` | Unreachable, timed out, or HTTP 5xx |
| `LLMAuthError` | HTTP 401 or 403 |
| `LLMRequestError` | Any other HTTP 4xx; or the key or URL cannot be sent |
| `LLMResponseError` | Answered with something other than its API's reply |
| `LLMEmptyResponseError` | Answered without text |

---

## Performance Tips

### For Faster Inference

1. **Use GPU:** the Ollama app on the host, or the container with its GPU block enabled
2. **Choose smaller model:** `gemma3:4b` or `phi3` rather than a 7B model
3. **Reduce temperature:** Lower temperature = faster but less creative (`temperature` in
   `services/llm_orchestrator/llm_policy.json`, 0.1 by default)
4. **Keep model loaded:** Ollama keeps models in memory after first use

### For Better Quality

1. **Use a 7B model** (e.g. `qwen2.5-coder:7b-instruct-q4_K_M`) or a cloud provider: better understanding of complex requests
2. **Be explicit:** Include all parameters in your request
3. **Use proper terminology:** "docking box center" vs "center point"

---

## Examples Gallery

> The CLI examples below assume an LLM is configured, e.g. `LLM_PROVIDER=ollama`
> and `LLM_MODEL=gemma3:4b` in `.env`, or `--llm-provider ollama --llm-model
> gemma3:4b` on the command line. With the default (`none`), natural-language
> commands and `--list-models` print a setup message and exit 1.

### Example 1: Quick Screening

```bash
python nlp_orchestrator.py "Download ATP and 6lu7, prepare them, dock with center 10,20,30 and box 20,20,20"
```

**Output:** Default PSO search, a few seconds per ligand (2.5 s for ATP/6lu7, measured in [MOLDINA_DOCKING.md](MOLDINA_DOCKING.md))

### Example 2: Standard Workflow

```bash
python nlp_orchestrator.py "Download ligands ATP, HEM, NAD and protein 6lu7, prepare at pH 7.4, dock with center 10,20,30 and box size 25,30,35 with population 1000"
```

**Output:** Three ligands with a larger PSO population, still seconds each. To dock
them side by side, tick **Parallel ligand docking** in the GUI (see
[BATCH_DOCKING.md](BATCH_DOCKING.md))

### Example 3: High-Quality Publication

```bash
python nlp_orchestrator.py "Download 6lu7 and ATP, prepare with optimization, dock with vina, center 10,20,30 and box 25,30,35, exhaustiveness 16 and 4 CPUs"
```

**Output:** Classic Vina search: about 1.8 min (106 s) per ligand at exhaustiveness 8
with 1 CPU, scaling with exhaustiveness and dropping with CPUs (measured in
[MOLDINA_DOCKING.md](MOLDINA_DOCKING.md))

---

## Advanced Configuration

### Custom Ollama Settings

Edit `docker-compose.yml`:

```yaml
ollama:
  environment:
    - OLLAMA_HOST=0.0.0.0
    - OLLAMA_KEEP_ALIVE=24h  # Keep model loaded
    - OLLAMA_NUM_PARALLEL=2  # Parallel requests
    - OLLAMA_MAX_LOADED_MODELS=2
```

### Custom Output Directory

```bash
python nlp_orchestrator.py --output-dir /path/to/results "..."
```

### Logging Configuration

```bash
# Debug mode (with an LLM configured, or pass --llm-provider/--llm-model)
python nlp_orchestrator.py --debug "..."
```

`--debug` is the only switch; no environment variable sets the log level.

---

## Testing

### Run Tests

```bash
# All tests
python -m pytest tests/test_llm_orchestrator.py -v

# Adapter and provider wiring tests
python -m pytest tests/test_llm_adapters.py -v

# Specific test
python -m pytest tests/test_llm_orchestrator.py::TestLLMArchitecture::test_parse_workflow_with_llm -v

# With coverage
python -m pytest tests/test_llm_orchestrator.py --cov=services.llm_orchestrator
```

### Manual Testing

```bash
# Check health
python nlp_orchestrator.py --check-health

# List models
python nlp_orchestrator.py --llm-provider ollama --list-models

# Test parsing (without execution): answer "n" at "Execute this workflow? [Y/n]"
python nlp_orchestrator.py --llm-provider ollama --llm-model gemma3:4b --debug "Download 6lu7"
```

---

## Roadmap

### Implemented

- [x] Local ligand/protein files, not just RCSB (`--protein-file`, `--ligand-files`, `--ligand-folder` — see [Local File Input](#local-file-input))
- [x] Web UI (NiceGUI, `ui_nice/` — see [GUI_GUIDE.md](GUI_GUIDE.md))
- [x] Result comparison (`compare_jobs()` / `nlp_orchestrator.py compare` — see [STATE_PERSISTENCE_STRATEGY.md](STATE_PERSISTENCE_STRATEGY.md#job-comparison))
- [x] More LLM backends (OpenAI, Anthropic, MetaCentrum, any OpenAI-compatible server — see [Supported LLM Providers](#supported-llm-providers))
- [x] Workflow history (revision history / `undo` in interactive mode — see [Revision history and undo](#revision-history-and-undo))
- [x] Multi-intent command sequencing in one input line (see [Multi-intent command sequencing](#multi-intent-command-sequencing))

### Planned Features

- [ ] Batch workflow execution across multiple independent jobs (as opposed to the existing single-job [batch docking from a folder](BATCH_DOCKING.md))
- [ ] Workflow templates
- [ ] Parameter suggestions based on protein structure

---

## FAQ

**Q: Do I need an internet connection?**  
A: For RCSB structure downloads, and for the LLM: a local Ollama needs it only to download a model, while a cloud provider (OpenAI, Anthropic, MetaCentrum) sends your commands over the network. No LLM is configured by default.

**Q: Can I use a different LLM?**  
A: Yes, in two ways: switch Ollama models via `--llm-model` without rebuild, or switch providers entirely — Ollama, OpenAI, Anthropic, MetaCentrum, and any OpenAI-compatible server (LM Studio, vLLM, Groq, ...) all ship as built-in adapters. See [Supported LLM Providers](#supported-llm-providers).

**Q: How accurate is the parameter parsing?**  
A: Very good for clear, explicit commands. If ambiguous, the system will prompt for clarification.

**Q: Can I run this without a GPU?**  
A: Yes. The Ollama container already runs on the CPU (its GPU block in docker-compose.yml is commented out); docking itself never uses a GPU.

**Q: What if the LLM makes a mistake?**  
A: The workflow parser validates all parameters. Invalid values are caught before execution.

**Q: Can I modify the workflow after parsing?**  
A: Yes, in interactive mode you can provide missing parameters. For programmatic use, modify the workflow dict before execution.

---

## Supported LLM Providers

The platform works with any of the providers below — no code changes required. Set the
provider in the GUI's Settings, in your `.env` file (copy `.env.example`; read by Docker
Compose for `ui` and `script-runner`), as exported variables for a run on the host, or via
CLI flags.

All providers share the same generic `LLM_PROVIDER`/`LLM_MODEL`/`LLM_API_KEY`/
`LLM_BASE_URL` environment variables rather than vendor-prefixed ones (e.g. there's no
separate `OPENAI_API_KEY` and `METACENTRUM_API_KEY`) — only one provider is active at a
time, selected via `LLM_PROVIDER`, so its variables are simply reused for whichever
provider you pick.

### None (default)

`LLM_PROVIDER=none`: no LLM. The GUI's forms, **Run Docking** and chat
commands (`run`, `use vina`, `history`, `save results as <name>`) work;
free text in the GUI chat gets a reply saying how to set an LLM up, and the
CLI's natural-language commands print the same advice and exit.

### Ollama (local, private, free; opt-in)

Runs entirely on your machine. Start the container with
`docker compose --profile local-llm up -d ollama`, or install the Ollama app
on the host (the GUI and the `script-runner` CLI reach it at
`http://host.docker.internal:11434`). Supports DeepSeek, LLaMA, Mistral, Qwen, Phi, and hundreds
of other models — just change the model name.

```bash
LLM_PROVIDER=ollama
# The bundled container; the compose default, so this line can be left out.
LLM_ENDPOINT=http://ollama:11434
LLM_MODEL=gemma3:4b
```

CLI: `--llm-provider ollama --llm-endpoint http://localhost:11434 --llm-model <model>`
(`localhost` for a CLI run on the host; inside `script-runner` the default
`http://ollama:11434` applies). With a provider but no model, the CLI's
commands and `--interactive` say so and exit, and the GUI's **Apply**
refuses it.

### OpenAI

Cloud provider. Requires an API key. `gpt-4o-mini` is recommended for cost efficiency.

```bash
LLM_PROVIDER=openai
LLM_API_KEY=sk-...
LLM_MODEL=gpt-4o-mini
```

CLI: `--llm-provider openai --llm-model gpt-4o-mini`, with the key in `LLM_API_KEY`

### Anthropic

Cloud provider. Requires an API key.

```bash
LLM_PROVIDER=anthropic
LLM_API_KEY=sk-ant-...
LLM_MODEL=claude-haiku-4-5-20251001
```

CLI: `--llm-provider anthropic --llm-model claude-haiku-4-5-20251001`, with the key in `LLM_API_KEY`

### MetaCentrum (e-INFRA CZ hosted LLM gateway)

Academic/research cloud provider hosted by e-INFRA CZ. Requires an e-INFRA CZ bearer
token. Its gateway speaks the same OpenAI chat-completions API as the adapters above, so
`MetaCentrumAdapter` is a thin subclass of `OpenAICompatibleAdapter` with a built-in
default base URL and a longer default timeout.

```bash
LLM_PROVIDER=metacentrum
LLM_API_KEY=<your e-infra CZ bearer token>
LLM_MODEL=<verify via GET https://llm.ai.e-infra.cz/v1/models>
# LLM_BASE_URL=https://llm.ai.e-infra.cz/v1   # only needed to override the default
```

CLI: `--llm-provider metacentrum --llm-model <model>`, with the token in `LLM_API_KEY`

**Before using a model name from documentation or a colleague, verify it actually exists**
on the gateway: `curl -H "Authorization: Bearer <token>" https://llm.ai.e-infra.cz/v1/models`.
A model name that looks right in docs is not guaranteed to be deployed.

**Known caveat:** MetaCentrum's non-streaming endpoint has a hard, non-overridable
~30-minute server-side timeout. This project only sends short parameter-extraction
prompts, so a configurable client-side timeout (`MetaCentrumAdapter`'s `timeout` param,
default 300s) is used instead of implementing SSE streaming. If a future caller needs
long-form generation against MetaCentrum, either raise `timeout` further or add a
streaming code path — non-streaming calls that run past 30 minutes will otherwise be
killed by the server regardless of client-side settings.

### OpenAI-compatible (LM Studio, vLLM, Groq, Together AI, etc.)

Any server exposing `POST /chat/completions` and `GET /models` in the OpenAI format.

```bash
# LM Studio (local):
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=http://localhost:1234/v1
LLM_API_KEY=lm-studio        # placeholder — required to be non-empty by some servers
LLM_MODEL=local-model

# Groq cloud:
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=gsk_...
LLM_MODEL=llama3-8b-8192
```

CLI: `--llm-provider openai_compatible --llm-base-url <url> --llm-model <model>`, with the key in `LLM_API_KEY`

### Privacy summary

| Provider | Data stays local? | Cost |
|---|---|---|
| Ollama | Yes | Free |
| OpenAI-compatible (local) | Yes | Free |
| OpenAI | No | Per token |
| Anthropic | No | Per token |
| MetaCentrum (e-INFRA CZ) | No | Academic account — verify your allocation's terms; not necessarily per-token billed |
| Groq / Together AI | No | Free tier / per token |

---

## References

- **Ollama:** https://ollama.com/
- **Model Context Protocol (MCP):** Used for service communication
- **Docking Parameters Guide:** See `docs/DOCKING_PARAMETERS.md`
