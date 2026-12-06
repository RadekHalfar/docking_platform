# Stage 22 — D8: `StructureSource` port for RCSB

Status: NOT STARTED

Kind: **structural** · Module: M1 · Closes: R0-45
(`.scratch/r0-baseline/issues/02-stage-a-chemistry-output-integrity.md`); answers R0-79's trigger if
the names come cheap

## Goal
Give RCSB (A4 true external) a port with a fake, so search, download and cache behaviour can be
tested offline instead of by patching `requests` inside the module.

## Scope
- In: a `StructureSource` port (search, fetch structure, fetch component), one real adapter over
  the RCSB APIs, an in-memory fake with recorded fixtures, typed errors, and a contract suite both
  pass; `rcsb_downloader` using the port; its tests stopping patching `requests`.
- Carried in from R3 (R3-25, owner 2026-12-06): the component-ID shape check
  (`_is_probable_chem_comp_id`, copied in `nlp_orchestrator.py` and `rcsb_downloader`) moves
  behind the port and is imported by both.
- Out: changing download or cache behaviour (Stage 4 did that); fetching proper component names
  (Future Work R0-79, unless the port makes it a one-liner).

## Exit criteria
- The contract suite passes for the fake and, in the live tier, for the real adapter.
- No test patches `requests` inside `rcsb_downloader` (asserted by a grep test).
- Search, download and cache paths are testable offline; errors are typed, not raw
  `requests` exceptions.
- Characterisation tests of the service's tool replies stay green, including Stage 14's contract
  examples.
- `docs/architecture.md`'s port table lists `StructureSource` with its category, adapters, fake
  and suite.

## Real-data example
`search_ligands("urea")` and `download_structures(["6LU7"])` through the real adapter against RCSB
return what they do today; the same calls through the fake return the recorded fixtures with no
network access (asserted by blocking sockets in the test).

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
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/22/`
- Characterisation: needed — `tests/characterization/22/` over the service's tool replies
- Port contract suite: needed — `tests/contract/22/` (`StructureSource`: fake plus live adapter)
- Eval set: not needed

## Close report

## Acceptance findings

## Delivered
