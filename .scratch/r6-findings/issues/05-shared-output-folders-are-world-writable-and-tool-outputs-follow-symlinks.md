# Shared output folders are world-writable, and Tool outputs follow symlinks

Status: open (needs triage)
Severity: low (needs a second local user on a Linux host; Docker Desktop ignores the modes)
Found in: review R6, 2026-12-17 (security pass, N2).

## Evidence
- Job folders, `uploads/` and bundle folders are created 0o777 (`common/utils.py`
  `ensure_shared_directory`), uploads 0o666 (`ui/core/uploads.py`), with no sticky bit.
- Confinement resolves the argument paths once, before the handler runs; files a Tool then creates
  (`<id>_poses.sdf`, `<id>_out.pdbqt`, logs) are opened without refusing symlinks, so a link planted
  between `confine` and the open is followed (TOCTOU).
- The GUI's save-bundle `copytree`/`copy2` follows symlinks; the box picker reads the receptor path
  under `OUTPUT_BASE` without going through `results_view.job_file`.

## Recommendation
0o770 with a shared group (or 0o1777) for folders and 0o660 for files; `O_NOFOLLOW` (or an
`islink` check) for service outputs; `copytree(symlinks=True)` or skip links in bundles; read the
box-picker receptor through `job_file`; name the local-user and symlink case under "What
confinement does not do" in `docs/security.md`.

## Comments

Review R10 (2026-12-22): the GUI half is now split. The `/files` download no longer re-opens by
path — it streams from the descriptor its confinement check opened, with `O_NOFOLLOW` and a
regular-file check (`ui/core/results_view.open_job_file`, commit `1a3f0d7`), so the route can no
longer be made to serve the stored LLM key or `MCP_SHARED_SECRET`. The box picker still reads the
prepared receptor by path, following symlinks (`ui_nice/box_picker_panel.py:149` via
`ui/core/box_picker.py:227-228`): route it through `open_job_file` too. The folder modes, the Tool
outputs and the bundle `copytree` are unchanged and still belong to the service side.
