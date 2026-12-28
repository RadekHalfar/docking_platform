# The committed fallback example still shows the bare refusal pdb2pqr no longer gives

Status: open
Severity: low (the example is a shape, not a measurement; no consumer reads its text but one test)
Found in: Stage 28, 2026-12-28, slice 6 (`aa8e105`).

## Evidence
- `aa8e105` made a refusal name what pdb2pqr refused: the reason is now the last marked stderr
  line that carries a message of its own, so 3ERT reports
  `pdb2pqr exited 1: ValueError: Too few atoms present to reconstruct or cap residue PRO A 552 …`
  instead of the bare `pdb2pqr exited 1: RuntimeError` the Stage 5 finding recorded.
- `contracts/protein-preparer/examples/prepare_proteins.fallback.json` still carries that bare
  text. The code can still produce it — it is the documented fallback when no marked line of
  pdb2pqr's stderr carries a message of its own — but it is not what 3ERT, the receptor the example
  is drawn from, produces. It was left alone deliberately: `tests/acceptance/6b/stage6b_support.py:45` quotes that
  string verbatim as a fixture, so changing it would break a frozen check of a done stage.
- Nothing is wrong in the schema or on the page; the example simply shows a reason the code no
  longer produces.

## Proposed fix
At the next `/amend-acceptance 6b` (or any work that touches `stage6b_support.py`): move the
fixture's reason string into the support file as its own literal, then update the committed
example to a reason the current code really writes.
