# Five-character RCSB component ids are rejected as invalid

Status: open (needs triage)
Found in: `/plan-stage 4` research, 2026-12-03.
Severity: medium. A real ligand cannot be downloaded by its id, and name resolution can pick an
id that the download step then refuses.

## Evidence
`RCSBDownloader._is_probable_chem_comp_id` accepts `[A-Za-z0-9]{1,4}`, and `download_ligand`
refuses anything else with `ValueError("Invalid ligand ID")`. The RCSB search for "urea" on
2026-12-03 returned `A1I98`, `A1CP8` and `A1IGN` among its top hits, because the wwPDB issues
five-character ids now that the three-character space is exhausted.

## Options
Accept 1–5 alphanumerics, which keeps the URL injection guard the check exists for, and check
that `sanitize_filename` and the name-vs-id heuristic in `download_structures` still behave.
Note that "urea" itself is four letters and would still be treated as an id. Stage 4's 404
fallback covers that case.
