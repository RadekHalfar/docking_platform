# A download with nothing to download reports failed with no reason

Status: fixed in Stage 24 (2026-12-25): one rule for an empty request in all four services
Severity: low
Found in: review R11 (R11-5), 2026-12-23, by reading the code.

## Evidence
`download_structures` with no `protein_id` and no usable ligand id returns
`status: "failed"` with `failed_ligands: []` (`services/rcsb_downloader/__init__.py:499`) -- a
failure that names nothing -- and still writes `ligands_download_meta.json`. The ligand preparer
answers the same shape of request with `empty_request_error()`, which says what was missing.

GLOSSARY's **Partial** entry names an empty download as an exception that reports `ok`, which the
code has not done since the batch rule moved into `common/batch_status`; the glossary sentence and
this behaviour disagree, and so does the empty-dock case (`.scratch/stage12b-findings/issues/01`).

## Recommendation
Decide the empty-request rule once for all four services -- a named refusal, or `ok` with nothing
done -- then make the three tools and the glossary agree. The dock half needs
`/amend-acceptance 12b`, which is why this is the owner's call and not a fix inside the review.
