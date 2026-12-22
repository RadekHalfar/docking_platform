# The base test image has no jsonschema

Status: open (low; R12's area)

## Evidence
R9's reviewers ran the spec folders in `mcp-docking-base-test:r7` (read-only mount, no network):
the 7 producer checks of `tests/contract/14/test_14_producers.py` fail there with
`ModuleNotFoundError: jsonschema`, and `tools/check_contracts.py` cannot run in that image either.
On the host they pass. Docs audit and both main reviewers saw it (review R9, finding R9-24,
`docs/reviews/R9-2026-12-22.md`).

## Recommendation
Add `jsonschema` to the lock the base test image installs, or mark the producer checks with the tier
that has it. The same situation as the Known issue for `tests/acceptance/4` in that image.
