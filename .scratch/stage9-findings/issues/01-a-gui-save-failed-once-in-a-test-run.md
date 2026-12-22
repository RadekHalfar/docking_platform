# A GUI save failed once in a characterisation run, and not again

Status: closed (R9, `40d7f17`: the same root as stage12b-findings/02, a bundle rename Windows refused while busy; it now retries. Reopen if it recurs.)
Found in: Stage 9 design, 2026-12-07, by the acceptance-author on the Windows host.
Severity: unknown. If real, a user's save fails with an error and works when repeated; no data is lost.

## Evidence
- One GUI save in `tests/characterization/9` failed in the first run. Six reruns of that group and
  150 direct saves passed. The failure text was not captured.
- Suspect (unverified): `save_results_bundle` renames the staging folder with a plain
  `Path.rename` (`services/llm_orchestrator/interactive_session.py`). Windows can refuse a rename
  for a moment while another process (antivirus, indexer) holds a file. `common/file_io` retries
  its own replaces for that reason (`_retry_while_busy`); this rename does not.

## Recommendation
When it fails again, read the printed save text. If it is "Could not write bundle" with a
PermissionError, use the same retry for the bundle's renames.

## Comments
- 2026-12-07: a second one-off, cause not captured:
  `test_a_first_run_that_was_interrupted_can_be_run_again` (`tests/acceptance/9`) failed once against
  a scratch implementation, then passed in 6 group reruns and 3 full runs. It also saves through the
  GUI. 411 direct saves on the unchanged code all succeeded.
