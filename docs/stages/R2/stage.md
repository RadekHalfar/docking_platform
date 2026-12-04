# Stage R2 - Review: Stages 4-6 (Tier 2)

Status: DONE (2026-12-04)
Accepted 2026-12-04 (owner, `/accept-stage R2 accepted`, no findings)

Design approved 2026-12-04 (owner, no changes requested).

Tier: 2 - Covers: Stages 4, 5, 6 - Target range: R1's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the docking runner, the validation harness and the file-I/O layer together: can any run still end without a terminal state, is the 2.0 A criterion honestly measured,
and does the locking hold under real concurrency.

## Scope
- In:
  - the exit criteria and spec tests of Stages 4-6
  - the concurrency claims re-tested independently: the reviewer writes its own threaded case rather than trusting the stage's
  - the validation harness read for ways it could pass without proving anything (fixture poses, a silently skipped complex, a tolerance that swallows every drift)
  - the architecture pass
- Out: the front ends (R3); ports and contracts (R4, R5).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - one `-m validation` run, with its RMSD and affinity numbers and its wall-clock time quoted (Q1, Q7)
  - host tier, chemistry tier, `lint-imports`, ruff, mypy, and mutation testing on the changed files
- Method: `development_process_rules.md` section 4.

## Real-data example
none: review stage, no new behaviour.

## Design
Run by `/review-stage R2 tier2`, which opens the work item, so fixes for findings triaged as
fixed can be committed in this stage.

### Approach
- **Target:** `7ad0c6c` (`stage-R1-start`, R1's recorded end commit) to the commit `HEAD` points
  at when `/review-stage R2` starts. Starting at R1's end commit and not at `stage-R1-done` is
  deliberate. R1's 15 fix commits landed after R1's own target, so no independent pass has read
  them yet. The range also covers the fixes accepted between stages (`fix-status-page`,
  `fix-run-docking-tuples`); their devlog entries are part of the spec. The report records the
  start and end commits.
- **Mode: full.** Measured at design time, `git diff --shortstat stage-R1-start..HEAD` gives
  1,404 added and 531 removed lines in product code (services, common, ui, ui_nice,
  `nlp_orchestrator.py`, docker, build scripts), plus 710 in tooling (`tools/redocking*.py`,
  `tools/stack_harness.py`, the status-page builder, the suite plugin, CI, lint config). That is
  far over the 400-line light-mode limit.
- **Passes**, each run in a fresh context, none of them editing files in the repo (P-4.3, P-4.4):

  | Pass | Runs as | Spec it reads |
  |---|---|---|
  | Main reviewer: exit criteria and spec tests of Stages 4–6 re-verified against the code; correctness, exceptions, test quality and surviving mutants; A7 architecture and the ratchet list; the R1 fixes in the range | `stage-reviewer` subagent on the session model | `docs/stages/{4,5,6}/stage.md`, R1's report (for its fixes), the devlog entries of the two fixes |
  | Second model, scoped to the state and locking diff: `common/file_io.py`, `services/llm_orchestrator/workflow_state_manager.py`, `common/docking_stop.py`, and the live-run guard in `services/moldina_runner/` | `stage-reviewer` with `model: sonnet` | the Stage 4 and 6 designs |
  | Independent concurrency check (see below) | the main reviewer, as part of its pass | Stage 6 exit criteria for `FileLock`, `atomic_write_json` and the one locked section; Stage 4 exit criterion 4 (one live run) |
  | Harness honesty (see below) | the main reviewer, as part of its pass | the Stage 5 design, `docs/benchmarks/redocking.md`, `redocking_baseline.json` |
  | Spec and standards | `code-review` skill, fixed point `stage-R1-start` | the covered stage designs; `CODING_STANDARDS.md` |
  | Deepening, reuse, deletion test | `improve-codebase-architecture`, following its `SKILL.md` and scoped to the changed modules | — |
  | Security | `/security-review` over the range | — |
  | Docs against code, plan against stage files | `docs-auditor` subagent | the docs the range changed: `docs/benchmarks/redocking.md`, `docs/MOLDINA_DOCKING.md`, `docs/STATE_PERSISTENCE_STRATEGY.md`, `docs/contracts/`, README, `CLAUDE.md` commands; the issue files the range closed |
  | Mechanical runs | me | the list below |

  Tier 2 does not require a second model. I add one on the locking diff (about 850 changed lines)
  because Q2's claim rests on reasoning about interleavings, and that is where one model's blind
  spot costs most. Findings both models report are confirmed. A finding only one model reports is
  marked "single-model" and I check it before triage.
- **Independent concurrency check.** The scope asks the reviewer for its own threaded case
  rather than the stage's. The reviewer writes it in the session scratchpad, outside the repo
  (the repo-write guard and the read-only rule both forbid it inside), and runs it against the
  working tree with `PYTHONPATH` set. It covers what the Stage 6 tests do not:
  - processes, not only threads: several `multiprocessing` workers, each with its own
    `WorkflowStateManager` on one Job folder, because separate processes are how the GUI, the
    CLI and the services really meet;
  - a holder killed mid-section (a stale lock with a dead holder), raced against a live waiter;
  - a stop flag written for one run id while a second run in the same folder is live (Stage 4
    EC 4–5).

  Each case runs on the host (Windows: `os.replace` raises `PermissionError` on a busy target)
  and in `mcp-docking-base:r2` (Linux: it does not), because `file_io`'s retry paths differ
  between the two. A case that fails becomes a finding; a fix for it turns the case into a
  committed regression test.
- **Harness honesty.** The main reviewer reads `tools/redocking.py`, `tools/redocking_run.py`,
  `tests/validation/` and `tests/acceptance/5/` for any way the tier can pass without docking:
  - fixture or cached poses standing in for docked ones;
  - a complex that is skipped, or that errors into a pass;
  - an RMSD that superposes, or that matches atoms other than by graph;
  - a tolerance wide enough to accept any drift;
  - the image tag or preparation path not asserted.

  It then checks one finding of each kind against a run. I re-run the tier with
  `DOCKING_VALIDATION_BASELINE` pointing at a hand-tightened copy of the baseline (in the
  scratchpad) and confirm that it fails and names the complex. Stage 5 used the same lever to
  exercise a miss, and repeating it shows the gate still bites on `r2` images.
- **Mechanical runs,** all recorded in the report with their counts:
  1. Images: `./docker_build.sh --tag r2` from the target end commit. The newest images
     (`:stage5`) predate Stage 6 and the `fix-run-docking-tuples` commit, so every image-based
     tier below runs on `r2`. The `:latest` images and the live stack stay untouched.
  2. Host tier: `python3 -m pytest -q -p no:cacheprovider`, run while the owner's live `mcp-*`
     stack is up. Before and after the run I record `docker ps` (names, `StartedAt`) for the
     `mcp-*` containers and the newest entries in the live output volume, as R1 did.
  3. GUI tier, chemistry tier and receptor tier in their `:r2` images, each with
     `--fail-on-skip` (the file lists in `CLAUDE.md`). The real-dock tests (`-m image`:
     `tests/test_real_docking.py` and `tests/acceptance/4/test_stage4_real_dock.py`) in
     `mcp-ligand-preparer:r2` with the repo's binary.
  4. Spec tests of Stages 4–6 (`tests/acceptance/{4,5,6}`, `tests/characterization/{4,6}`) in
     the host tier and in the tier image each one names. Also `-m integration` on
     `tests/acceptance/4/test_stage4_rcsb_live.py` (live RCSB: public and free) and `-m docker`
     with `DOCKING_IMAGE_TAG=r2` on those folders only. Stage 3's Docker byte checks are left
     out: they fail on any image built after `stage-3-done` (R1-35, Future Work). Afterwards
     `docker ps -a` and `docker volume ls` must show no leftover `dockingtest-*` project.
  5. Validation (Q1, Q7): `DOCKING_IMAGE_TAG=r2 DOCKING_VALIDATION_REPORT=<scratchpad>/r2.json
     python3 -m pytest tests/validation tests/acceptance/5 -m validation`. That is one session
     covering the tier and Stage 5's acceptance launcher, so it docks twice. The report quotes
     the per-complex best and median PSO RMSD, the Vina RMSD and `rmsd_best_mode`, the
     affinities against their tolerances, and the wall-clock time of the `tests/validation`
     run against the 600 s budget. The tightened-baseline run from the harness check comes
     after it.
  6. `pre-commit run --all-files` (ruff, gitleaks), `python3 tools/ratchet.py check --base
     stage-R1-start`, mypy against its `[tool.stage-baselines]` count (with the open
     off-by-one in `.scratch/stage6-findings/issues/01-mypy-baseline-off-by-one.md` named, not
     re-reported), `lint-imports` in the throwaway container (exception count compared with
     R1's), `python3 tools/check_contracts.py`, `python3 tools/ci_guard.py`.
  7. Mutation: the Stage 4–6 close reports already score `docking_stop`, `mcp_base`,
     `moldina_runner`, `rcsb_downloader`, `file_io`, `docking_box` and the redocking tools.
     The review quotes those scores and re-runs one: `tools/mutate.sh --tag r2
     common/file_io.py`. That module carries Q2, and its tests changed after its close-report
     score (`c8a5441`, `be3d7f4`). "Proven" means I kill one reported survivor by hand on a
     copy, or confirm by hand that a mutant reported killed really fails a test.
  8. Secrets over the range: `gitleaks detect --log-opts="stage-R1-start..HEAD"`.
  9. CI: the latest run on `main` is green for every job, checked with `gh run list` and
     `gh run view`. The chemistry job was red after the Stage 6 push until
     `fix-run-docking-tuples`.
- **Report:** `docs/reviews/R2-<YYYY-MM-DD>.md` from the review-report template. Every finding
  is triaged with the owner (fixed, deferred or accepted risk, each with a recommendation).
  Findings triaged as fixed are fixed test-first in R2, one commit each, with footer `Stage: R2`.
  A fix that needs a frozen spec test changed goes through `/amend-acceptance <stage>` first.

### Public interface
None. A review adds no behaviour. Its outputs are the report, the triage homes (issue tracker,
Future Work, code comments for "revisit if" triggers) and the fix commits.

### Level check
This stage fires no A0 trigger by itself. The architecture pass checks whether Stages 4–6 did.
Two new things could have: `tools/redocking*.py`, which drives the stack from the host as a
second consumer of the services, and the run-id and live-run protocol, which `moldina_runner`,
`common/docking_stop`, the orchestrator and the GUI now share. The question for each is whether
it crosses a part boundary or is a contract that belongs in `contracts/` (R4 and R5 own the
ports and contracts themselves).

### Risks and open questions
- **Build time.** A full `r2` build takes about 15 minutes on this host, based on the earlier
  builds. The validation session docks twice, at about 6 minutes each.
- **Stray compose projects.** At design time three other workspaces' compose projects
  (`scientific-retrieval`, `ai-knowledge-pipeline`, `information-retrieval-engine`) were running.
  Stage 5's isolation check sees every compose project, so a red isolation check is re-run
  before it counts as a finding.
- **The live stack runs pre-Stage-1 images.** As in R1, this is an observation for the report,
  not a finding. Redeploying `:latest` is the owner's call.
- **Stochastic gate.** A single validation run can miss on one complex (the tier documents a
  once-in-five miss per complex before taking the best of three). A miss is reported with its
  number and re-run once. It becomes a finding only if it repeats, or if the median drifts
  beyond the recorded tolerance.
- **The scratchpad concurrency cases** are not committed unless a fix needs them. Their source is
  quoted in the report so the owner can re-run them.

## Spec tests
None: a review stage has no acceptance folder. The covered stages' frozen spec tests are re-run
as mechanical runs; they are not rewritten.

## Close report
In the review report: `docs/reviews/R2-2026-12-04.md` § Close report (2026-12-04).

## Acceptance findings

## Delivered
Accepted 2026-12-04.

R2 reviewed Stages 4-6, R1's own fixes and the two inter-stage fixes (`7ad0c6c..9c7150c`) in full mode. It ran seven
passes, with a Sonnet 5.5 second opinion on the locking diff, the reviewer's own multi-process concurrency cases on
Windows and Linux, and every tier plus the redocking validation on fresh `r2` images.

It reported 52 findings: none high, 12 medium, 40 low. The owner triaged them: 39 were fixed in R2, 9 were deferred
with revisit comments and homes (Future Work, Stage 6b, R5), and 4 were accepted.

R2 fixed:
- Revision commits that a failure could corrupt or duplicate.
- A refused dock call that redirected the GUI's Stop.
- Three duplicated atomic writers, now one fsync'd writer.
- A Stop on Windows/WSL that waited for the whole dock.
- A validation tier that could pass without proving isolation, the right pose, a real search or the image tag.
- A CI gap for the redocking chemistry tests.
- An unmeetable mypy baseline.
- A docs batch.
