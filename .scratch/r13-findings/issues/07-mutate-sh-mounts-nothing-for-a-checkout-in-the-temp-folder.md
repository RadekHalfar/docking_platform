# `tools/mutate.sh` mounts an empty folder for a checkout under the Windows temp folder

Status: open
Severity: low (developer tool; the run stops at once and changes nothing)
Found in: review R13, 2026-12-26 (R13-32).

## Evidence
Git Bash shows `%LOCALAPPDATA%\Temp` as `/tmp`, so in a clone there `$PWD` is `/tmp/...`. The script
passes `-v "$PWD:/src:ro"` with `MSYS_NO_PATHCONV=1`, so Docker gets the path unconverted and mounts
an empty folder of its own. The run then ends with `fatal: not in a git directory` (exit 128), which
does not say why. A checkout anywhere else is mounted correctly.

## Proposed fix
Mount `$(cygpath -m "$PWD")` when `cygpath` exists, and stop with a clear message when `/src` holds no
`tools/mutation.py`.
