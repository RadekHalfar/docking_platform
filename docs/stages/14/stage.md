# Stage 14 — C4: interchange contracts

Status: NOT STARTED

Kind: **structural** · Module: M1 · Closes: R0-46, CF-6, CF-7 · Run with `/define-contract`

## Goal
Assemble the contracts an L3 system owes — the six MCP tools, the authenticated JSON-RPC envelope,
the job-folder tree and the saved bundle — each with a schema, examples and a compatibility policy,
from the result-field sections Stages 2, 3, 4, 9 and 13 already wrote.

## Scope
- In: all seven contract files in Part 2 — `mcp-envelope.md` (including the shared-secret header
  Stage 13 added), `rcsb-downloader.md`, `ligand-preparer.md`, `protein-preparer.md`,
  `moldina-runner.md`, `job-folder.md` and `saved-bundle.md`; executable examples each producer and
  consumer is checked against; completing the `tools/list` `returns` declarations (D-15); the
  required result fields earlier stages added (`preparation_version`, `charges`, `ph_applied`, the
  terminal progress state, the run record).
- Carried in from R3 (R3-20, owner 2026-12-06): one Workflow-results reader
  (`read_results(job_dir, *, strict)` plus typed accessors) that the comparator, the Sessions
  listing, the Step-outcome reader, the save gate, Load and the CLI use, written with
  `job-folder.md`; today seven modules spell `workflow_results.json` with three tolerance policies.
- Out: changing tool behaviour (earlier stages); the compatibility review itself (X1).

## Exit criteria
- Each of the seven contract files names producer, consumers, format, version, location and
  compatibility policy, and carries at least one request and one response (or file) example.
- The examples run as tests in the `contracts` tier: every producer's real reply validates against
  its schema, and the consumer code paths are exercised with the example payloads.
- `tools/list` declares complete `returns` for all six tools, matching the contracts.
- The job-folder contract covers the whole tree — `workflow_manifest.json`, `checkpoints/`,
  `workflow_results.json`, `docking_progress.json`, `job.log`, the Stage 9 run record,
  `docking_box.json`, the per-run files (`center.txt`, `parameters.txt`, the stop flag) and
  `docking_results/*_moldina_output.log` — each with its writer, its readers and its mount-path
  mapping; `saved-bundle.md` covers `metadata.json`, `docking_box.json`, the poses and the results
  snapshot.
- Every reader tolerates an unknown key added to each file, asserted per file.
- The envelope contract states that requiring or removing authentication is a major version needing
  a compatibility review.
- `docs/architecture.md` links the contracts; `docs/API.md` agrees with the envelope contract,
  including the secret and the error codes.

## Real-data example
A real Workflow in a throwaway stack: every file in its job folder validates against
`job-folder.md`'s schemas unchanged, a saved bundle from it validates against `saved-bundle.md`, and
each tool's real reply validates against its own contract.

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/14/`
- Characterisation: not needed (documents plus schema checks; no behaviour change)
- Port contract suite: the contract examples in `tests/contract/14/`, run against producers and
  consumers
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
