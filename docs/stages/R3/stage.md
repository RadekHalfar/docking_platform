# Stage R3 - Review: Stages 6b-8 (Tier 2)

Status: IN PROGRESS

Tier: 2 - Covers: Stages 6b, 7, 8 - Target range: R2's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the input, GUI and CLI guards before the Session logic is unified: is there any remaining path where what runs differs from what is shown or saved (Q2).

## Scope
- In:
  - the exit criteria and spec tests of Stages 6b-8
  - the CLI and GUI save-gate table read for the real sequences it does not cover
  - a hand review of `nlp_orchestrator.py`, which import-linter cannot see (CF-9)
  - the architecture pass
- Out: the unified Session module itself (R4 covers Stage 10).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - one real Session sequence driven through both front ends by the reviewer, comparing the outcome and the files on disk
  - host tier, GUI tier, `lint-imports`, ruff, mypy, and mutation testing on the changed files
- Method: `development_process_rules.md` section 4.

## Real-data example
none: review stage, no new behaviour.

## Design
Run by `/review-stage R3`, which opens the work item, so fixes for findings triaged as fixed can
be committed in this stage.

### Approach
- **Target:** `9c7150c` (`stage-R2-start`, R2's recorded end commit) to `1a3ea20` (`HEAD` when
  `/review-stage R3` started). The range also holds R2's own fix commits (`e9014a0`..`a1acbb8`),
  which landed after R2's target, and `fix-harness-llm-override` (`b40598a`, its devlog entry is
  part of the spec).
- **Mode: full.** `git diff --shortstat 9c7150c..HEAD` gives 1,939 added and 688 removed lines in
  product code (services, common, ui, ui_nice, `nlp_orchestrator.py`, docker), plus 131 in
  tooling. That is far over the 400-line light-mode limit.
- **Passes**, each in a fresh context, none editing the repo (P-4.3, P-4.4):

  | Pass | Runs as | Spec it reads |
  |---|---|---|
  | Main reviewer: exit criteria and spec tests of 6b, 7, 8 re-verified against the code; correctness, exceptions, test quality and surviving mutants; A7 and the ratchet list; R2's fix commits; the hand review of `nlp_orchestrator.py`'s imports (CF-9) | `stage-reviewer`, session model | `docs/stages/{6b,7,8}/stage.md`, R2's report (for its fixes), the devlog entry |
  | Second model, scoped to the save and pending-changes paths (Q2): `interactive_session.py`, `nlp_orchestrator.py`, `ui/core/{run_control,save_results,sessions,form}.py`, `job_cleanup.py` | `stage-reviewer`, `model: sonnet` | Stage 7 and 8 designs |
  | Save-gate table read for real sequences it does not cover (scope) | the main reviewer, and the second model on the same question | Stage 8 EC1–EC2 |
  | Spec and standards | `code-review` skill, fixed point `9c7150c` | covered stage designs; `CODING_STANDARDS.md` |
  | Deepening, reuse, deletion test | `improve-codebase-architecture` (its `SKILL.md`), scoped to the changed modules | — |
  | Security | `/security-review` over the range | — |
  | Docs against code, plan against stage files | `docs-auditor` | docs the range changed |
  | Mechanical runs | me | below |

  Tier 2 does not require a second model; R3's goal is a Q2 question about interleavings of
  Session commands, where one model's blind spot costs most, as in R2.
- **Mechanical runs** (counts in the report): `./docker_build.sh --tag r3` from the end commit;
  host tier; GUI, chemistry and receptor tiers in `:r3` images with `--fail-on-skip`; spec tests
  of 6b, 7, 8 (host, GUI tier, `-m docker` with `DOCKING_IMAGE_TAG=r3`); `pre-commit run
  --all-files`, `tools/ratchet.py check --base 9c7150c`, mypy against its baseline,
  `lint-imports` in the throwaway container, `check_contracts.py`, `ci_guard.py`; mutation: the
  covered close reports' scores quoted, `nlp_orchestrator.py`'s save path re-scored is not
  repeated (Stage 8 scored it at close).
- **One real Session sequence through both front ends** (exit criterion): in a throwaway `:r3`
  stack with local Ollama, the same small dock (1HSG + MK1, exhaustiveness low) run, a Parameter
  changed, a Rerun stopped, a save attempted (refused), the Rerun completed and saved, once from
  the CLI (`nlp_orchestrator.py --interactive` in the script runner) and once from the GUI
  (headless Playwright). Compared: the gate's answers, `workflow_parameters.json`, the
  checkpoint Revisions and the saved bundle's Parameters against the Parameters of the run that
  produced its Poses.

### Risks and open questions
- The live `mcp-*` stack runs on this machine: every Docker step uses a throwaway project and
  `:r3` images; `docker ps` is recorded before and after the host tier.
- Known flaky tests (`.scratch/r2-findings/issues/01-…`, `.scratch/stage8-findings/issues/01-…`)
  are named, not re-reported, if they fail again.

## Spec tests
None: a review stage has no acceptance folder.

## Close report

## Acceptance findings

## Delivered
