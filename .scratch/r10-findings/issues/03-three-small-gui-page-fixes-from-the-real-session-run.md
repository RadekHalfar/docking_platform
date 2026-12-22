# Three small GUI page fixes from the real Session run

Status: open (needs triage)
Severity: low (cosmetic; no wrong result)
Found in: review R10, 2026-12-22 (`docs/reviews/R10-2026-12-22.md`, R10-49).

## Evidence
Driving one real Session through the GUI in a headless browser (1600 px, no console errors beyond
WebGL warnings) showed:
- the "Session name (optio…" label is truncated;
- Results "Other Files" lists internals: `current_docking_run.json`, `docking_progress_*.json` and
  the `rev_*` parameter checkpoints;
- `docs/GUI_GUIDE.md` does not say that the default input mode is Local Files.

## Recommendation
One GUI polish slice: shorten the label, filter the internals out of "Other Files", and add the
default input mode to the guide.
