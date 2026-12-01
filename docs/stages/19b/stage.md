# Stage 19b — D: docs pass

Status: NOT STARTED

Kind: **defect** · Module: M4 · Closes: R0-50, R0-51, R0-52, R0-94, R0-96
(`.scratch/r0-baseline/issues/07-stage-d-installer-scripts-docs.md`)

## Goal
Make every document describe the code as it is after Stages 1–19, and move every open item out of a
code comment into its one proper home (G4).

## Scope
- In: the named docs defects and each docs-auditor item individually; the open items currently
  living only as code comments ("NOTE (known limitation)", "known design debt", the `FileLock`
  stale-lock remark) moved to the issue tracker or Future Work, and history wording removed from
  comments; a `docs-auditor` pass over the whole repo as the check.
- Out: `docs/install.md` and `docs/security.md` (Stage 1); the installer and scripts (Stage 19).

## Exit criteria
Each item below is corrected and named in the close report:
- R0-50: `docs/LLM_ORCHESTRATION.md:630-631` describes `formats` as the RCSB download format dict,
  and says visualize always writes all three pose formats.
- R0-51: the four links to a root `CHANGELOG.md` resolve — either the file is restored at the root
  (where the no-history rule sends history) or all four links point at `docs/archive/`.
- R0-52: the suite's documented state matches reality, and `MCP_SERVER_THREADS`,
  `MCP_HEALTH_RESERVE_THREADS`, `MOLDINA_WSL_DISTRO`, `MOLDINA_PATH` and the native-run `MCP_*_URL`
  set are documented (cross-checked against Stage 1's `docs/install.md`).
- R0-94, item by item: D-05 (`installer/dist/` vs `dist/`), D-07 (stale test counts), D-09 to D-14
  and D-16 to D-18 (error strings that do not exist, `basicConfig` location, the README tree's six
  missing modules, `script-runner` starting the stack despite "no services", `SERVICE_HOST` ignored
  by script-runner URLs, stale help and comments — `--llm-endpoint` default, "Register the X tool",
  Moldina "compiled from source", the `config.py:31` history comment, `docker-compose` v1), D-20
  (`compare` usage), plus the missing `triage-labels.md`, `CACHE_DIR` ignored by the Moldina runner,
  and the undocumented service CLI flags. The close report lists each D-number with what changed.
- R0-96: `grep` for "known limitation", "design debt" and Phase/Stage references in source comments
  finds nothing outside the issue tracker and the archive; each item found has a row in the issue
  tracker or Future Work.
- A `docs-auditor` run over the whole repo reports clean on every item above, and anything new it
  finds is triaged into the issue tracker rather than fixed silently.

## Real-data example
Follow `docs/install.md` and `README.md` from a clean checkout on this host, doing exactly what they
say: the stack comes up, the documented commands run, and every documented env var takes effect.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/19b/` — the mechanical ones
  (links resolve, documented env vars exist in code, no history wording in comments) as tests
- Characterisation: not needed (documentation)
- Port contract suite: not needed
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
