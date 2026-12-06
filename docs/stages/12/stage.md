# Stage 12 — C2: LLM-boundary validation and parser hardening

Status: NOT STARTED

Kind: **defect** · Module: M2 · Closes: R0-18, R0-20, R0-21, R0-58, R0-59, R0-62, R0-64
(`.scratch/r0-baseline/issues/05-stage-c-ports-and-contracts.md`)

## Goal
Treat LLM output as untrusted data: normalise and check its shape once at the boundary, so a
`null`, a string where a list belongs or an invented word cannot reach the Workflow.

## Scope
- In: `workflow_llm_parser` — shape normalisation for `parameters`, `services` and `name` at the
  boundary (as `parse_followup_with_llm` already does), the command-split guard comparing word
  multisets, word-boundary matching for visualize keywords, `_extract_json_object` using
  `raw_decode` from each `{`, demo verbosity routed through `_on_message`;
  `workflow_parser.update_parameters` recomputing `missing_required` with `get_parameter_issue`.
- Carried in from R3 (R3-17, owner 2026-12-06): one `resolve_sources(params)` next to
  `workflow_definition` that the parser (so the CLI), Step 1 and the GUI form all call, so a
  `protein_id` with a `protein_file`, or a `ligand_folder` with ligand files or IDs, is refused
  the same way everywhere instead of the parser silently preferring the file. A behaviour change
  for the CLI, hence here and not in structural Stage 10.
- Carried in from R3 (R3-49, owner 2026-12-06): an LLM-extracted update with duplicate
  `ligand_ids` (seen: `['ATP', 'ATP']` from `gemma3:4b`) is de-duplicated or refused before a
  Revision is written, in the CLI and the GUI chat alike
  (`.scratch/r3-findings/issues/01-llm-update-with-duplicate-ligand-ids-is-saved-unchecked.md`).
- Out: the LLM port itself (Stage 11); Intent recognition (Stage 20); injecting the orchestrator's
  service URLs and trimming the package `__init__` (R0-85 → Stage 13, which restructures the same
  wiring for the tool-call port).

## Exit criteria
- `parameters: null`, `services: "dock"` and `services: null` are rejected at the boundary with a
  typed error (the three confirmed R0-18 cases) and never reach `validate_workflow`.
- "change ligand to HEM and box…" cannot yield a segment naming ATP: the guard compares word
  multisets, with the reproduced case as a regression test.
- "review", "preview" and "show me the parameters" add no visualize Step; the positive phrasings
  still do (negative and positive tests).
- A reply containing two JSON objects or prose braces parses; `{"name": 5}` no longer crashes the
  CLI.
- `missing_required` is recomputed, so an invalid value is not treated as supplied.
- Verbose MCP demo output goes through `_on_message`: no `print(` remains in the module, and in a
  test captured stdout is empty while `_on_message` received every message.
- Characterisation tests over the parsers' current accepted inputs stay green.

## Real-data example
Against the local Ollama with a prompt that has previously produced a `null` `parameters`: the
request is rejected with a message naming the field, and the deterministic path still parses
"dock HEM into 6LU7 with box 10 10 10".

## Design
### Approach
### Public interface (used by the acceptance checks)
### Slices, ports and adapters touched (A4 category for each dependency)
### Level check (does this stage fire an A0 trigger?)
### Data shapes and contract changes
### Files
### Test seams (unit, contract/integration, live, evals)
### Dependencies added (with reasons)
### Risks and open questions

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/12/`
- Characterisation: needed — `tests/characterization/12/` over `workflow_llm_parser` and
  `workflow_parser`, excluding the named defects
- Port contract suite: not needed
- Eval set: not needed (the parser's LLM path is covered by fixtures, not sampling)

## Close report

## Acceptance findings

## Delivered
