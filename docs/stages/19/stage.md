# Stage 19 — D: installer, build and example scripts

Status: NOT STARTED

Kind: **defect** · Module: M4 · Closes: R0-37, R0-38, R0-39, R0-90, R0-91, SEC-04 and R0-83's
installer and script test gaps
(`.scratch/r0-baseline/issues/07-stage-d-installer-scripts-docs.md`)

## Goal
A first run should work on the three platforms the installer claims, and the build and example
scripts should fail when the thing they ran failed.

## Scope
- In: `installer/` — the macOS download chosen from `platform.machine()`, the Linux docker-group and
  Windows PATH conditions reported from the real stderr instead of "daemon did not start", a
  boundary catch instead of a raw traceback, the Windows launcher written with correct newlines and
  carrying `-f <compose file>`, and the Linux Docker script downloaded into a fresh `mkdtemp()` 0700
  and executed as the bytes that were checked (SEC-04); `docker_build.sh`/`.ps1` — a failed build
  counted as a failure, the base image built first, the summary printed under `set -e`; the example
  scripts updated to the current result schema and exiting non-zero on failure (or deleted).
- Out: the docs pass (Stage 19b); image pinning (Stage 18); publishing installer binaries.

## Exit criteria
- `installer/install.py` picks the right Docker download for arm64 and x86_64 macOS, and reports
  "add your user to the docker group" / "restart your shell so docker is on PATH" instead of a
  60-second timeout, with tests over each OS branch (`install_docker`, `start_docker_daemon`,
  `open_browser` and the timeout paths).
- The Linux path downloads into a fresh private directory and executes the checked bytes; no fixed
  `/tmp` name is used (asserted, including the pre-created-file case).
- An `install_docker` failure surfaces as a message naming the step, not a traceback.
- The Windows launcher is byte-correct (no `\r\r\n`) and includes `-f <compose file>`.
- `docker_build.sh --service ui` builds `base` first and prints its summary; `docker_build.ps1
  -Parallel` returns non-zero when any build fails and stops on a failed base image — both asserted
  with a stubbed `docker` on the real scripts.
- Both example scripts run green against a throwaway stack and exit non-zero on a failure (or are
  deleted, with the README's references removed).
- Every branch runs for real as far as it can: the Linux and Windows branches are exercised in a
  container or VM up to the Docker check, and any step that genuinely cannot run there is listed by
  name in the close report with the reason, rather than covered by a blanket "dry run".

## Real-data example
`docker_build.sh --service ui` from a clean checkout builds `base` then `ui` and prints the summary;
the installer, run in a clean Linux container, reports the docker-group condition instead of a
timeout, and its Windows launcher output opens the stack when run.

## Design
### Approach
### Public interface (used by the acceptance checks)
### Slices, ports and adapters touched (A4 category for each dependency)
### Level check (does this stage fire an A0 trigger?)
### Data shapes and contract changes
### Files
### Test seams (unit, contract/integration, live, evals)
### Dependencies added (with reasons)
### Risks and open questions

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/19/`
- Characterisation: needed — `tests/characterization/19/` over the installer's steps and the build
  scripts with a stubbed `docker`, excluding the named defects
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
