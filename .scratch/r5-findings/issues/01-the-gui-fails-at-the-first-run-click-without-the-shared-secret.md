# The GUI fails at the first Run click without the shared secret

Status: fixed in Stage 16 (`1764480`), awaiting acceptance at R6
Severity: medium

## Evidence
A GUI process started by hand without `MCP_SHARED_SECRET` starts and serves its pages. The failure
comes at the first Run click: `start_job` has already created the Job folder, then
`ui_nice.app.tool_services()` raises `ConfigError` (a `ValueError`) from inside `bridge_factory()`,
which `ui/core/run_control.py:74` calls outside `_start`'s `try`. So the click leaves an orphan Job
folder holding only its Parameters, the exception escapes the NiceGUI handler, and no inline error
names the variable.

Compose always passes the secret, so only a run started by hand is affected. The documentation now
says to export it (R5-2, commit `93ab307`).

## Recommendation
Decide between the two in Stage 16, which owns the GUI's credential surface:
- check the adapter at GUI startup and fail fast, as the CLI does (this contradicts Stage 13's
  approved decision that the GUI builds the adapter lazily, so that design would need amending); or
- catch `ConfigError` in `_start`, discard the Job and return an `Outcome` error naming
  `MCP_SHARED_SECRET` (this widens what `run_control` catches, which its docstring narrows on
  purpose).

## Links
`docs/reviews/R5-2026-12-15.md` (R5-5, Owner decisions)

## Comments
- 2026-12-16, Stage 16: Run, Redock and the box picker's Load build the tool-call adapter before
  anything is written. A missing secret is refused inline, naming `MCP_SHARED_SECRET`, and no
  Job folder is made (`ui/core/run_control._new_bridge`, `ui/core/box_picker`). Covered by A19.
