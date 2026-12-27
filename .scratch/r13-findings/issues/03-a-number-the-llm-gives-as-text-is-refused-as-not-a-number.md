# A number the LLM gives as text is refused as "must be a number"

Status: resolved (`fix-llm-number-as-text`, 2026-12-27: `WorkflowParser` and `read_change` read a bounded number written as text as that number; the four readers still return the text, as Stage 12 checks)
Severity: low (the front end asks again; nothing wrong is saved)
Found in: review R13, 2026-12-26 (R13-l), reproduced.

## Evidence
- `_well_shaped_parameters({"exhaustiveness": "16"})` keeps `"16"`: `_is_number`
  (`services/llm_orchestrator/workflow_llm_parser.py`) accepts text that reads as a number.
- `load_bounds().issue("exhaustiveness", "16")` then answers "exhaustiveness must be a number
  between 1 and 64", so `WorkflowParser.get_parameter_issue` reports a valid value as out of range.
- `ph` as `"6.5"` behaves the same.
- `tests/test_llm_replies.py:170` pins that the text passes through unchanged.

## Proposed fix
Turn numeric text into a number in `_well_shaped_parameters`, where a reply becomes Parameters,
and change that test's expectation to the numbers. Needs the owner's agreement, since the test
states today's behaviour on purpose.
