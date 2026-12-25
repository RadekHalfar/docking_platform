# A stale pose file can count as this run's poses

Status: fixed in Stage 24 (2026-12-25)
Severity: low
Found in: review R11 (R11-3), 2026-12-23, by reading the code.

## Evidence
`services/moldina_runner/__init__.py` judges a unit's poses by `os.path.exists` and
`os.path.getsize` alone (`:1158,1163`, reason text in `_missing_poses_reason:498-507`), and
`{id}_out.pdbqt` is never removed before the process runs. A second dock into the same
`output_dir` therefore cannot tell "Moldina wrote these poses" from "Moldina wrote nothing and an
earlier run's file is still here".

If Moldina exits 0 printing a Mode table but writes no new file -- a full disk is the cheap case --
the earlier run's poses are reported as this run's, and the entry's `checksum` describes the old
file. Both runs would have to be in one `output_dir`, which the per-run claim (`_claimed_output_dir`)
allows once the first run has ended.

## Recommendation
Delete the unit's output path before the process starts, so an absent file after a zero exit is
always this run's missing output.
