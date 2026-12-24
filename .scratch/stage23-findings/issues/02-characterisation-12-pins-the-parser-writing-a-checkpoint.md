# Characterisation 12 pins the parser writing a checkpoint, which A37 forbids

Status: ready-for-agent (spec amended 2026-12-24 by `/amend-acceptance 14 12 6b`; waits for the re-freeze `/approve-stage 14 12 6b`)
Severity: medium (Stage 23's A37 cannot pass while the frozen row holds)
Found in: Stage 23, 2026-12-24, slice 7 (Session rules out of the CLI).

## Evidence
- `tests/characterization/12/test_12_parsers_unchanged.py::test_an_update_merges_normalises_and_persists`
  gives `WorkflowParser` a state manager and asserts `update_parameters` called its
  `save_parameters_checkpoint` once (and not with `persist=False`).
- Stage 23 EC9 / A37 (`test_the_workflow_parser_writes_no_revision`): `workflow_parser.py` names
  none of `save_parameters_checkpoint`, `save_execution_state_checkpoint`, `restore_revision`,
  `save_draft_parameters`, `_commit_revision`. The design's slice 7: "its `persist` path goes,
  and its callers write through the Session module".
- The acceptance author's list of rows Stage 23 owes names characterisation 12 for its box only.

## Proposed fix
`/amend-acceptance 12` (characterisation): keep the merge and normalisation half of the row,
drop the persistence half. Then slice 7 removes the parser's `persist` path and the CLI's
clarification writes its Revisions through the Session module.
