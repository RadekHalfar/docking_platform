# An existing install keeps its GUI settings in cache/ until the installer runs

Status: resolved (2026-12-27: the file was moved when the live stack was recreated)
Severity: low (one-off upgrade step)
Found in: Stage 16 build, 2026-12-16.

## What changed
The `ui` container now mounts `./ui_settings` (and no longer the repository root or `./cache`), and
`DOCKING_PLATFORM_SETTINGS_FILE` points there. A live stack recreated from the new
`docker-compose.yml` starts without the old `cache/.docking_platform_settings.json`: the GUI opens
with the `.env` defaults, and any remembered key stays readable in `cache/`.

## What to do
Run the installer once (`python3 installer/install.py`), or move the file by hand:
`mkdir -p ui_settings && mv cache/.docking_platform_settings.json ui_settings/`. The installer
never overwrites a file already in `ui_settings/`. On Linux, `ui_settings/` must be writable by uid
1000 (the GUI's user) when the host user is another uid. If you reach the GUI by a name other than
localhost, add it to `DOCKING_ALLOWED_HOSTS` in `.env`.

## Comments
2026-12-27: the installer's `move_settings_file` moved the file to `ui_settings/`, none is left in
`cache/`, and the recreated GUI reads it from there.
