# Stage 17 — F2: path confinement and input bounds

Status: NOT STARTED

Kind: **defect** · Module: M1 (confinement) and M3 (markdown escaping) · Closes: SEC-02's
confinement half (its authentication half shipped in Stage 13), SEC-05, SEC-08, R0-56, R0-57
(`.scratch/r0-baseline/issues/06-stage-f-security-hardening.md`)

## Goal
A caller that reaches a tool service must not be able to write outside the Job folder it was given,
and a path or name coming from a result, an upload or an LLM must not be able to point anywhere
else.

## Scope
- In: one path-confinement helper in `MCPServer` applied to `save_dir`, `output_dir`,
  `receptor_path` and `ligand_paths`; `from_container_path` resolving and refusing paths outside
  `local_root`;
  `sanitize_filename` as an allow-list and `validate_pdb_id` as `^[0-9A-Za-z]{4}$`; `ligand_folder`
  limited to allowed roots with a file-count cap; markdown escaping for LLM-extracted IDs, upload
  names, exception text and `first_error`, with NiceGUI's sanitising pinned by a test.
- Out: credentials and Host checks (Stage 16); the shared secret (Stage 13, so the envelope contract
  is written with it); supply chain (Stage 18).

## Exit criteria
- A `tools/call` naming a path outside its Job folder is refused by every tool (parametrised over
  the four services and the four path arguments), and nothing is written — even when the caller
  presents a valid shared secret, so confinement does not depend on authentication.
- `from_container_path` returns `None` for a `..` path escaping the root, and the results viewer
  refuses to read a file a result JSON names outside the Job folder.
- `a/b` and `a_b` no longer collide; `:` and NUL are rejected; a non-ASCII "PDB ID" is rejected.
- A `ligand_folder` outside the allowed roots is refused, and a folder with more files than the cap
  fails with the count named.
- Hostile markdown in an ID, an upload name or an error body renders as text, asserted in a
  GUI-tier test that also pins NiceGUI's sanitising behaviour.
- `docs/security.md` records the confinement rule, and SEC-02's row moves from "open" to "closed".

## Real-data example
Against a throwaway stack: a crafted `tools/call` with `output_dir` pointing at another Job folder
is refused and that folder is untouched; a real Workflow with a ligand folder of 8 files still runs.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/17/`
- Characterisation: needed — `tests/characterization/17/` over `path_utils`, `utils`,
  `file_utils` and the services' argument handling, excluding the named defects
- Port contract suite: `tests/contract/17/`, which imports Stage 13's tool-call suite as a
  parametrised base and adds the refusal cases; Stage 13's frozen suite is not edited
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
