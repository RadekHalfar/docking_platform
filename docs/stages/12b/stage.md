# Stage 12b — Copies of a ligand dock

Status: NOT STARTED

Kind: **feature** · Modules: M1 (docking runner) and M2 · Requested by the owner 2026-12-08, while
Stage 12 was designed

## Goal
"Dock 6lu7 with two ATP" docks two copies of ATP. Today the LLM prompt and the docs ask for
`['ATP', 'ATP']`, and the docking runner refuses it as a duplicate.

## Scope
- In: what copies mean for a run, in preparation, docking, results and Comparison; lifting Stage 12's
  refusal of repeated `ligand_ids`.
- Out: anything else about multi-ligand docking.

## Exit criteria
To be written by /plan-stage 12b, after this question for the owner: do copies dock *together* in one
box (what Moldina's multiple-ligand docking is for), or as independent repeats of the same docking?
It changes the `run_docking` contract, so it comes before Stage 14.

## Real-data example
"Dock 6lu7 with two ATP" through the CLI completes, and the results show both copies.

## Design

## Spec tests (written by the acceptance-author, frozen at approval)

## Close report

## Acceptance findings

## Delivered
