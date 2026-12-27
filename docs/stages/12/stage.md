# Stage 12 — C2: LLM-boundary validation and parser hardening

Status: DONE (2026-12-09)

Acceptance amended 2026-12-09: a repeated ligand ID is refused in a run that does **not** ask to
co-dock, so Stage 12b can make copies dock together (EC9 and EC11 above; the owner typed
`/amend-acceptance 12`). The same amendment moves the EC7 demo check's HTTP stub from the shared
`common.mcp_client._session` instance to `requests.Session`
(`.scratch/stage12-findings/issues/02`). The delivered work of Stage 12 is unchanged, and its spec
set is green on today's code (548 + 78 checks); it was accepted on 2026-12-08 and goes back to
AWAITING APPROVAL only because the checks are unfrozen until the owner re-approves it.
Acceptance amended 2026-12-24: a key the parameter table does not hold is dropped from every reader's result, so the `some_other_key` row expects every value of it to go rather than all but `null` (R9-4, Stage 23 EC4); a dozen fixtures' request texts carry the box their reply holds, through an additive `BOXED_REQUEST` (R9-14, EC5); and the two refused-Session-command rows call `read_change` on a scripted reply instead of patching `extract_updates_from_command_with_llm` (R10-22). Nothing removed or loosened (owner, `/amend-acceptance 6b 7 8 9 10 11 12 12b 17 22`). Status stays DONE.
Acceptance re-frozen 2026-12-24 (`/approve-stage 6b 7 8 9 10 11 12 12b 17 22`)
Acceptance amended 2026-12-24: the parser writes no Revision (Stage 23's A37). The characterisation row `test_an_update_merges_normalises_and_persists` becomes `test_an_update_merges_and_normalises`: it keeps the merge and normalisation and drops the parameters-checkpoint half (the `source` tag and `persist=False`). A12's `test_update_parameters_refuses_it` gives the parser no state manager and drops its "state manager not called" assertion; it keeps the refusal and the unchanged parsed Workflow (`.scratch/stage23-findings/issues/02`, owner, /amend-acceptance 14 12 6b). Status stays DONE.
Acceptance re-frozen 2026-12-24 (`/approve-stage 14 12 6b`)

Design approved 2026-12-08
Acceptance amended 2026-12-27: wording only: docstrings and comments that told history now say what the checks hold (R13-7); no check changed (owner, `/amend-acceptance 4 8 9 10 12 23 24`)
Acceptance re-frozen 2026-12-27 (`/approve-stage 4 8 9 10 12 23 24`)

Re-approved 2026-12-09 after the acceptance amendment (owner, `/approve-stage 12`); the checks are
frozen again. No design change; nothing to build unless the refrozen set is red on today's code.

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
- EC9. **Duplicates.** `ligand_ids` naming one ligand twice (letter case and outer spaces ignored),
  in a run that does **not** ask to co-dock, are refused in the same places, naming the ligand, also
  when the repeat appears only after a ligand name is resolved to an ID. In a Session with ATP and
  HEM docked, `set ligands to ATP` read as `['ATP', 'ATP']` writes no Revision and leaves nothing
  pending. What a repeat means when the run *does* ask to co-dock is Stage 12b's criterion, not
  this one (amended 2026-12-09).
- EC10. **Follow-ups replace.** A source given in a later message, command or answer replaces the one
  it contradicts, in the CLI as in the GUI chat: after `--protein-file`, `set protein to 6lu7` gives a
  Session with `protein_id` 6lu7 and no protein file.
- EC11. **Old Jobs.** A Job saved with duplicate ligands still loads in the GUI; with co-docking off,
  Run refuses it until the form is corrected. One saved with a contradiction still loads view only.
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

(2026-12-08)

**Delivered:** see "Delivered" below.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` at `17bdc5c` → `5519 passed, 126 skipped, 111 deselected in 1414.81s (0:23:34)`
(includes `tests/acceptance/12`, every characterisation set and every earlier spec test). Only tests
changed after it (`0c4bad6`): those two files → `59 passed`.
· GUI tier → `239 passed`; chemistry → `225 passed`; receptor → `108 passed` (images `:stage12`).
· Lint and architecture: `pre-commit run --all-files` all passed; `lint-imports` 8 contracts kept, 0
broken; ratchet `ruff_baseline: 106 -> 106`, `importlinter_ignores: 3 -> 3`; contracts valid; CI guard ok.
· Types: mypy in the base container → 19 errors (baseline 20; that container lacks the stubs and counts
one fewer).
· Spec files: the diff since `stage-12-start` is empty.

**Mutation testing:** `tools/mutate.sh --tag stage12` on `run_sources`, `workflow_parser` and
`workflow_llm_parser`, without `tests/acceptance` → 1011/1465 killed (69.0%), 448 survived, 6 timeouts.
After the new tests (`0c4bad6`), re-run on `run_sources` and `workflow_llm_parser`: 724/1003, which makes
**1068/1465 (72.9%)** in all, 391 survivors. Not measured: `orchestrator.py`, `interactive_session.py`,
`nlp_orchestrator.py`, `ui/core`.
- `run_sources`: none left.
- `workflow_llm_parser` (273): `extract_updates_with_llm` 105, `generate_llm_follow_up_question` 65,
  `_deterministic_intent` 29, `classify_session_intent` 17, `parse_workflow_with_llm` 15,
  `extract_updates_from_command_with_llm` 10, `_well_shaped_parameters` 9, `parse_followup_with_llm` 6,
  `_llm_split_command_sequence` 5, `_add_visualize_if_mentioned` 4, `split_command_sequence` 4,
  `_extract_json_object` 3, `_command_words` 1.
- `workflow_parser` (118): `format_missing_prompt` 64, `get_parameter_issue` 25, `get_workflow_summary` 7,
  `_normalize_cpu_in_place` 5, `update_parameters` 4, `validate_workflow` 4, `validate_local_file` 3,
  `validate_local_folder` 3, `get_missing_parameters` 2, `has_missing_parameters` 1.
- In the functions this stage changed, most are log texts, message wording and `.get` defaults; the
  other functions' survivors were not read one by one.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| A chat reply with a two-number box or centre is half applied; more widely, LLM-read Session values are saved unchecked | `ui/core/chat.py` (`apply_parsed_message`) | reproduced by calling it: `IndexError` after the form changed | Defer: low, older than the stage | `.scratch/stage12-findings/issues/01` |
| A spec test leaves the shared HTTP session patched; worked around in `tests/conftest.py` | `tests/acceptance/12/test_stage12_parsing_rules.py` | four failures in the first full suite | Fix with Stage 12b's `/amend-acceptance 12` | `.scratch/stage12-findings/issues/02` |
| A truncated LLM reply can be read as its inner object | `workflow_llm_parser.py` (`_extract_json_object`) | called with an unclosed object | Defer: the design leaves it open | `.scratch/stage12-findings/issues/03` |
| 391 mutation survivors | above | mutation run | Leave: reported, not a gate | Future Work (row updated) |
| "Two ATP" is refused while the prompts still ask for repeated IDs | prompts | by design (Risks) | Stage 12b | plan, Stage 12b |

Deviations from the design:
- `cbd8a72` is titled as the split-guard fix but holds only its tests; the fix is `7163267`.
- `update_parameters` revalidates through `validate_workflow`.
- `follow_named_source` replaces in both directions and clears the form's ID fields.
- More files than listed: `tests/test_llm_replies.py`, `tests/conftest.py`, `.importlinter`,
  `workflow_definition.py` (docstrings), `docs/GUI_GUIDE.md`, `README.md`.

**3. Docs updated:** `docs/LLM_ORCHESTRATION.md`, `docs/BATCH_DOCKING.md`, `docs/GUI_GUIDE.md`,
`docs/SERVICE_SELECTION_AND_DEPENDENCIES.md`, `docs/architecture.md`, `QUICK_START.md`, `README.md`,
`docs/plan.md` · drift fixed: where local files are copied (`docs/LLM_ORCHESTRATION.md`) · GLOSSARY: no
new terms.

**4. Acceptance run sheet:**

| Row | Expected (from acceptance.md) | Observed by the agent |
|---|---|---|
| A1–A16 | executable, see acceptance.md | all passed in the full suite |
| A17 | Green | green, as part of the full suite |
| A18 | No prompt text changed | none changed |
| Real-data 1 | The summary shows 6LU7 (in either case) and HEM; answer `n`, and it says `Workflow cancelled.` | as expected |
| Real-data 2 | One line beginning `❌ Failed to process workflow:` that names `parameters`; exit code 1; no traceback. | as expected; the same text also appears once as a log line |
| Real-data 3 | One line beginning `❌ Failed to process workflow: Protein:` that names 6lu7 and `mini_protein.pdb`; exit code 1. | as expected; the same text also appears once as a log line |

Acceptance files unchanged since approval: yes

**5. Real-data example:** throwaway stack `dockingtest-cea37c15` (images `:stage12`, local Ollama
gemma3:4b; a stand-in LLM for 2), removed afterwards.
```
1. Protein: 6LU7
   Ligands: HEM
   Workflow cancelled.                                                                   (exit code 0)
2. ❌ Failed to process workflow: The LLM's reply is unusable: 'parameters' is not an object
                                                                                         (exit code 1)
3. ❌ Failed to process workflow: Protein: both a Protein ID (6lu7) and a protein file
   (tests/fixtures/mini_protein.pdb) are given; use one.                                 (exit code 1)
```

**6. Secrets scan:** `gitleaks detect --log-opts="stage-12-start..HEAD"` → no leaks found; the keyword grep
matches only code identifiers; `.env` is ignored.

**7. Commits in this stage** (and this close commit):
```
0c4bad6 test(llm): pin what each reader asks for and finds
17bdc5c test: unpatch the MCP session only where it is loaded
a64a6cd test: start each test with an unpatched MCP session
0750450 docs: what may be docked together, and what an LLM may answer
469ecfd fix(sources): a later source replaces the one it contradicts
0e37a46 fix(sources): refuse contradictory and repeated inputs everywhere
976318d fix(orchestrator): send the MCP demo blocks to on_message
0f48f88 fix(parser): recompute the missing Parameters on an update
bc27773 fix(llm): add a visualize Step only when the request asks for one
7163267 fix(llm): compare a command split's words with the input's
cbd8a72 fix(llm): accept a command split only with the user's own words
fda525a fix(llm): check the shape of an LLM reply at the boundary
```
Status: AWAITING ACCEPTANCE

### Re-close 2026-12-09 (after the acceptance amendment; brief, owner's choice)
No code changed since acceptance: `git diff --name-only stage-12-done..HEAD` outside `docs/` and
`tests/acceptance/` lists only Stage 12b's design files (`evals/12b/`, `tests/characterization/12b/`).
The only change to Stage 12's spec files is the recorded amendment `6e8e0f5`.
- Spec tests: `tests/acceptance/12` 548 passed; `tests/characterization/12` 78 passed.
- Full host tier: `167 failed, 5632 passed, 128 skipped, 117 deselected in 973.18s`. All 167 failures
  are in `tests/acceptance/12b` (run alone: `167 failed, 37 passed, 2 skipped, 6 deselected`), Stage
  12b's checks for work not yet built; nothing outside 12b failed.
- Lint, import-linter, gitleaks pre-commit: passed. `gitleaks detect --log-opts=stage-12-start..HEAD`:
  no leaks found.
- Not re-run, by the owner's choice: mutation testing, the GUI, chemistry and Docker tiers, the
  manual run sheet and the real-data example. None of their code has changed since the 2026-12-08 close above.
- Unfixed issues: none new. Note: the status page's plain text for Stage 12 says the same ligand twice
  is refused; once 12b is built that holds only when co-docking is not asked for. Stage 12b's close should update it.

## Acceptance findings
Accepted 2026-12-08 (owner, `/accept-stage 12 accepted`, no findings).
Accepted 2026-12-09 after the acceptance amendment (owner, `/accept-stage 12 accepted`, no findings).
Acceptance amended 2026-12-14: the CLI runs get their Tool services from `harness.cli_tools`, Step 1's refusal check builds on `harness.orchestrator` and `harness.fake_tools`, the CLI child process gets `harness.service_env()`, and the EC7 demo checks (A10) build on `harness.http_tools()` and call through `harness.call_tool` ("Harness needed" in acceptance.md); A10 no longer checks the service URL or the JSON-RPC envelope in the demo blocks, which Stage 13 replaces with service, Tool, arguments and result (owner decision 2026-12-14); no other check changed meaning (owner, /amend-acceptance 12).
Acceptance re-frozen 2026-12-14 (owner, /approve-stage 12).
Acceptance amended 2026-12-18: `_llm_split_command_sequence` is the public `llm_split_command_sequence`, and the `detect_*` rules are imported from `services.llm_orchestrator.intent` (Stage 20's intent module); imports, calls and one parametrisation label follow. A18's manual prompt check also diffs `intent.py`, where the segment-split prompt moved unchanged. No check changed (owner, /amend-acceptance 11 12).
Acceptance re-frozen 2026-12-18 (owner, /approve-stage 11 12).
The `stage-12-done` tag stays on its 2026-12-08 commit, because no code changed after it.

## Delivered
LLM output was checked at the boundary: a reply without a usable `services` or `parameters` raised
`LLMReplyError` naming the field, a Parameter of the wrong shape was left out, and an LLM's command split
had to hold exactly the user's words. JSON was found among other text, visualize keywords matched
whole phrases, and missing Parameters were recomputed on every update. `run_sources` became the one rule
for which inputs may be docked together, for the CLI, the GUI and Step 1: contradictory or repeated
sources were refused before anything was written, and a source given later replaced the one it
contradicted. MCP demo output went through `on_message`.
