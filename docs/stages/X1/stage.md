# Stage X1 — Cross-module compatibility review

Status: DONE (2026-12-15), carried by R5 and accepted with it

R5, the review that ends the batch of Stages 13 and 14, runs this stage's scope and exit criteria by
the compatibility-review method and writes its findings to
`docs/reviews/compat-orchestrator-services-<date>.md`; see `docs/stages/R5/stage.md`, "Compatibility".
This file keeps the scope R5 works from. The rule below about later breaking contract changes stays:
such a change gets its own `/compat-review`.

Tier: compatibility (owned by no single module) · Covers: all seven contracts — the six tool
contracts, the authenticated JSON-RPC envelope, the job-folder tree and the saved bundle — as
Stages 2, 3, 4, 9, 13 and 14 left them, against both sides.
Target range: recorded when it runs. Run with `/compat-review`.

## Goal
Answer "do both sides still agree": every producer sends what its contract promises, every
consumer accepts it, and the job folder written by one container reads correctly in the others
despite the different mount paths (CF-7).

## Scope
- In: each tool's real reply against its schema; the orchestrator's requests against each tool's
  declared arguments, including the shared-secret header; `tools/list` `returns` against the
  contracts; the job-folder tree written by the orchestrator and `moldina-runner` read back by both
  front ends through `common/path_utils`; a saved bundle read by the Results view, the Comparison
  and the viewer; the version and compatibility policy of each contract; unknown-key tolerance in
  both directions.
- Out: the internals of any one module (R5, R9, R10, R11, R12).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner; a clean pass is
  reported as clean (G5).
- Each of the seven contracts checked in both directions, with the check recorded per contract.
- The envelope's authentication requirement is confirmed consistent across the services, the port's
  adapter, compose, `.env.example`, the installer and `docs/API.md`.
- A real Workflow's job folder read by the GUI container and the CLI container, both resolving
  every path through their own mount (the R0 mount-mismatch class cannot recur silently).
- An unknown key added to each file is tolerated by every reader (asserted).
- A disagreement found here is fixed in the producing side's stage or scheduled as a new stage;
  the contract is not quietly relaxed.
- If a later stage makes a breaking contract change (a required field, a removed key, a filename or
  the authentication requirement), this review's close report states that a delta compatibility
  review is due for it; Stage 21's log-format work is the one already on the horizon.
- Method: `development_process_rules.md` §5.

## Real-data example
One real 6LU7 + multi-ligand Workflow in a throwaway stack: every tool reply validated live
against its contract, and the resulting job folder opened in both front ends.

## Design
### Approach
### Risks and open questions

## Spec tests
None: a review stage has no acceptance folder; Stage 14's contract examples are the executable
part.

## Close report

## Acceptance findings

## Delivered
