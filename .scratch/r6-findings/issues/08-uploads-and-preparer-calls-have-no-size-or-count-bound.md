# Uploads and preparer calls have no size or count bound

Status: open (needs triage)
Severity: low (denial of service by a GUI client or a secret holder)
Found in: review R6, 2026-12-17 (security pass, N5).

## Evidence
- GUI uploads (`ui_nice/setup_tab.py`) have no `max_file_size` and are read whole into memory;
  the `accept=` extension filter is client-side only.
- `prepare_ligands` and a non-co-dock `run_docking` have no ligand-count cap beyond the 8 MiB body,
  and a multi-record SDF expands without bound.
- Only moldina-runner has an `on_timeout` stop hook; the preparers' handlers keep running past the
  tool timeout and hold their threads.
- Side note: a deeply nested JSON body raises `RecursionError`, which escapes `except ValueError`
  in `common/mcp_base.py` `_answer` and is answered 500 / -32603 with a traceback in the log
  rather than -32700 (bounded by the body limit; auth runs first).

## Recommendation
`max_file_size` on `ui.upload`; a ligands-per-call cap as `MAX_CO_DOCK_LIGANDS` does, and a
molecules-per-SDF cap; catch `RecursionError` with the JSON parse error.

## Comments

Review R10 (2026-12-22): still open on the GUI side and now an owner decision (R10-20,
`docs/reviews/R10-2026-12-22.md`). Uploads have no `max_file_size` or `max_files` and are read
whole into memory (`ui_nice/setup_tab.py:162-177,479`), and the `ui` service has no
`deploy.resources` (`docker-compose.yml:287-350`), which makes `docs/security.md:83` false for it.
Recommended with the other caps in R12, in one pass over every service.
