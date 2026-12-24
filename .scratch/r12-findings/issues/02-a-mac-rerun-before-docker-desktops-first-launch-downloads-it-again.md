# A macOS re-run before Docker Desktop's first launch downloads it again

Status: open (needs triage)
Severity: low
Found in: review R12 (R12-31), 2026-12-24, by reading the code.

## Evidence
`docker_problem` (`installer/install.py`) has a Windows case for "installed, but this shell has no
`docker` on PATH yet" and no macOS equivalent. After the installer has copied `Docker.app` into
`/Applications` but before Docker Desktop's first launch has put the CLI on PATH, a re-run finds
no `docker`, so it downloads and copies the ~600 MB DMG again.

## Recommendation
When `/Applications/Docker.app` exists and `docker` is not on PATH, say "open Docker Desktop once,
then run the installer again" instead of installing. A unit test through `tests/installer_fakes.py`.
