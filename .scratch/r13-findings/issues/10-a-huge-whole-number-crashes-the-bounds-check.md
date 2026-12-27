# A whole number of 309 digits or more crashes the bounds check

Status: resolved (`fix-huge-number-bounds-check`, 2026-12-27: the range check, `clamp`, the Docking box rule and the saved bundle ask `is_finite_number`, `common/utils.py`)
Severity: low (needs an absurd number; nothing is saved)
Found in: `fix-llm-number-as-text`, 2026-12-27, reproduced.

## Evidence
`load_bounds().issue("exhaustiveness", 10**400)` raises `OverflowError: int too large to convert to
float`: `DockingBounds.issue` (`common/docking_bounds.py`) calls `math.isfinite` before it compares the
value with the bounds. An LLM reply that holds such a number as a JSON number reaches it through
`WorkflowParser.validate_workflow`, which raises the same error instead of asking again. A number that
long written as text does not: the reply reader leaves it as text, and the check refuses it.

## Proposed fix
Ask `math.isfinite` of floats only; a whole number is always finite, and the comparison with the
bounds then refuses it.
