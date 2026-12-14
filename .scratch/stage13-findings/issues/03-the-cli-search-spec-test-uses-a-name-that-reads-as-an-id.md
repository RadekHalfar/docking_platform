# The Stage 13 CLI search spec test uses a ligand name the CLI reads as a component ID

Status: resolved (amended 2026-12-14, `4b03622`: the check searches "aspirin")
Severity: medium (one Stage 13 acceptance test cannot pass)

## Evidence
`tests/acceptance/13/test_stage13_injection.py::test_the_cli_searches_ligands_through_the_port`
passes `ligand_ids=["heme"]` and expects one `search_ligands` call. `nlp_orchestrator._is_probable_chem_comp_id`
treats any 1–4 letters or digits as an RCSB component ID (`[A-Za-z0-9]{1,4}`), so "heme" is taken
as an ID, no search runs, and the IDs come back as `['heme']`, not `['HEM']`. The rule is the
same at `stage-13-start` (line 345 there): the conflict is in the test, not in Stage 13's code.

## Proposed amendment
Use a name of five or more characters that the fake answers, e.g. "aspirin" (with the fake's
`search_ligands` reply and the expected call changed to match).
