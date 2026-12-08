# Stage 12 — C2: LLM-boundary validation and parser hardening

Status: IN PROGRESS

Design approved 2026-12-08

Kind: **defect** · Module: M2 (and its callers in M3) · Closes: R0-18, R0-20, R0-21, R0-58, R0-59,
R0-62, R0-64 (`.scratch/r0-baseline/issues/05-stage-c-ports-and-contracts.md`), R3-17, R3-49

## Goal
Treat LLM output as untrusted data: check its shape once, at the boundary, so a `null`, a string
where a list belongs or an invented word cannot reach the Workflow. Refuse contradictory or repeated
inputs the same way in the CLI, the GUI and Step 1.

## Scope
- In: the shape of `services`, `parameters` and `name` in an LLM reply; the JSON extraction; the
  command-split guard; the visualize keywords; MCP demo output through `on_message`;
  `missing_required` recomputed on an update; one `resolve_sources` for the parser, Step 1 and the GUI
  form (R3-17); duplicate `ligand_ids` refused before a Revision is written (R3-49).
- Out: docking several copies of a ligand (Stage 12b, owner 2026-12-08); the LLM port (Stage 11);
  Intent recognition (Stage 20); R0-85 (Stage 13); the LLM prompts, which stay as they are.

## Exit criteria
- EC1. **Request shape.** `parse_workflow_with_llm` raises `LLMReplyError` naming the field for
  `parameters: null`, `services: "dock"`, `services: null` and the other "rejected" rows of the shape
  table; no Job folder is made. The CLI prints one `❌ Failed to process workflow: …` line and exits 1;
  the chat replies `Sorry, I couldn't parse that: …`; neither shows or logs a traceback.
- EC2. **Parameter shape.** In all four functions that read Parameters from an LLM, a value of the
  wrong shape is left out, as if the LLM had not given it.
- EC3. **Split guard.** An LLM split is accepted only if its segments hold the same words, the same
  number of times, as the input. For `change ligand to HEM and box to 20 20 20 then rerun`, a split
  naming ATP gives the text back unsplit; a faithful one is accepted.
- EC4. **Visualize.** "review", "preview", "show me the parameters" and the other negative examples
  below add no visualize Step; the positive ones do.
- EC5. **JSON.** A reply with two objects, or with braces in its prose, is read. An `intent` or `name`
  of any JSON type never crashes `classify_session_intent` or the CLI command that follows.
- EC6. **Missing.** After `update_parameters`, `missing_required` is what `validate_workflow` would
  give for the same services and Parameters.
- EC7. **Demo output.** With MCP demo verbosity and an `on_message`, a tool call writes nothing to
  stdout, and `on_message` gets the request and the response. `orchestrator.py` calls the builtin
  `print` nowhere (as its default `on_message` it stays).
- EC8. **One source rule.** Each contradiction in the source table is refused by `resolve_sources`,
  `validate_workflow`, Step 1, the GUI form and the CLI (flags against each other, and a flag against
  what the LLM read in the request). Nothing is downloaded, and no Job folder or Revision is written
  by the parser, the CLI or the form.
- EC9. **Duplicates.** `ligand_ids` naming one ligand twice (letter case and outer spaces ignored) are
  refused in the same places, naming the ligand, also when the repeat appears only after a ligand name
  is resolved to an ID. In a Session with ATP and HEM docked, `set ligands to ATP` read as
  `['ATP', 'ATP']` writes no Revision and leaves nothing pending.
- EC10. **Follow-ups replace.** A source given in a later message, command or answer replaces the one
  it contradicts, in the CLI as in the GUI chat: after `--protein-file`, `set protein to 6lu7` gives a
  Session with `protein_id` 6lu7 and no protein file.
- EC11. **Old Jobs.** A Job saved with duplicate ligands still loads in the GUI; Run refuses it until
  the form is corrected. One saved with a contradiction still loads view only.
- EC12 (checked at close). Characterisation stays green.

## Real-data example
In a throwaway stack, through `script-runner`:
1. Local Ollama `gemma3:4b`, `"dock HEM into 6LU7 with center 10 10 10 and box 10 10 10"`: the summary
   shows 6LU7 and HEM; decline the run.
2. The same request against a stand-in LLM server that answers `"parameters": null` (a real model does
   not do it on demand): one line naming `parameters`, exit code 1.
3. `gemma3:4b` with `--protein-file <a local .pdb>` and `"download protein 6lu7 and ligand ATP, prepare
   and dock"`: refused, naming the Protein ID and the file, exit code 1.

## Design
### Approach
Two gates. The **shape gate** sits in `workflow_llm_parser`, right after the JSON is read: it decides
what counts as an answer. The **source gate** is `resolve_sources`, called wherever Parameters become
a Workflow or a Revision. Values (is the box valid?) stay with `WorkflowParser`.

Commit order, each test-first: (1) JSON, shape gate, intent and name; (2) split guard; (3) visualize;
(4) `missing_required`; (5) demo output; (6) `resolve_sources` in the parser, Step 1 and the form;
(7) follow-ups and Session updates; (8) docs.

Decided by the owner (2026-12-08):
- *Copies of a ligand should really dock.* That is a new feature, so it is Stage 12b; until then
  duplicates are refused. Not chosen: docking each ligand once with a notice.
- *A CLI flag that contradicts what the LLM read is refused*, not silently preferred.

Decided (agent):
- *`LLMReplyError` is a `ValueError`, not an `LLMError`.* `LLMError` means the provider failed, and
  five callers fall back on it; a malformed answer must not trigger those fallbacks.
- *An absent `parameters` is `{}`; an absent `services` is rejected like `null`.* Today it becomes a
  Workflow with no Steps.
- *Unknown Step names are left out*, as they have no effect today; if none is left, the reply is rejected.
- *`parse_followup_with_llm` stays lenient* about `parameters` and `services_add` (empty when wrong):
  it adds to a Workflow that is already valid.
- *Demo blocks are one message each*, so two concurrent runs cannot interleave inside a block.

### Public interface (used by the acceptance checks)
**`workflow_llm_parser`**: `LLMReplyError(ValueError)`, attribute `field: Optional[str]`; its message
contains the field name. A reply without JSON raises it with `field=None` and today's text,
`No JSON found in LLM response`. Also exported by `services.llm_orchestrator`.

Shape table, `parse_workflow_with_llm`:

| Reply | Result |
|---|---|
| `services` absent, `null`, a string, a number, an object, or a list with a non-string | rejected, `field="services"` |
| `services` a non-empty list with no known Step | rejected, `field="services"` |
| `services` a list with some unknown Steps | these are left out |
| `services: []` | accepted, as today |
| `parameters` `null`, a string, a number or a list | rejected, `field="parameters"` |
| `parameters` absent | `{}` |

Parameter shape, in `parse_workflow_with_llm`, `parse_followup_with_llm`, `extract_updates_with_llm`
and `extract_updates_from_command_with_llm`; anything else is left out, `null` included:

| Parameter | Shape |
|---|---|
| `protein_id`, `protein_file`, `ligand_folder`, `docking_algorithm` | non-blank string |
| `ligand_ids`, `ligand_files` | list of non-blank strings |
| `center`, `box_size` | list |
| `ph`, `exhaustiveness`, `cpu`, `population`, `num_modes`, `energy_range` | number or string |
| any other key | not `null` |

JSON: decoding is tried from each `{`. The first object with the key the caller needs (`services`,
`parameter_updates`, `segments`, `intent`; for a follow-up `parameters` or `services_add`) wins;
otherwise the first object.

`classify_session_intent`: an `intent` that is not a known string is `"unknown"`. `name`: a string as
is, a number as its text (`5` → `"5"`), anything else `None`.

Split guard: words are compared without letter case, commas, semicolons and outer punctuation
(`.` `!` `?` `:` quotes); a minus sign and a decimal point belong to the word. "and" and "then" are
not counted on either side.

Visualize keywords (in the request and follow-up parsers; a `visualize` the LLM itself names is kept):
- adds it: any form of visualize/visualise/visualization, `render`/`renders`/`rendered`/`rendering`,
  `image(s)`, `picture(s)`, `photo(s)`, `create vis`; `view` or `display`; `show` or `see` followed
  within four words by `result(s)` or `pose(s)`.
- does not: "review", "preview", "viewer"; `show`/`see` with any other object; `view` or `display`
  followed within four words by `parameter(s)`, `setting(s)`, `state`, `status`, `history`.

**`services/llm_orchestrator/run_sources.py`** (new; standard library only)
- `SOURCE_KEYS`: the five keys; `ui.core.form.SOURCE_KEYS` becomes this one.
- `resolve_sources(params) -> RunSources`: a frozen dataclass with `protein_id`, `protein_file`,
  `ligand_folder` (`Optional[str]`), `ligand_ids`, `ligand_files` (lists). Blank, empty and `None`
  values count as not set. Raises `SourceError`. Does not check that a source is present or valid.
- `SourceError(ValueError)`: `field` (`"Protein"` or `"Ligands"`), `keys` (the source keys involved).
  Its message starts with `<field>: ` and names the values concerned.
- `replace_sources(current, updates) -> dict`: a new dict, *updates* merged onto *current*, without the
  sources of *current* that a set source in *updates* contradicts.

| Set together | Refused as |
|---|---|
| `protein_id` and `protein_file` | Protein |
| `ligand_folder` and `ligand_files` or `ligand_ids` | Ligands |
| one ligand twice in `ligand_ids` | Ligands |

`ligand_ids` with `ligand_files` stays allowed. When a flag and the LLM give the same key (two paths
for the folder, say), the flag's path is used, as today. The same path twice in `ligand_files` is not a
duplicate here (Step 1 handles it, Stage 6b).

Callers:

| Caller | On a `SourceError` |
|---|---|
| `WorkflowParser.validate_workflow`, `update_parameters` | raises, leaving `parsed_workflow` as it was and persisting nothing |
| `InteractiveSession.change_parameters` (merge and `replace=True`) | raises before anything is written |
| `orchestrator` Step 1 | the run fails with the message in `errors`; no tool is called |
| CLI request | `❌ Failed to process workflow: <message>`, exit 1, no traceback, no Job folder left |
| CLI flags `--ligand-folder` with `--ligand-files` | at startup, one `❌ ` line naming both flags, exit 1, after the check that an LLM is configured and before any LLM call |
| CLI Session command | prints `❌ <message>`; nothing changes, and a command chain stops there, so `… then rerun` does not run the old Parameters |
| CLI clarification answer | prints the message and asks again |
| GUI form (Run, Save Session, box picker, redock) | the `Outcome`'s error, as for other form errors; today's two texts stay |
| GUI chat | `Sorry, I couldn't parse that: <message>`; form and Parameters unchanged; logged without a traceback |
| GUI Load or undo of such Parameters (EC11) | no error; the next chat message counts as a new request |

`replace_sources` is used by `update_parameters`, by `change_parameters` without `replace`, and by
`ui.core.chat.parse_message` when it merges a follow-up.

### Slices, ports and adapters touched (A4 category for each dependency)
None added. LLM (true external): `FakeLLMClient` from Stage 11. Everything new is in-process.

### Level check (does this stage fire an A0 trigger?)
No. The project is already L3.

### Data shapes and contract changes
No format changes. Parameters that used to be accepted are refused (EC8, EC9), so saved Jobs may hold
some (EC11).

### Files
- New: `services/llm_orchestrator/run_sources.py`, `tests/test_run_sources.py`.
- Changed: `workflow_llm_parser.py`, `workflow_parser.py`, `interactive_session.py`, `orchestrator.py`,
  `__init__.py` (all in `services/llm_orchestrator/`); `nlp_orchestrator.py`;
  `ui/core/{form,chat,run_control,sessions}.py`.
- Docs: `BATCH_DOCKING.md`, `LLM_ORCHESTRATION.md`, `SERVICE_SELECTION_AND_DEPENDENCIES.md`,
  `QUICK_START.md` (its "two ATP" examples), `architecture.md`.
- Existing unit tests that assert behaviour this stage reverses (approving the design approves these
  six edits):
  - `test_batch_docking.py::test_ligand_folder_supersedes_ligand_files_and_ids`: the run is refused;
  - `test_nlp_orchestrator.py::test_process_workflow_ligand_folder_supersedes_ligand_files`: exit 1;
  - `test_nlp_orchestrator.py::test_handle_update_parameters_returns_changed_keys`: its `["HEM", "HEM"]`
    becomes `["HEM"]`;
  - `test_llm_orchestrator.py::TestLLMArchitecture::test_chat_followup_merge_preserves_prior_params`: its
    `["ATP", "ATP"]` becomes two different ligands;
  - `test_nlp_orchestrator.py::test_process_workflow_auto_resolves_named_ligands`: its repeated
    "aspirin" becomes a single one;
  - `test_nlp_orchestrator.py::test_main_interactive_forwards_the_local_files`: it passes both ligand
    flags, which are refused at startup; it will pass them in separate runs.

### Test seams (unit, contract/integration, live, evals)
| Seam | Tier | Catches | Misses |
|---|---|---|---|
| The parser functions with `FakeLLMClient` | unit, acceptance, host | every malformed reply we can write down | what a real model invents next |
| `resolve_sources`, `replace_sources` | unit, host | a wrong rule | a caller that forgets to ask |
| `process_workflow` / `main()`, a Session command, `ui.core.chat` and `run_control`, `execute_workflow` with tool calls stubbed | acceptance, host | a caller that forgets, a Job folder or Revision left behind | the NiceGUI page itself |
| `call_mcp_tool` with the HTTP call stubbed | acceptance, host | output that bypasses `on_message` | none known |

### Dependencies added (with reasons)
None.

### Risks and open questions
- A small model that invents a protein or ligand ID can block a correct command that uses a file flag
  until it is rephrased (accepted by the owner).
- "Two ATP" requests now stop at once with a reason, where they used to fail at docking; Stage 12b
  makes them work.
- Stage 10's frozen checks cap `nlp_orchestrator.py` at 1760 lines and fix its list of functions, so the
  CLI's part of this stage must stay small.
- Stage 12b will need `/amend-acceptance 12` to lift the duplicate checks.
- The values in an LLM-read Session update (say, a box with two numbers) are still saved unchecked;
  only shape, sources and the algorithm are checked. Noted in `_handle_update_parameters`.

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/12/`
- Characterisation: needed — `tests/characterization/12/` over `workflow_llm_parser` and
  `workflow_parser`: the inputs accepted today that this design keeps. Green on today's code
- Port contract suite: not needed
- Eval set: not needed (the parser's LLM path is covered by fixtures, not sampling)

## Close report

## Acceptance findings

## Delivered
