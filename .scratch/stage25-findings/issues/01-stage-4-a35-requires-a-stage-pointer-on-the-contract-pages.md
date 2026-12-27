# Stage 4's frozen A35 requires a "Stage 14" pointer on the contract pages

Status: resolved (amended 2026-12-27 with `/amend-acceptance 4 8 9 10 12 23 24`; re-frozen the same day)
Severity: low (the pages are correct; the pointer is history the docs rule keeps out)
Found in: Stage 25, 2026-12-26, full host suite after slice 10 (the docs sweep).

## Evidence
- Slice 10 removed "(Stage 13)" and "(Stage 14)" from the contract pages' changelog and
  definition rows, following R10-19 and the rule that pages describe what is, not when it was
  built (`CODING_STANDARDS.md` "Comments, docstrings and docs"; owner decision 2026-12-24 in `docs/stages/25/stage.md`).
- Stage 4's frozen A35 then failed twice: it requires each contract page's "Machine-readable
  definition" row to name "Stage 14" (`tests/acceptance/4/test_stage4_docs_and_contracts.py:57`, `:88`;
  the moldina-runner and rcsb-downloader pages).
- `6924b7f` put the words back ("…the v1 schema set of Stage 14: …") so A35 stays green; the
  pointer is the one stage id left on those pages.

## Proposed fix
`/amend-acceptance 4`: A35 checks that the row names the `contracts/<name>.v1.schema.json` file
and the consumer copy, and drops the "Stage 14" clause. Then the two words come off the pages.

## Correction 2026-12-27
Neither contract has a consumer copy: `tests/fixtures/contracts/` holds only `ligand-preparer`. The
amended A35 therefore checks the schema file and that it defines the page's Tools; a copy is not asked for.
