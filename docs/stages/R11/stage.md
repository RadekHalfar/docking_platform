# Stage R11 - Review: M1 tool services (Tier 3)

Status: NOT STARTED

Tier: 3 - Module gate for M1 tool services:
the four services (`rcsb_downloader`, `ligand_preparer`, `protein_preparer`,
`moldina_runner`) plus `common/mcp_base`, `common/mcp_client`, `common/pdb_geometry`,
`common/docking_algorithm`, `common/docking_stop`, `common/schemas`.
Covers every stage that touched it: 2, 3, 4, 5, 13, 14, 17, 21, 22. Target range: recorded when it runs.

## Goal
The module's acceptance gate: re-verify that every earlier review's findings about this module
still hold against the finished code, and that the module works end to end as a whole.

This is the gate that decides whether the scientific output can be trusted.

## Scope
- In:
  - the four services and the MCP base
  - the Stage 14 contracts re-checked against the finished code
  - the validation harness re-run
  - the `StructureSource` port and the Pose table parser
  - every R1-R8 and X1 finding that named these files, re-checked
  - a security pass over the services
- Out: the orchestrator (R9), the front ends (R10) and the tooling (R12).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner; a clean pass is
  reported as clean (G5).
- Every earlier finding touching this module re-verified against the finished module, each marked
  holds / fixed / superseded.
- Q1 demonstrated: `-m validation` re-run by the reviewer, all three complexes within 2.0 A, affinities inside the Stage 5 tolerance, and any drift explained with its number.
- Q5 demonstrated: the reviewer's own path-escape probes refused, with and without a valid shared secret.
- Every contract validated against the finished services' real replies.
- Mutation testing on this module's changed files, with surviving mutants listed.
- The module declared done, or the remaining gaps named as stages in the plan.
- Method: `development_process_rules.md` section 4, Tier 3, with a second-model pass.

## Real-data example
The three validation complexes re-docked end to end in a throwaway stack, plus one real multi-ligand batch, with every tool reply validated against its contract.

## Design
### Approach
### Risks and open questions

## Spec tests
None: a review stage has no acceptance folder.

## Close report

## Acceptance findings

## Delivered
