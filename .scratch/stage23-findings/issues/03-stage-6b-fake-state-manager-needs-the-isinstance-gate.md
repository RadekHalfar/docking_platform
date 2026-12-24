# Stage 6b's fake state manager needs the `isinstance` gate A35 forbids

Status: ready-for-human (owner chose to add 6b to the amendment, `/amend-acceptance 14 12 6b`, on 2026-12-24; waiting for the command)
Severity: low (A35 stays red; the gate works)
Found in: Stage 23, 2026-12-24, full host suite after slice 8 (the smells).

## Evidence
- `services/llm_orchestrator/orchestrator.py` records a run (`begin_run`, `end_run`,
  `note_run_parameters`) only when `isinstance(state_manager, WorkflowStateManager)`.
- Stage 23 EC9 / A35 (`test_state_manager_is_typed_and_the_isinstance_gate_is_gone`) forbids
  that gate (R9-30). The typing half now passes.
- With the gate removed, 26 frozen Stage 6b rows (`test_stage6b_inputs.py`,
  `test_stage6b_input_roots.py`, `test_stage6b_step_outcomes.py`) fail:
  `tests/acceptance/6b/stage6b_support.py::SpyStateManager` has only `load_latest_parameters`,
  `load_latest_state` and `save_execution_state_checkpoint`, so `begin_run` raises and the run
  ends `failed`. A `hasattr` check instead would be the same gate under another name.

## Proposed fix
`/amend-acceptance 6b`: give `SpyStateManager` the three run-record methods as no-ops (or
build it on a real `WorkflowStateManager` in `tmp_path`), so the orchestrator can record every
run it is given a state manager for. Then the gate goes.
