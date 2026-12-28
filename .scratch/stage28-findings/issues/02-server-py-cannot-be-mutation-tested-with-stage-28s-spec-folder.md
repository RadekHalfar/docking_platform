# `server.py` cannot be mutation-tested with Stage 28's spec folder attached

Status: open
Severity: low (the file's two changed lines are pinned by a frozen contract check; only the
mutation *measurement* is unavailable)
Found in: Stage 28 close, 2026-12-28, the stage's mutation run.

## Evidence
- `tools/mutate.sh --tag s28 --acceptance 28 services/protein_preparer/receptor.py
  services/protein_preparer/server.py tools/tiers.py` died in mutmut's baseline pass, before any
  mutant ran: `failed to collect stats. runner returned 1`.
- The cause is in the spec folder, not in the code:
  `tests/acceptance/28/stage28_support.py:326` asserts `len(found) == 1` over the `returns=` maps
  it finds in `services/protein_preparer/server.py`'s source, and mutmut rewrites that source into
  one module holding every mutant variant — `AssertionError: server.py registers 200 returns= maps`.
- Any spec check that reads a mutated file's **source** has the same problem; `--acceptance` is
  what brings such checks into the run.
- The run was repeated over the other two files and is reported in the stage's close report.

## Proposed fix
Leave as it is, or teach `stage28_support.declared_returns` to read the first `returns=` map
instead of asserting there is exactly one — that is a spec-test change, so it needs
`/amend-acceptance 28`, and the "exactly one" assertion is doing real work outside mutation runs.
The honest alternative is a note in `docs/stages/<id>` close reports: a source-reading spec check
and `--acceptance` do not mix for the file it reads.
