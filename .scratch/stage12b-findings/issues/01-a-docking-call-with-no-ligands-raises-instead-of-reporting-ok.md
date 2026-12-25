# A docking call with no ligands raises instead of reporting ok

Status: fixed in Stage 24 (2026-12-25): one rule for an empty request in all four services
Severity: low

## Evidence
`MoldinaRunner.run_moldina_docking` with an empty `ligand_paths` raises
`RuntimeError("Moldina execution failed for all ligands: ")` (`services/moldina_runner/__init__.py`).
Its docstring, the rule in `common/batch_status.py` and GLOSSARY's **Partial** entry all say a docking
call with no ligands reports *ok*, so that branch is dead code. No caller reaches it: Step 1 and both
front ends refuse a run with no ligand. Pinned as found in
`tests/characterization/12b/test_12b_screening_unchanged.py`.

## Recommendation
Return the promised `ok` result, or delete the branch and say so in the `run_docking` contract.
Stage 14 assembles that contract and is the natural place to settle it.
