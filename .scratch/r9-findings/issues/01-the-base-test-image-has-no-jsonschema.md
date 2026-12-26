# The base test image has no jsonschema

Status: fixed (`e6c4831`, Stage 25: `jsonschema==4.26.0` in `requirements/test.in` and the hashed `test.txt`)

## Evidence
R9's reviewers ran the spec folders in `mcp-docking-base-test:r7` (read-only mount, no network):
the 7 producer checks of `tests/contract/14/test_14_producers.py` fail there with
`ModuleNotFoundError: jsonschema`, and `tools/check_contracts.py` cannot run in that image either.
On the host they pass. Docs audit and both main reviewers saw it (review R9, finding R9-24,
`docs/reviews/R9-2026-12-22.md`).

## Recommendation
Add `jsonschema` to the lock the base test image installs, or mark the producer checks with the tier
that has it. The same situation as the Known issue for `tests/acceptance/4` in that image.
