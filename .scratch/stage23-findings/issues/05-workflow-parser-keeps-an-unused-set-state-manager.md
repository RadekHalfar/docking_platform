# `WorkflowParser` keeps a `state_manager` it never uses

Status: open (needs triage; a leftover of removing the parser's persist path)
Severity: low (dead attribute and method; no behaviour)
Found in: Stage 23, 2026-12-24, removing the parser's Revision write after the re-freeze of 14 12 6b.

## Evidence
- `services/llm_orchestrator/workflow_parser.py`: `WorkflowParser.__init__(state_manager=None)`,
  `self.state_manager` and `set_state_manager` remain. Nothing in the code reads them since
  `5b39efe` (the CLI no longer attaches one; `update_parameters` writes no Revision).
- The frozen Stage 12b row
  `tests/acceptance/12b/test_stage12b_sources.py::test_update_parameters_refuses_a_repeat_without_co_dock`
  calls `parser.set_state_manager(Mock())` and asserts `parser.state_manager.mock_calls == []`,
  so removing the method fails that row on set-up. Stage 12's A12 was amended the same way on
  2026-12-24 (`86e6ac0`); 12b was not in that amendment.

## Proposed fix
`/amend-acceptance 12b`: give that row's parser no state manager and drop the `mock_calls`
assertion (as A12 now does); then remove `state_manager` and `set_state_manager` from
`WorkflowParser`. Can fold into the next amendment of 12b.
