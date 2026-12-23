# Stage 24 - M1 hardening (scientific integrity and the envelope type check)

Status: NOT PLANNED (waiting on R11's owner decisions R11-1..R11-4)

## Goal
Close the gaps review R11 found in M1 (the tool services) that need a planned stage, so that
M1 can be declared done (`docs/reviews/R11-2026-12-23.md`, verdict).

## Scope
- In (R11's owner decisions, each still to decide):
  - R11-1: the envelope checks argument names but never the declared `type`, so a string
    arrives where a list is declared (`ligand_ids: "MK1"` fetches the components `M`, `K`, `1`).
    An envelope-wide check widens the `-32602` cases `contracts/mcp-envelope` documents, so it
    needs a minor contract version and a compatibility review.
  - R11-2: the docking box is never checked against the receptor's coordinates, so a box that
    contains no receptor atom docks into empty space and still reports an affinity (Q1).
  - R11-3: a dock with an empty `ligand_paths` fails with a message that names nothing, and the
    branch meant to report it is unreachable.
  - R11-4: SDF records RDKit cannot read are dropped from a conversion with no `errors` entry,
    and the ids of the records after the bad one shift (Q1).
- Out: the orchestrator and state (Stage 23), the front ends (R10's gaps), tooling and images (R12).

## Exit criteria
Set by /plan-stage 24.
