# Interchange contracts (machine-readable)

One folder per contract, described for people in `docs/contracts/<name>.md`
(from `docs/contracts/_template.md`):

- `contracts/<name>/<name>.v<N>.schema.json`: JSON Schema Draft 2020-12, one file per major
  version.
- `contracts/<name>/examples/*.json`: the producer's examples, valid against the highest version.
- `tests/fixtures/contracts/<name>/*.json`: a consumer's pinned copies, valid against the version
  in `tests/fixtures/contracts/<name>/PINNED_VERSION` (one integer). Both sides share this
  repository, so the consumer's pin lives with the consumer's fixtures.

Check everything: `python3 tools/check_contracts.py` (the CI `contracts` job runs it).
