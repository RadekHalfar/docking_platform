# SDF records RDKit cannot read vanish without a word

Status: fixed in Stage 24 (2026-12-25): ids and molecule_index are file positions, and every unreadable record is reported
Severity: medium
Found in: review R11 (R11-2), 2026-12-23. Found by both reviewers, by reading the code (RDKit is not
on the host, so it was not reproduced).

## Evidence
`_read_sdf_records` (`services/ligand_preparer/__init__.py:171-172`) keeps only the records RDKit
parsed and counts nothing else. A record RDKit cannot sanitise therefore disappears with no entry in
`errors`, and the batch still reports `ok`:

- a three-record SDF whose second record is unreadable yields ids `<stem>_1` and `<stem>_2` for
  records **1 and 3**, `molecule_count: 2` and `errors: []` -- so the caller reads record 3's
  results under the label of record 2;
- a two-record SDF with one bad record is treated as a single-molecule file and takes the file's
  stem as its id.

`tests/test_ligand_preparer.py:335-352`
(`test_prepare_ligands_from_file_skips_unparseable_records`) asserts the skipping as intended, which
is why this is not a fix inside a review.

Against Q1 ("no tool reports success for output its own validator would reject"): the file's own
record count and the reply's disagree, and nothing says so.

## Recommendation
Count the supplier's `None`s and return one `errors` entry each, carrying the original record index,
so the ids keep naming the record they came from. Needs `/amend-acceptance 3`.
