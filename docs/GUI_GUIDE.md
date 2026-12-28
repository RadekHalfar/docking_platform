# GUI Guide

The web GUI (`ui_nice/`, built with NiceGUI) is a browser front-end for the
docking platform, served at http://localhost:3000 by the `ui` service in
`docker-compose.yml`. The page has:

- a **header** with the **Settings** gear and a button that shows or hides
  the chat;
- a **chat drawer** on the right, for chat commands and LLM requests;
- three tabs: **Setup** (the parameter form on the left, the 3D box picker
  on the right, with a draggable divider), **Results** (the viewed
  session's results, and Compare Jobs) and **Jobs** (the active
  session's revision history, and every session on disk).

The Setup tab takes its inputs as **RCSB IDs**, **Local Files** (a protein
`.pdb`, `.cif` or `.mmcif`, plus `.sdf`/`.mol`/`.mol2`/`.pdbqt` ligands),
**Batch Processing** (a PDB ID with a drop of many ligand files) or **Mixed**
(a PDB ID or an uploaded protein, with ligand IDs and uploaded ligands
together). The input mode decides what is docked: a run uses only the
sources the selected mode shows, and the "Current parameters" summary shows
exactly those. Uploads are kept when you switch modes, so switching back to
Local Files finds them again. In Mixed, a protein upload clears the Protein
ID field; a Protein ID typed next to an upload is refused until one is
cleared. A ligand ID given twice is refused in every mode unless **Dock all
ligands together in one box (co-dock)** is ticked. A chat message that names a source the current mode does not show
(e.g. "dock 6lu7" in Local Files) switches the mode, and the reply says so.
A cleared or invalid Docking Box, pH or Exhaustiveness field is refused,
naming the field, instead of keeping its earlier value.

Loading a session that has no saved parameters (e.g. a box-picker receptor
preparation) or whose sources no input mode can show shows its results
**view only**: no session is active afterwards, and **Run Docking** starts
a new one with the form as it is. Uploaded files are each
saved in a folder of their own under `orchestrator_output/uploads/`, so uploading another file with the same
name, from another browser tab, never changes the file an earlier session
docked. One drop takes at most 1000 files of at most 100 MiB each; a larger drop is
refused whole, naming the limit (`ui/core/upload_limits.json`). Each drop of ligand files adds to the list ("N ligand file(s)
ready"); **Clear** empties it. A multi-molecule `.sdf` counts as one file
there and is split into one ligand per molecule when the run prepares the
ligands. A `.pdbqt` is taken as already prepared and docked as-is (see
[LIGAND_PREPARATION.md](LIGAND_PREPARATION.md#already-prepared-pdbqt-ligands)).
A dropped file named like one already in the list replaces it
(the chat says so): two files with one name would fail the run.

Whenever a session is active, the chat drawer shows a small **Session:
name (`job_id`)** line above the "Chat" title, so it stays clear which
session you're currently in — this disappears once you click **New
Session**/**Reset** or before you've started a first session.

## Prerequisites

- Docker Desktop
- The platform stack running: `docker compose up -d`
- Optional: an LLM, for free-text chat. None is configured by default; the
  forms, **Run Docking** and chat commands such as `run` work without one.
  Pick a cloud provider or a local Ollama in Settings (see below).

## Persistent Settings

The **Settings** dialog (the gear in the header) lets you change the LLM
provider, model, endpoint, and API key without editing `.env` or
restarting the container.

- **LLM Provider**: `None (forms only)` (the default), `Ollama (local)`,
  `OpenAI`, `Anthropic`, `MetaCentrum (e-INFRA CZ)`, or `Other local server`
  (any OpenAI-compatible endpoint — LM Studio, vLLM, Jan, llama.cpp, Groq,
  Together AI). With `None`, free text in the chat gets a reply saying how
  to set one up; commands still work.
- **Ollama (local)** needs Ollama running. It's opt-in: start the bundled
  container with `docker compose --profile local-llm up -d ollama`, or point
  the endpoint at an Ollama app on the host
  (`http://host.docker.internal:11434`).
- **Ollama status** (Ollama only): the dialog looks for a running Ollama and
  says where it found it ("Ollama found at …"). While the endpoint is still a
  default one it tries, in order, the `local-llm` container
  (`http://ollama:11434`), the Ollama app on the host
  (`http://host.docker.internal:11434`) and `http://localhost:11434`, and
  takes the first that answers (saved by **Apply settings**). An endpoint you
  typed yourself is only ever asked itself. If nothing answers, the dialog
  shows how to start one — the `docker compose --profile local-llm up -d
  ollama` command (about 4.8 GB image, CPU only), or a link to install the
  Ollama app (uses the GPU / Apple Metal) — and a **Re-check** button.
- **Model**: for `Ollama (local)`, this is a dropdown populated live from the
  Ollama server's `/api/tags` (i.e. whatever has been downloaded), so you
  don't need to remember exact tag names. It is a free-text field if Ollama
  can't be reached or has no models yet. For every other provider it's a
  plain text field (e.g. `gpt-4o-mini`, `claude-haiku-4-5-20251001`). Type
  the provider's model ID, not its display name (`gpt-4o-mini`, not "GPT-4o
  mini"). The name isn't checked when you apply it: a wrong one shows in the
  chat's next reply, which quotes the provider's reason.
  Every provider except None needs one: **Apply settings** says "Pick or
  type a model for …" and changes nothing until it is set.
- **Download a model** (Ollama only, once one is found): offers the
  recommended models not yet downloaded, with their sizes (`gemma3:4b`,
  3.3 GB; `qwen2.5-coder:7b-instruct-q4_K_M`, 4.7 GB); any other Ollama
  library name can be typed in. **Press Enter after typing a name, then
  Download** — without Enter the typed name isn't taken and **Download**
  does nothing (known issue); a model
  picked from the list needs no Enter. **Download** shows a progress bar and a
  **Cancel** button (Ollama keeps what it has, so downloading again
  resumes). **Apply settings** is disabled until the download ends; closing
  the dialog doesn't stop it, closing the browser tab does. One download runs at a time per GUI. When it
  finishes the new model is selected — press **Apply settings** to use it.
- **Endpoint URL** (Ollama only): tucked under an **Advanced** expander,
  collapsed by default, since `http://ollama:11434` (the `local-llm`
  container) is the usual one. Change it to use an Ollama app on the host
  (`http://host.docker.internal:11434`) or one on a separate GPU
  workstation on your network.
- **Endpoint URL** / **Base URL** (Other local server): always visible, since
  there's no sensible default — these fields *are* how you tell the platform
  where your custom server lives (LM Studio, vLLM, etc.).
- **API Key**: shown only for providers that need one (OpenAI, Anthropic,
  MetaCentrum, Other local server). By default it is kept for the current
  session only. Tick **Remember API key on this computer** to save it in the
  settings file, so it survives a refresh and a restart (and wins over
  `LLM_API_KEY` from `.env`). It is stored **in plain text**, in a file
  readable only by the GUI's own user (mode 0600) — see
  [DOCKER_DEPLOYMENT.md](DOCKER_DEPLOYMENT.md#security-model-single-machine-deployment-only). Unticking it
  and applying removes the key from the file, and so does applying a
  provider that takes no key (Ollama, None).
  The key never goes to the browser. The field always opens empty, and a label
  above it reads **API key: configured** or **not configured**, adding "(from
  the LLM_API_KEY environment variable)" when `.env` supplies it. Apply with
  the field empty keeps the current key; a typed key replaces it; tick
  **Forget the stored key** and apply to drop the remembered one (the key from
  `LLM_API_KEY`, if set, is used again).
- The dialog notes that the provider, model and remembered key apply to every
  browser that opens the GUI: the settings file is one for the whole install.

Each time the dialog opens it shows the current session's settings and looks
for Ollama afresh, and again when you change the Ollama endpoint (press
Enter or leave the field) or press **Re-check**.

With no LLM set up (`None (forms only)`, the default), the chat drawer shows
a **Set up an LLM to chat** button that opens this dialog.

Click **Apply settings** to rebuild the LLM client and persist
provider/model/endpoint (and the API key, if remembered) to the settings
file. In Docker that is `/workspace/ui_settings/.docking_platform_settings.json`
(`DOCKING_PLATFORM_SETTINGS_FILE` in `docker-compose.yml`), which is
`./ui_settings/.docking_platform_settings.json` on the host, so it survives both a browser refresh — which
resets the page's in-memory session — and a container restart). The client
is built before anything is saved, so settings the client rejects are
neither saved nor used, and the error is shown in the dialog. Settings are
per browser tab; the file on disk is shared, so a newly opened tab starts
from the last ones applied.

To reset to the values from `.env` / `docker-compose.yml`, delete
`ui_settings/.docking_platform_settings.json` and refresh the page.

## Chat: Describing Your Workflow

Type a request into the chat box (e.g. "Download 6lu7 and dock ATP with
center 10 20 30 box 25 30 35") and the LLM extracts protein/ligand/box
parameters into the Setup form, telling you what's still missing if
anything is. **A request only fills in the form.** Once nothing is
missing, the reply ends with "Say **run** or click **Run Docking** to
start".

To start docking from the chat, send a short run command as the whole
message: `run`, `run docking`, `start docking`, `dock`, `redock`, `go ahead`
(no LLM call). It does exactly what **Run Docking** does:
- with no active session, the run starts at once;
- in an active session, the redock plan opens in the **Confirm redock**
  dialog, and the chat says so;
- a refusal is the chat's reply: missing parameters, a run already going
  ("A session is running — Stop it before docking again."), or nothing
  changed to redock;
- a run that cannot start (its thread or an I/O step fails) replies "Could
  not start the run — see the log for details.", leaves the session as it
  was before the click, and removes the new session's folder.

A message that names anything else ("dock ATP into 6lu7", "run 6lu7") is a
request, so it only fills the form. The CLI, by contrast, asks to run
straight away.

Follow-up messages in the same chat build on what's already been
collected rather than starting over — e.g. after the message above,
"also add HEM" adds `HEM` to the existing ligand list
(`["ATP", "HEM"]`) and keeps the protein/center/box you already gave,
instead of forgetting them. Phrasing like "change ligand to HEM" replaces
the list instead of adding to it, and "remove ATP" removes one. Naming one
ligand twice is refused, and a source that contradicts an earlier one (a
Protein ID after a protein upload, say) replaces it. This follow-up parsing only kicks in once something has already
been extracted in the current chat — the very first message in a chat is
always parsed as a complete, standalone request.

**Ligands are component IDs** (`ATP`, `HEM`, `AIN` for aspirin). The GUI
can't search for a ligand by name: `search adenosine` isn't a GUI chat
command (it goes to the LLM like any other request), and a name that
reaches the form is downloaded as if it were an ID, so it fails and is left
out of the run. The CLI can search, list the matching IDs and let you pick
one; see
[LLM_ORCHESTRATION.md](LLM_ORCHESTRATION.md#search-a-ligand-by-name).

While a session runs, its step-by-step log streams into a **Run log**
expander under the chat, not into the chat messages themselves, so a
message you send mid-run stays as you typed it. The chat input is disabled
while the LLM reads a message ("Parsing with LLM..."). If you Load a
session, restore a revision, click **Run Docking** or start a **New
Session** before it answers, the answer is not applied: it says the
session changed and asks you to send the message again.

### Auto-Filling the Docking Box from the Protein

Once a protein has been loaded (via **Run Docking**, or the box picker's
**Load receptor for box picking** button — see below), two chat commands
compute the docking box directly from that protein's own structure instead
of you typing or picking coordinates:

- **"set up box center as protein center"** (or "use protein center",
  "center the box on the protein") sets `center` to the midpoint of the
  protein's bounding box.
- **"look across all protein"** (or "cover the whole protein", "whole
  protein box") sets `box_size` to the protein's bounding box extent per
  axis, **+10%** margin, so the box fully covers the structure. This is
  effectively blind docking — a large box searches the whole protein
  instead of one focused site, which is slower and less targeted than a
  hand-picked box around a known binding site (see
  [DOCKING_PARAMETERS.md](DOCKING_PARAMETERS.md#determining-docking-box-parameters)).

Both commands write straight into the same **Docking Box** manual fields
every other box-setting path uses (typed values, the visual picker), so
**Run Docking** needs no separate step afterward, and a value can still be
fine-tuned by hand or overwritten by a later command. If no protein is
prepared yet but the form names one, the GUI fetches and prepares it first
("fetching and preparing it now") and applies the command once it is ready;
with no protein at all, the assistant asks you to give one rather than
guessing — this codebase never invents `center`/`box_size` values. These
two commands are recognized directly by pattern matching, not sent to the
LLM (which has no access to the protein's coordinates and must never guess
them either).

## Naming a Session

The Setup form has an optional **Session name** field, just above the
**Run Docking** button (60 characters max). It's a free-text label purely
for your own reference — it doesn't need to be unique, and it never
replaces the system-generated job ID, which remains the actual unique
identifier on disk and everywhere else in the app. Leave it blank and the
session just shows up under its job ID.

## Choosing the Docking Algorithm

The **Advanced** expander under the Docking Box starts with a **Docking
algorithm** selector:

- **Moldina (PSO)** (default) — Particle Swarm Optimization. Fast (seconds per
  ligand), always 1 CPU per ligand, and ignores **Exhaustiveness**.
- **Vina (Monte Carlo)** — AutoDock Vina's own search in the same binary.
  Much slower per ligand (about 1.8 minutes, 106 s, for 6lu7/ATP at the defaults),
  but its search is more thorough. A **CPUs per ligand** field appears (whole
  numbers from 1 up), and both it and Exhaustiveness change how long each
  ligand takes.

The chat commands "use vina", "switch to PSO" and "set algorithm to vina" move
the selector too, without an LLM call (see
[LLM_ORCHESTRATION.md](LLM_ORCHESTRATION.md)). "dock with vina" (or "redock
using moldina") also switches, then runs as a `run` command does. A chat message changes only
the fields it names: one that doesn't name an algorithm, CPUs per ligand,
Exhaustiveness or pH leaves your values in those fields alone.

**Dock all ligands together in one box (co-dock)** (clear by default) docks
every ligand of the run in one Moldina call, in the same Docking box; repeat a
ligand ID for each copy ("ATP, ATP"). The run reports one affinity for the
assembly, labelled e.g. "ATP ×2, co-docked" in Results, and the Comparison warns
when it meets per-ligand affinities. It is refused beside a ligand folder, and
ignores parallel workers. A chat request such as "dock two ATP" ticks it. See
[MOLDINA_DOCKING.md § Co-docking](MOLDINA_DOCKING.md#co-docking-co_dock).

**Max parallel workers** (enabled with **Parallel ligand docking**) goes up
to the docking service's CPU limit divided by CPUs per ligand, so workers ×
CPUs never oversubscribe it. Switching algorithm resets it to that
algorithm's benchmarked best
([BATCH_DOCKING.md](BATCH_DOCKING.md#benchmark-baseline-2026-10-05)); the
caption under it says which. Loading a session keeps the worker count it was
saved with.

The **Current parameters** summary shows the selected algorithm, the Results
tab says which one produced a session's results ("Docked with …"), and the
Compare Jobs table has an **Algorithm** row. A session saved without
an algorithm setting reads as Moldina (PSO), the default it ran with. Switching
algorithm in an active session and clicking **Run Docking** redocks only
docking and visualization.

## Redocking After a Parameter Change

The GUI keeps a continuing **session** for the job you just ran, the same way
the CLI's `--interactive` mode does: each browser tab's state holds one
`InteractiveSession` bound to that job's `WorkflowStateManager`, so editing
parameters and clicking **Run Docking** again doesn't start a brand-new,
unrelated session — it redocks the same one.

- **First click** (no active session yet): a new job ID is generated and all
  five steps run.
- **Later clicks**, with a session already active: the form's current
  parameters are diffed against the last-saved checkpoint. If nothing
  changed, you're told there's nothing to redock. If something did, only the
  steps that actually depend on the changed parameter(s) are planned for
  re-execution (e.g. changing the docking box only reruns **Run docking**
  and **Generate visualization** — protein/ligand preparation is skipped).
  A **Confirm redock** dialog lists the rerun plan — nothing runs until you
  click **Confirm redock**, mirroring the CLI's `[Y/n]` prompt before a
  partial rerun; **Cancel** closes it.
- **Run Docking** is off while this tab's session is running (its tooltip
  says why): a redock confirmed mid-run would replace the running job and
  leave it running unseen.
- If a required parameter for one of the planned steps is missing (e.g. you
  cleared the docking box), redocking is blocked with an error naming exactly
  which parameter and step need it, instead of silently failing partway
  through.
- `job.log` and `workflow_results.json` for that session accumulate across
  every redock — the Results tab and downloads always reflect the full
  history, not just the most recent partial run.
- Clicking **Run Docking** checkpoints the new parameters straight away,
  before you confirm. If you then **Cancel** (or the run is stopped or
  fails), the session remembers that those parameters were never run to
  completion, and the next **Run Docking** offers the same plan again
  instead of reporting "nothing to redock". The memory itself only lasts
  while the tab is open, but **Load** restores it from the session's
  run record on disk: the next **Run Docking** plans the steps affected by
  whatever differs from the last completed run. For a session without a run
  record whose latest parameters never ran, it plans every step.
- If the last run was **stopped** or failed part-way, the steps it never
  reached are planned again on the next **Run Docking** — with the same
  parameters or changed ones. The same goes for the steps of a run that was
  interrupted (e.g. the GUI container was restarted).

## Revision History and Undo

Every parameter checkpoint (first run, each redock, each restore) is a
numbered **revision** of the session. While a session is active, the
**Revision history** panel at the top of the **Jobs** tab (under
**Active session**) shows them as a table (revision, time, event, details),
with a caption naming the revision the parameters are currently at.

To go back to earlier parameters, pick a revision in the panel's
**Revision** dropdown and click **Restore revision**. The dropdown lists only
revisions that have parameters. Restoring:

- fills the form with that revision's parameters (the box picker's viewer
  shows the restored box),
  replacing everything, including fields the revision didn't set;
- is recorded as a new `undo_restore` revision, so it is in `job.log` and
  can itself be undone;
- discards any **Save Job** draft and any staged redock plan;
- does **not** change the Results tab, which still shows the last run.
  Click **Run Docking** afterwards. The plan reruns the steps affected by
  what differs from the last run. If the results already come from the restored
  parameters, the reply says there is nothing to rerun and you can save them.
  In a session without a run record, every step is rerun.

**Restore revision** is disabled while the session is running: the running
job re-reads the latest parameters before each step, so a restore would
change it mid-run. It is also off while results are being saved or a
session deleted.

The same commands work in chat, without an LLM call: `show history` (or
`history`) posts the table, and `undo 3` (or `undo rev 3`) restores
revision 3. The number has to follow `undo` directly: a bare `undo`, or a
sentence like "undo the box change and set exhaustiveness to 16", asks which
revision instead of guessing. Like the dropdown, chat only restores
revisions marked `[params]` in the table.

## Saving Results Bundles

To keep a copy of a run's results under a name of your own, before a redock
replaces them, open **Save results as…** on the Results tab. It sits right
below the 3D viewer and its grids, above **Job Log**.
It appears only when you view the **active** session's completed results.
Enter a **Bundle name**, choose what to **Include** (docking + visualization,
docking results only, or visualization only) and click **Save results
bundle**. The bundle is written to

```
orchestrator_output/job_<id>/saved_results/<name>/
  metadata.json        ← name, scope, revision, timestamp, parameters, the `seed`
                         the dock ran with (when the run recorded one), and
                         the receptor and ligand
                         preparation that produced the affinities
                         (`preparation_version`, `preparation`)
  docking_results/     ← docking or all
  visualization/       ← visualization or all
  docking_box.json     ← the box from the session's parameters
```

This is the same layout the CLI's `save results as <name>` writes. The chat
replies with the bundle's path and contents. The Results tab's **Other
Files** downloads don't list bundle files, since they are copies of files
already listed there.

The button is disabled, with the reason shown under it, while:

- the session is running, here or in another tab or the CLI, or its last run
  was interrupted (click **Run Docking** again);
- parameters changed since the last completed run (after a redock plan you
  cancelled, a stopped or failed run, or **Restore revision**). The saved
  results would not match the session's parameters. Click **Run Docking**
  first, or restore the revision the results came from. This is read from
  the session's folder on disk, so it still applies after you
  **Load** the session again or reload the page;
- the session's last run did not complete.

If the name already exists, choose **Overwrite**, which replaces the whole
bundle (the new copy is written first and swapped in, so a failed overwrite,
e.g. a full disk, keeps the old bundle), or **Save as `<name>_HHMMSS`** to keep both. **Cancel** dismisses
the choice.

Bundle names start with a letter or digit and contain only letters, digits,
`.`, `-` and `_`, up to 64 characters. A few names are reserved, such as
`checkpoints` and `visualization`.

In chat, without an LLM call: `save results as trial_a`, `save docking as
trial_a` or `save visualization as trial_a`. If the name exists, the chat
points you to the same Overwrite / Save as buttons.

Copying a session's results can take a while (half a minute for a large
session on a Docker Desktop bind mount), so it runs in the background, from
the panel, the conflict buttons or the chat: the chat shows "Saving
results...", and the chat input, **Run Docking**, **New Job** and
**Reset** are off until the reply comes, while other browser tabs keep
working.

Not to be confused with **Save Job** (next section), which saves the
form's *parameters* as a draft, not results.

## Saving Parameters Without Docking

Editing a parameter (e.g. the docking box size) does **not** persist to
disk by itself — it only lives in the form until you either click **Run
Docking** (which checkpoints it as part of starting or redocking) or
click **Save Job**, next to **Run Docking**. **Save Job** writes
your current form values to disk as a draft without running or
redocking anything, so they survive switching to a different session
(**Load**) and back. It's disabled when there's no active session to
save into, and reports "No parameter changes to save" if the form matches
the session's last checkpoint. In that case it also removes any draft saved
earlier, so setting a field back and clicking **Save Job** really undoes
the saved edit (otherwise **Load** would bring the draft back).

If you edit a parameter and switch sessions **without** clicking **Save
Session** first, that edit is lost — it's an explicit, not automatic, save.

## Starting Fresh: New Job vs. Reset

Once a session is active, the button row next to **Run Docking** offers two
different ways to move on, each preserving something different:

- **New Job** — detaches from the current session (job ID, chat, the
  active `WorkflowStateManager`) but keeps your entered parameters and LLM
  settings, so you can immediately start a related but independent docking
  run without retyping the form. Disabled when there's no active session to
  detach from, and while this browser tab has a session actively running —
  detaching from a still-running session would leave it running in the
  background with no way to see it finish or stop it.
- **Reset** — clears everything in the form, including entered parameters
  (only your LLM provider settings survive). Use this when you want a
  genuinely blank slate. Disabled while this browser tab has a session
  actively running, for the same reason as New Job above.

Both are also off while results are being saved or a session deleted.

## Job History

The **Jobs** tab lists every completed session (one whose
`workflow_results.json` has `"status": "completed"`) under **Session
History**, newest first — all of them, not only the newest few. If you
gave the session a name, that name is shown in bold ahead of the job ID;
otherwise the row falls back to the job ID, protein ID, and ligand count
only. The lists reflect sessions run from the GUI or the CLI
(`nlp_orchestrator.py`). Each row has:

- A **checkbox** — select 2+ sessions to compare (see below).
- A **Load** button — opens the **Results** tab with that session's results
  *and* resumes it as the active interactive session, so you can
  immediately continue redocking it (with a changed parameter, say) instead
  of only viewing it read-only. This also means a browser refresh followed
  by **Load** picks a session back up exactly where you left off, rather
  than starting a new one on the next "Run Docking". It also restores that
  session's parameters into the **Current parameters** summary and the
  Setup form (preferring anything saved via **Save Job** over the last
  checkpoint, if the two differ), and the session indicator above the chat
  updates to it. A session whose Revision history cannot be read (a corrupt
  or missing `workflow_manifest.json`) is not loaded: the tab shows "Could not
  load <job id>: …" and stays on the current session (see
  [STATE_PERSISTENCE_STRATEGY.md](STATE_PERSISTENCE_STRATEGY.md)). Every **Load** button is disabled while this browser tab
  has a session actively running — switching sessions mid-run would leave
  the running one orphaned in the background, same as New Job/Reset
  above.
- A **Rename** button — opens an inline text field to change the session's
  name after the fact (e.g. once you know which run turned out to matter).
  Click **Save** to write the new name straight into that session's
  `workflow_results.json`, or **Cancel** to leave it unchanged. The new name
  shows in its row at once.
- A **Delete** button — asks in a dialog ("Delete session … and all its
  files? This cannot be undone.") with **Confirm delete** / **Cancel**;
  confirming permanently removes the session's entire output directory, in
  the background (the chat input shows "Deleting session..." meanwhile).
  Disabled if this browser tab is currently running a redock of that same
  session — use **Stop** (see below) first. This only detects the current
  tab's own in-progress run; it cannot see another browser tab or the CLI
  acting on the same job ID.

While results are being saved (or a session deleted), Load, Delete, Rename
and Restore revision are off, as Run, New Job and Reset are: deleting
the session being copied, or loading another one, would leave the save
writing into, or reporting to, the wrong place.

**The lists are read from disk** when you open the tab, after your own
Rename / Delete, while the tab is open when a run finishes or another
session becomes active, and on **Refresh**. Reading them parses every
session's results file, which takes seconds with many sessions, so a chat
reply (Save Job, `undo`) re-reads only the revision history. A session
another tab or the CLI finished meanwhile shows up on the next read, so
click **Refresh** if you are waiting for one.

## Failed Jobs

A session that ended with `"status": "failed"` or `"cancelled"` (stopped via
the **Stop** button, see below) doesn't show up in Job History — it
appears instead in the Jobs tab's **Failed Jobs** list, with the
same Load/Rename/Delete controls, plus a short preview of the first
recorded error in place of the ligand count. This keeps a failed or
intentionally stopped run from silently disappearing while still keeping it
out of the "successful runs" list Job History and job comparison rely
on.

## Stopping a Running Session

While a session is running, the Setup tab shows a run card under the
buttons: "Session … is running...", a progress bar ("N / M ligands
docked"), the ligands being docked right now, and a **Stop** button. What
happens depends on the step that's running:

- **During docking**, the stop takes effect within about a second: no
  further ligands start, and any ligand being docked at that moment has
  its Moldina process killed (its result is lost). With hundreds of
  ligands queued, you don't wait for the rest of the batch.
- **During any other step** (download, ligand/protein preparation,
  visualization), that step's single service call finishes first — these
  are short — and no further step starts after it.

The session then settles as `"cancelled"` in `job.log` and
`workflow_results.json` (the chat shows "Session stopped."), and shows up
under **Failed Jobs** so it can be inspected, redocked, or deleted like
any other non-completed session. Ligands docked before the stop keep their
output files in `docking_results/`, but the session isn't treated as
docked: a later redock docks every ligand again. A stopped redock marks the
whole session cancelled the same way, so the Results tab doesn't show the
earlier run's results.

## Viewing a Session (Live or Historical)

The Results tab's **Job Viewer** shows either:

- the session you just started with **Run Docking** — while it runs, the tab
  says so and shows the Job Log as it grows (progress and **Stop** are
  on the Setup tab); the tab **opens by itself** when the run (or redock)
  finishes, completed or failed (a run you stopped leaves you on Setup); or
- a past session you clicked **Load** on in the Jobs tab — its results
  are read directly from `workflow_results.json` on disk, so this works for
  sessions from a previous browser session or run via the CLI, with no
  re-run needed.

If the session has a name, the status caption ("... is running", "...
completed", "Viewing session ...") shows it alongside the job ID, so it
stays clear which run you're looking at even after switching between
several loaded sessions.

Anything a Step delivered less of than it was asked for is listed under the
status caption, one warning per line, labelled with its Step: a ligand that
couldn't be downloaded (a mistyped ID, a timeout), a ligand the preparer
refused, a receptor prepared by the fallback writer and why, a ligand that
did not dock, a local file renamed because another input had its name. The
chat says the same when the run finishes ("Workflow completed with
warnings"). The other ligands are docked as usual. If no ligand could be
downloaded, the run fails with that list instead.

Once a session's results are showing, you get:

- An affinity bar chart (best binder first), in a fixed-height scrollable
  window so a long chart doesn't push the 3D viewer down the page.
- An in-browser **3Dmol.js** viewer (no desktop viewer needed — renders entirely
  client-side): the prepared receptor as cartoon, and each docked ligand as
  colored sticks (green = best affinity, red = worst). It keeps its camera,
  as in the box picker.
- Beside the viewer (drag the divider), a **Ligands** grid listing every
  docked ligand with its best affinity, number of poses and the pose shown.
  Click a ligand to list its poses below, then click a pose to show it in
  the viewer; the caption names the pose and its affinity.
- **Save results as…** (above), then a **Job Log** expander (running,
  completed, or failed/cancelled) — the last ~500 lines of `job.log`, the
  same human-readable narration the CLI's interactive session writes
  (start/step/finish lines, parameter diffs, full tracebacks on failure),
  plus a link to download the whole file. When a session has no
  visualization yet (still running, or failed before the `visualize` step),
  the log still appears.
- A **Docked Poses** download section: a single **Download format** picker
  (`pdbqt` / `pdb` / `sdf` / `mol2`, defaulting to `pdbqt` — Moldina's native
  output) applies to every ligand's download link, so you can grab the
  whole multi-pose file per ligand in whichever format your downstream tool
  expects. PDB/SDF/MOL2 are generated once per session (during the
  `visualize` step) via a Meeko PDBQT→RDKit round trip that restores
  proper bond orders, with an OpenBabel fallback if that fails for a
  particular ligand.
- An **Other Files** section below it for anything else in the session's
  directory (e.g. `workflow_results.json`).

**Downloads are links.** The browser fetches each file straight from the
`ui` service at `/files/<job_id>/<path>`, so no file is held in memory and
the page doesn't slow down with large sessions. The route serves only files
inside that session's folder: `saved_results/` bundles, other sessions,
uploads and anything outside are refused (404).

### Picking the Docking Box Visually

The right side of the Setup tab has a **Pick Docking Box Visually** control:
click **Load receptor for box picking** to run just enough of the workflow
to fetch and prepare the receptor (no ligands, no docking yet), then the
same 3Dmol.js viewer appears with:

- **X − / X + … Z − / Z +** buttons above the viewer — grow or shrink the
  box along one axis by 1 Å per click (never below 1 Å).
- Click any receptor atom to set the box **center** — a red marker and label
  show what you clicked, and a blue box outline shows the resulting
  search region. Residues inside the box are highlighted (orange cartoon
  plus thin side-chain sticks) so you can see exactly which part of the
  protein will be searched.
- Red/green/blue arrows from the box center, labeled **X**/**Y**/**Z**,
  show which box edge each Box size field controls.

The viewer always draws exactly what the **Docking Box** fields on the left
hold — those six fields are the only copy of the box. A click writes the
center into them, the − / + buttons write the size, and anything else that
sets the box (typing, a chat message with coordinates, a geometry command,
**Load**, **Restore revision**) moves the drawn box too. So a box that is
already set shows as soon as the receptor loads, and **Run Docking** needs
no separate step.

The viewer keeps your camera: rotate or zoom it, then click an atom, press
− / + or type in the Docking Box fields, and only the box redraws — the view
stays where you left it. The clicked atom's label stays while the box is
centred on that atom. A failed receptor load's error stays shown until the
next **Load receptor for box picking**.

While the Box size fields are empty (or hold something that isn't a
positive number), the viewer draws a placeholder of the default size, 25 × 30 × 35 Å
(the fields suggest it too), and says so under the viewer; a click or a − / + step
fills that size into all three fields (a step then changes its own axis, e.g. **X +**
gives 26 / 30 / 35),
so the box you saw is the box that gets docked.

Once a receptor is loaded here (or a job has already run
`prepare_protein`), the chat commands described in
[Auto-Filling the Docking Box from the Protein](#auto-filling-the-docking-box-from-the-protein)
are a faster alternative to clicking: "set up box center as protein
center" / "look across all protein" compute the same kind of values
without needing to click an atom or step the size.

A receptor loaded here belongs to one protein. It is discarded when you
start a **New Job** or a fresh job, and when a **Load** or **Restore
revision** switches to a different protein — so a geometry command never
computes from a protein that is no longer in play. Load the receptor again
for the new protein if you want to pick visually.

## Comparing Sessions

Tick two or more sessions in the Jobs tab's Job History and click
**Compare selected Jobs**: it opens **Results › Compare Jobs**, a
table with ligands as rows and sessions as columns — column headers use each
session's name when it has one, falling back to the job ID otherwise; cells
are the best binding affinity (kcal/mol) for that ligand in that session,
or "N/A" if the ligand wasn't docked in that session. An **Algorithm** row
under the headers names the docking algorithm each session used. The
strongest predicted binder per ligand (most negative kcal/mol) is
highlighted green — rendered as a plain HTML table so the highlight stays
readable in both light and dark theme. When two of the sessions share a
name, each column header gets its job ID in brackets, so they stay apart.

When the sessions were prepared differently -- a different receptor or ligand
preparation version, method, charges or pH, for any of their inputs -- a warning above the table names the side
that differs: their affinities are not comparable even though both are
kcal/mol. The CLI's `compare` command prints the same warning.

## Performance

### Tools

| What | Tool |
|---|---|
| Interaction latency: from a click (or Enter in a text field) until the page stops changing for 300 ms | [`benchmark_gui_latency.js`](../benchmark_gui_latency.js), a DevTools console snippet. By hand: paste it into the console (Chrome blocks the first paste into DevTools; type `allow pasting` and press Enter, then paste again), do the action 5+ times, letting the page settle in between, then run `__lat.summary("<label>")`. For chat commands, run `__lat.summary("<label>", "enter")` instead, so the click that focused the chat box is left out. The median is the figure to record. |
| GUI container CPU% and memory | [`benchmark_gui.py`](../benchmark_gui.py), `docker stats` on `mcp-ui`. Either for a fixed `--duration`, or with `--from-driver` between the driver's `SAMPLE-START` / `SAMPLE-STOP` lines. |
| Viewer re-render time and render count | `?perf` in `ui_nice/mol_viewer.js`: a full scene build logs `mode=box_picker` / `view`, a box-only redraw `mode=box`, a pose change `mode=ligands`. With the GUI opened as `http://localhost:3000/?perf`, each viewer render logs `[perf] render #N mode=… atoms=… render=…ms frame=…ms` to the console and collects it in `__viewerPerf`. Without `?perf`, nothing is recorded. `render` is the synchronous JS time to rebuild and draw the scene; `frame` runs until the next animation frame, so it includes the paint. |
| All of the above, scripted | [`benchmark_gui_browser.py`](../benchmark_gui_browser.py) drives the GUI in headless Chromium (Playwright). It injects the same latency snippet, performs the actions, counts the `[perf]` renders, and prints the sampling cues. |
| Latency without Quasar's animations | Set `__lat.ignore = [".q-ripple", ".q-tooltip"]` in the snippet (the driver does this). A sample still closes after 300 ms with no change at all, but `median_filtered_ms` ends at the last change outside those elements. Both medians are recorded. |

The scripted measurement is one pipeline, run from the repo root in Git
Bash, with the stack running:

```bash
MSYS_NO_PATHCONV=1 docker run --rm --network container:mcp-ui     -v "$(pwd -W):/repo:ro" -v "$(pwd -W)/docs/benchmarks:/out"     mcr.microsoft.com/playwright/python:v1.55.0-noble     sh -c "pip install -q playwright==1.55.0 && python -u /repo/benchmark_gui_browser.py            --out /out/<date>_gui_nicegui_browser.json --screenshot /out/<date>_gui_nicegui_final.png"   | python3 benchmark_gui.py --from-driver --container mcp-ui            --json-out docs/benchmarks/<date>_gui_nicegui_stats.json
```

The pipeline starts a real docking run on the live stack, so a new session
appears in Job History. It takes about 5 minutes. The Box X steps are
made in + / − pairs, so the box ends where it started.

### Reference session

- **Inputs:** a receptor (2,186 atoms) and the first 25 molecules of a
  295-ligand actives set, copied to the git-ignored `data/benchmark_gui/`
  as `receptor.pdb` and `actives_first25.sdf`.
- **Run settings:** Local Files, box center (19.354, 16.789, 29.19), size
  20 × 20 × 20 Å, default algorithm (Moldina PSO), default Parallel (off),
  so the 25 ligands dock one after another.
- **Machine state:** a laptop on mains power in normal (not power-saving)
  mode. Power-saving throttles the CPU and skews every number.
- **Phases** (the driver's order):
  - **setup**: inputs uploaded and the receptor loaded for box picking.
  - **running**: from Run Docking until the Stop button goes away.
  - **completed**: the finished session, first left idle for 60 s, then
    clicked.

### Results

Measured 2026-10-25 with `benchmark_gui_browser.py` (headless Chromium
1600 × 1000).
- **Session:** 25 of 25 docked, Moldina, 1 worker, about 123 s from Run to
  finish.
- **Raw data:** [`docs/benchmarks/2026-10-25_gui_nicegui_browser.json`](benchmarks/2026-10-25_gui_nicegui_browser.json)
  and [`docs/benchmarks/2026-10-25_gui_nicegui_stats.json`](benchmarks/2026-10-25_gui_nicegui_stats.json).
- **Latency:** median of 5 actions; Box X ± is 5 pairs, so 10 samples. The
  figure in brackets is the filtered median, which leaves out Quasar's
  ripple and tooltip (see Tools). The bracketed figures were re-measured
  2026-10-26 with the current snippet; the JSON files' `median_filtered_ms`
  values come from an earlier snippet that also dropped changes to an
  element merely *containing* a ripple, and read too low.

| Phase | Measurement | Value |
|---|---|---|
| setup | Box X ± latency, median (min–max) | 679 ms (621–689) [310 ms] |
| setup | Viewer renders per Box X ± click; median render | 1.0 (box only, camera kept); 117 ms |
| running | `show history` latency, median (min–max) | 62 ms (28–337) |
| running | GUI container CPU mean / peak | 1.2% / 6.8% (60 samples) |
| running | GUI container memory mean / peak | 183 MiB / 184 MiB |
| completed | GUI container CPU mean / peak, idle 60 s | 1.0% / 5.1% (29 samples) |
| completed | GUI container memory mean / peak, idle | 183 MiB / 184 MiB |
| completed | Viewer renders while idle | 1 (the Results viewer's first build, once) |
| completed | `show history` latency, median (min–max) | 77 ms (65–108) |
| completed | Load latency, median (min–max) | 1,287 ms (1,207–2,511) [1,260 ms] |
| completed | Box X ± latency, median (min–max) | 728 ms (685–771) [310 ms] |
| completed | Viewer renders per Box X ± click; median render | 1.0 (box only, camera kept); 146 ms |

What the numbers say:
- **A running job doesn't slow the page.** `show history` while a job runs
  takes 62 ms and the GUI container uses about 1% CPU: live progress is a
  1 s timer reading two small things, not a page redraw.
- **A finished session costs nothing extra.** Interactions on it are as
  fast as in setup; no results panel is redrawn on every click.
- **Box X ± is done in about 310 ms.** That covers the round trip, the
  fields and the box-only redraw (117–146 ms of JS; the camera is kept).
  The rest of the raw 679–728 ms is Quasar's click ripple (it ends about
  760 ms after the click) and the next button's tooltip (it appears about
  390 ms after the click): the snippet waits for 300 ms without DOM
  changes, and both keep changing the DOM after the app is done.
- **Load's work is done by about 0.4–0.6 s.** A Load also switches to the
  Results tab. A mutation timeline shows the session drawn and the viewer's
  canvas painted by 400–600 ms, then Quasar's tab-panel slide transition and
  scroll-area thumb until about 1.3 s. The ripple filter doesn't cover the
  transition, so the filtered median stays at 1.26 s. The first Load of a
  session also builds its viewer (one 381 ms render).
- **Memory is about 183 MiB**, flat between running and idle: NiceGUI's
  FastAPI/uvicorn process holds every page element server-side.
- **Not measured: a 295-ligand session.** A full 295-ligand run takes about
  11 minutes; the 25-ligand session exercises the same code paths.

## Code Structure (for developers)

The GUI's logic lives in framework-free `ui/core/`, and `ui_nice/` draws it:

- **`ui/core/`** — framework-free, no GUI framework import:
  - `state.py`: `GuiSession`, one browser client's state, never module-global.
  - `form.py`: form ↔ workflow parameters, the "Current parameters"
    summary, the worker-count bound, Protein/Ligand ID commits, New Job
    and Reset.
  - `uploads.py`: saving an uploaded file (basename only, in a new
    directory of its own under the shared upload dir) and taking uploads
    into the parameters (each drop is added to the list).
  - `run_control.py`: Run, redock plan/confirm/cancel, Stop, Save Job,
    bridge polling. A run's log lines go to `state.run_log`, a fresh list
    per run, never into the chat messages.
  - `sessions.py`: Load, rename, delete, revision history and undo, and
    the session lists (`list_sessions()`, the row labels). Rename and
    delete come in two halves, the file work
    (`rename_session_file()`, `remove_session_dir()`) and the state update
    after it (`apply_session_rename()`, `forget_session()`), so NiceGUI
    runs the first on a worker thread. `revision_panel_data()` reads the
    revision panel in one call.
  - `llm_settings.py`: the settings form's providers,
    `settings_from_form()`, and Apply in two steps,
    `persist_settings()` (build the client, then save; no GUI state) and
    `use_settings()`.
  - `chat.py`: chat commands (geometry, algorithm, history, save) and the
    LLM parse. `parse_message()` is the blocking LLM call and touches no
    state, so the GUI runs it on a worker thread and then applies the
    result with `apply_parsed_message()` (`parse_failed()` is the reply to
    any failure). Passing it the `parse_context()` taken before the call
    drops a result whose session (or job) changed meanwhile. `submit()`
    takes `run_save` and `apply_geometry`, so the GUI does the save's copy
    and the geometry command's receptor read off its event loop
    (`apply_geometry` defaults to the inline read).
  - `box_picker.py`: the box picker (receptor prep job, viewer click, − / +
    steps) and protein geometry, split into `common.pdb_geometry.read_protein_geometry()`
    (the file read, no state) and `set_protein_geometry()`.
    `process_box_picker_bridge()`, like `run_control.process_docking_bridge()`,
    returns whether it changed the state.
  - `save_results.py`: Save results as…, its guard and the name-clash flow,
    in three steps: `plan_save()` (checks), `write_bundle()` (the copy, no
    GUI state, so it can run on a worker thread) and `finish_save()` (the
    reply and the name clash), planned by `plan_save()` /
    `plan_chat_save()` / `plan_conflict_save()`.
  - `results_view.py`: what the results panel shows, as data: progress,
    poses, download lists, the job log.

  Each action appends its chat replies to `state.messages`, all through
  `ui.core.state.reply()`. It returns an
  `Outcome`, whose `error` is shown next to the control (the page redraws
  after every action). The bridge class and the LLM parse functions are
  passed in, so tests swap in fakes. `ui/core` holds only what the GUI
  calls, and the tests run the same halves the GUI does.
- **`ui_nice/`** — the NiceGUI GUI, served by the `ui`
  service on port 3000 as the non-root `appuser`:
  - `app.py`: the `/` page, which gives each client its own `GuiSession`
    (with the LLM settings and client), the `/health` route the compose
    healthcheck uses, and the `/files/{job_id}/{path}`
    download route. It streams a `FileResponse` once
    `ui/core/results_view.resolve_job_file` has checked the path; that
    check is the route's security boundary.
  - `layout.py`: `build_page(state, output_base, tools)` draws the header,
    settings dialog, chat drawer, tabs and the Setup splitter, and returns
    them as `PageParts`. It gives the controller `show_results`, which the
    timer calls when a run finishes as completed or failed, and tells the
    Jobs tab when it is opened.
  - `controller.py`: `PageController`, one per client. It holds the state,
    `output_base` and the bridge class, and runs the 1 s `ui.timer` that
    folds the background jobs into the state. Every handler calls a
    `ui/core` action and then `sync()`, which has each view update only
    the widgets whose value changed. All clients share one event loop, so:
    - `sync()` does no file I/O. A view's `poll()` reads what it shows
      from disk in `run.io_bound` (the run's progress), on timer ticks.
    - The timer redraws while a job runs and whenever processing a job
      changed the state, so a run that ends within a second is drawn too.
    - `apply_geometry()` and `start_save()` run the geometry command's
      receptor read and a save's copy in `run.io_bound`. A save can come
      from the chat (`run_save()`), the Results tab's panel or its
      conflict buttons. While a save runs, or a session is deleted,
      `busy` (the `GuiSession`'s `busy`) holds the session: chat input,
      Run, Confirm redock, Save Job, New Job, Reset, the save
      buttons, and the Jobs tab's Load, Delete and Restore revision.
      `blocked_reason()` (`ui.core.run_control.blocked_reason`) says why
      they are off; Run, Confirm redock and Save Job also refuse in
      `ui/core` itself.
    - `syncing` is set while views write widgets: NiceGUI fires change
      handlers on those writes too, and the handlers ignore them.
  - `box_picker_panel.py`: the box picker on the Setup tab's
    right side. It reads the receptor in `run.io_bound`, once per
    receptor; a receptor that can't be read is shown with a Reload button
    and not read again. It draws the Docking Box fields on every `sync()`.
  - `mol_viewer.py` + `mol_viewer.js`: the 3Dmol.js viewer
    as a custom element. One viewer per element: the
    scene is built once, and `set_box()` / `set_ligands()` redraw only the
    box or the poses by `run_method`, so the camera is kept. They never
    use `update()`, which would resend the receptor PDB. The box's X/Y/Z
    labels are made once and only moved: each 3Dmol `addLabel` draws a
    texture and re-renders, and `removeLabel` re-renders too, so recreating
    them on every step would cost several hundred ms per redraw. The 3Dmol
    bundle (`ui/components/mol_viewer/vendor/`) is served from
    `/mol-viewer-vendor`. Its version, source, licence and sha256 are in
    `vendor/VENDOR.json` (3Dmol.js 2.5.5, BSD-3-Clause; licence files beside it).
  - `results_tab.py`: the Results tab. Like the box picker,
    its `sync()` reads no file. When what is shown changes (a run
    finishing, a redock, a Load, New Job), one `run.io_bound` trip
    reads the result, `ui/core/results_view.read_results_data` (receptor,
    poses, download lists) and `job.log`. While a run goes, `poll()`
    re-reads `job.log` only if its size or mtime changed
    (`job_log_if_changed`). The ligand and pose grids are `ui.aggrid`s on
    `cellClicked`, whose event carries the row's data (NiceGUI 3.17.1
    can't send `rowClicked`: serializing its event args fails in the
    browser). Save results as… computes
    its block reason in `run.io_bound` too.
  - `sessions_tab.py`: the Jobs tab. Its `sync()` reads
    no file either: the lists and the active session's revisions are read
    in one `run.io_bound` trip when the tab is opened, after its own
    actions, on Refresh, and, while it is open, when its change key
    (session, state manager, `job_done`, the chat messages) moves. A later
    read wins over an earlier one. Delete's `rmtree` runs in `run.io_bound`.
  - `settings_dialog.py`: the Settings dialog. It lists the
    Ollama models in `run.io_bound` (dropping a list for an endpoint no
    longer in the field), and Apply runs `persist_settings()` there.
  - `setup_tab.py` and `chat_drawer.py`: the Setup form and the chat
    drawer. Widgets and `state.form` are kept in step explicitly (change
    handlers write the form; `sync()` writes it back), not with
    `bind_value`. The LLM parse runs in `run.io_bound`.
  - `pytest.ini`: the GUI test tier (see
    [DOCKER_DEPLOYMENT.md](DOCKER_DEPLOYMENT.md#gui-tests)).
- **`ui/orchestrator_bridge.py`** gives each run its own log. The bridge
  passes `WorkflowOrchestrator` an `on_message` sink that queues the step
  messages line by line (the CLI keeps the default, `print`), and nothing
  touches `sys.stdout`. Swapping the process-wide stdout (e.g. with
  `contextlib.redirect_stdout`) would let a docking run and a box-picker
  receptor load running at the same time capture each other's lines.
