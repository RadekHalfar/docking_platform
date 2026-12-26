# Uploads and preparer calls have no size or count bound

Status: open (the upload half is fixed by Stage 23, `e6978e6`: `ui/core/upload_limits.json` bounds a file's size and a drop's count; the preparer calls and the `ui` service's resource limits remain)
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

## Comments
- 2026-12-23, review R11: three more unbounded inputs belong to this issue, all reachable only with
  the shared secret. `box_size` has no upper bound at all (`common/docking_box.py:35-40` says so),
  and Moldina's grid memory grows with the box volume, so `[1e6, 1e6, 1e6]` should drive the runner
  into its 8 GB limit (not demonstrated: the binary was not run). `download_structures.ligand_ids`
  has no count cap, and each entry is one RCSB GET plus possibly a search
  (`services/rcsb_downloader/__init__.py:412-475`). `prepare_proteins.protein_paths` has no count
  cap either (`services/protein_preparer/__init__.py:625`). The RCSB search also asks for every hit
  and caches it for the life of the process (`.scratch/r11-findings/issues/04`).
- 2026-12-26, review R13: `ui_nice/setup_tab.py:477` reads every dropped file into memory before
  `save_uploads` checks its size, so the server-side limit bounds what is written, not what is held.
  Whether NiceGUI's own `max_file_size` stops a hand-made POST earlier is unverified.
