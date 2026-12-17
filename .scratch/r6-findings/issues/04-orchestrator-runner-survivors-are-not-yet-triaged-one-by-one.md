# Orchestrator runner mutation survivors are not yet triaged one by one

Status: open (needs triage)
Severity: low (test gap; the spec tests and the Stage 15 sixth-row tests cover the runner's promises)
Found in: review R6, 2026-12-17 (R6-3, mutation pass).

## Evidence
R6's mutation run (`tools/mutate.sh --tag s17` over `step_table.py`, `orchestrator.py`,
`common/mcp_base.py`, `ui/core/llm_settings.py`): 1989 mutants, 1687 killed, 9 without tests,
293 survived. R6 added tests for the logic survivors in `step_table` (dock and pose-conversion
budgets) and `mcp_base` (refusal id, path table). The rest are mostly log, demo-output and summary
text, or `.get` defaults of keys every producer writes. Not yet read one by one:
- `WorkflowOrchestrator._run_steps` #13 and #51 (`break` mutants) and #22, #68 (verbosity tests);
- `_reload` #4-#7 (the `recorder`/`run_number` condition) and #11 (`deepcopy` -> `copy` of the
  latest state: a shared-state bug if nothing notices);
- `_context` #3, #4 (`results=None`, `tools=None` survive: `StepContext.tools` is unused, see the
  architecture finding on `StepContext`);
- `execute_workflow` #58, #138 (recorder conditions), #163/#165;
- `step_table.get_input_files` (26: labels, `needs_remote_ligands or True`, `protein_path = ""`).
The survivor list is reproducible with the command above.

## Recommendation
Triage these in the next stage that touches the runner: a test where behaviour can tell the
mutant apart (start with `_reload` #11), else a note why it is equivalent.
