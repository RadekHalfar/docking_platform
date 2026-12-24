# Two Sessions can run on one Job, and the services-list check is not atomic

Status: closed by Stage 23 (`1af93bb`: an OS lock on `.run.lock` in the Job folder refuses a second run, taken before the services-list check)
Severity: low (needs two Sessions running the same Job at once)
Found in: review R6, 2026-12-17 (R6-6, stage-reviewer).

## Evidence
- `execute_workflow` runs `check_services_list` over `earlier_steps(job_dir)` before `begin_run`
  and without the results lock (`services/llm_orchestrator/orchestrator.py`, `check_services_list`
  call; `services/llm_orchestrator/workflow_results.py` `earlier_steps`).
- `begin_run` (`workflow_state_manager.py`) appends a run without checking for one still `running`.
- Run A lists `[prepare_ligands]` on a Job with no `dock` result and passes the check; run B then
  writes a `dock` result; A's merge leaves B's dock result stale, which the check exists to prevent.

## Recommendation
Refuse `begin_run` while another run of the Job is `running` (one Job, one run at a time), or
re-check the services list inside `merge_results` under the lock and log or refuse there.
