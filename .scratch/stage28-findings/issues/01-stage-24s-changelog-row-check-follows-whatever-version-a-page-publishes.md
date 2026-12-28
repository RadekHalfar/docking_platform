# Stage 24's changelog-row check follows whatever version a page publishes

Status: open
Severity: low (the page is correct; the check moves its own target whenever a page gains a version)
Found in: Stage 28 close, 2026-12-28, full host suite after the protein-preparer 1.4.0 commit.

## Evidence
- `tests/acceptance/24/test_stage24_sdf_records.py::test_the_two_remaining_pages_get_their_minor_row_for_the_empty_request_rule[protein-preparer]`
  reads the changelog row of the **latest** version the page publishes and requires it to mention
  the empty-request rule (`empty|nothing`).
- Stage 24 wrote that rule into protein-preparer 1.3.0's row, where it is true. Publishing 1.4.0
  for this stage's two additive fields moved the check's target to the new row, which is about the
  fields, and the check failed:
  `1 failed, 9269 passed, 189 skipped, 267 deselected in 1316.79s`.
- Fixed truthfully in this stage's own prose (`8bc6f35`): 1.4.0's row now also says what stays as
  it was, including that an empty request still returns an empty result. The sentence is accurate,
  so the check is green again (`9270 passed`).

## Proposed fix
`/amend-acceptance 24`: the check reads the row of the version that introduced the rule (1.3.0 for
protein-preparer, the matching version for the other page) instead of the newest row. Until then,
every future minor version of these two pages has to repeat Stage 24's rule in its own row, which
is the kind of history the docs rule keeps off the pages.
