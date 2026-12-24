# Characterisation 14's failed-run rows dock a box the user did not type

Status: ready-for-agent (spec amended 2026-12-24 by `/amend-acceptance 14 12 6b`; waits for the re-freeze `/approve-stage 14 12 6b`)
Severity: medium (four frozen rows of a done stage are red while Stage 23's A25 is green; neither can change without the owner)
Found in: Stage 23, 2026-12-24, full host suite after slice 5 (the box-number rule).

## Evidence
- `tests/characterization/14/test_14_results_readers_unchanged.py::test_cli_rereads_the_results_after_a_failed_run_and_falls_back_to_an_empty_failed_result[valid, missing, corrupt, unknown]`
  sends the request `"dock MK1 into 1HSG"` with an LLM reply whose `PARAMETERS` hold
  `center: [1.0, 2.0, 3.0]` and `box_size: [20.0, 20.0, 20.0]`, and asserts the run went ahead
  (`orchestrator.runs == 1`).
- Stage 23 EC5 / A25 (frozen): "A reply whose `center` or `box_size` holds a number the user's
  text does not, sign included, has that box dropped". The request types no box (the `1` of
  `1HSG` never counts), so the box is dropped, the CLI's hybrid clarification asks for the centre,
  and the row's `FakeLLMClient` has no reply left: no run, `runs == 0`.
- The acceptance author's list of rows Stage 23 owes (amended 2026-12-24) does not name
  characterisation 14, so this one was missed.

## Proposed fix
`/amend-acceptance 14`: type the box in the row's request, e.g.
`"dock MK1 into 1HSG at 1 2 3 with a box of 20 20 20"`. The row is about what the CLI rereads
after a run that raised, not about the box, so its intent is unchanged.
