# Stage R3 - Review: Stages 6b-8 (Tier 2)

Status: DONE (2026-12-07)
Accepted 2026-12-07 (owner, `/accept-stage R3 accepted`, no findings)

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

## Close report (2026-12-07)

**Delivered:** The review of Stages 6b, 7 and 8 found 52 findings (4 high, 20 medium, 28 low), reported in
`docs/reviews/R3-2026-12-06.md`. The owner triaged every one. The fixed ones were fixed test-first, one commit each.
They close the four paths where what ran could differ from what was shown or saved:
- old Poses and old per-run files no longer ride along in a bundle (R3-1, R3-50)
- CLI undo refuses a state-only Revision (R3-2)
- a CLI Rerun after a failed `new` runs the steps it never reached (R3-4)
- a no-op `set` or ligand search no longer writes a Revision that blocks saving (R3-6)

Two of the four paths are deferred to Stage 9 by the owner: an interrupted Rerun (R3-3) and a save during a run (R3-5).
The reviewer drove one real Session sequence through both front ends: CLI, then GUI by Playwright, on a throwaway stack with local Ollama.
Both bundles held only what their Parameters produced. The run found R3-49 to R3-52.

**1. Full suite:**
- Host tier: `python3 -m pytest -q -p no:cacheprovider` → `3197 passed, 126 skipped, 103 deselected in 425.81s`.
- GUI tier (`mcp-docking-ui:latest`, current tree mounted) → `239 passed`.
- Chemistry (225) and receptor (108) tiers passed on `:r3` during the review. The fixes touch no chemistry code, only a comment in `receptor.py`.
- `docker ps` was the same before and after.
- Spec tests: a review stage has no acceptance folder. `git diff 9716502^..HEAD -- tests/acceptance tests/characterization tests/contract evals` is empty: no frozen spec test changed.
- `pre-commit run --all-files` passed (ruff, gitleaks, import-linter).
- `tools/ratchet.py check --base 9716502`: ruff 106 → 106, import-linter ignores 6 → 6. `lint-imports` (2.15, container): 7 kept, 0 broken.
- mypy 2.4.1 with `requirements.txt` (container): 61, equal to the baseline. The first close run counted 63: the R3-29 rewrite had annotated a dict with the tuple alias. Fixed in a64d2d3.
- `tools/check_contracts.py`: all valid. `tools/ci_guard.py`: no paid provider or key.

**Mutation testing:** `tools/mutate.sh --tag r3` on the 12 changed source files.
- Whole files: 6097/10056 killed (60.6%), 2744 survived, 1090 with no tests, 125 timeouts. Almost all survivors are in code R3 did not write.
- Scored on the lines R3 wrote (`git blame`): 24 survivors. d8f1501 kills 20 of them. I checked one mutant per line by applying it by hand; the new test fails on each.
  - Bundle filtering: sanitised ids `|`→`&`, malformed dock entries `and`→`or`, `copytree` of a subfolder (5), the bare-suffix name `>`→`>=`.
  - `_latest_payload`: `or`→`and`, `<`→`<=`.
  - The `set` Revision's source label (4).
  - The completed-run fallback in `_execute_partial_rerun` (6).
- Equivalent (4):
  - `kept = None` for `kept = False`: only its truth value is read.
  - `workflow.get("services", None)` and `workflow.get("services")` (2): `process_workflow` sets `services` with `setdefault` before this line, so the default is never used.
  - `_run_of`'s `next(..., None)` without its default: `_RUN_FILE_RE` matches only with exactly one non-empty group, so `next` always finds one.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| The save gate cannot see a run that is going or was interrupted (R3-3, R3-5) | `save_block`, `services/llm_orchestrator/interactive_session.py` | review probes | defer: Stage 9's run record is the marker the fix needs (owner) | Future Work row; Stage 9 scope; Revisit comment |
| An LLM update with duplicate `ligand_ids` is saved unchecked (R3-49) | CLI `set` and GUI chat, LLM boundary | real CLI run with `gemma3:4b` (`['ATP', 'ATP']`) | defer to Stage 12's LLM-boundary validation (owner) | `.scratch/r3-findings/issues/01-…`; Stage 12 scope |
| R3-51 (with R3-16): Parameter persistence | see the report | review | defer to Stage 10 (owner) | Stage 10 scope |
| A dock whose box touches no receptor atom reports success at score 0 (R3-52) | moldina runner / dock step | real Session run | keep open; decide refuse or mark (owner) | `.scratch/r3-findings/issues/02-…` |
| Upload accept strings and protein extensions re-state the extension sets (R3-25, rest) | `ui_nice/setup_tab.py`, `services/protein_preparer` | review | leave until the extensions change or Stage 10 touches the setup tab | Future Work row |
| Other deferred findings, each with its home | — | review | as triaged | Triage column of `docs/reviews/R3-2026-12-06.md` |
| 2744 surviving mutants in older code of the 12 files (e.g. `process_workflow`, `_write_bundle_contents`, `MoldinaRunner._run_claimed`) | those files | `tools/mutate.sh` | leave: not R3's code; Stage 10 rewrites the Session paths | this report |
| Known flaky tests (r2-findings/01, stage8-findings/01) | — | did not recur in the R3 runs | leave open | their issue files |

**3. Docs updated:** each fix commit updated its own docs:
- `docs/LLM_ORCHESTRATION.md`: undo, bundle contents and per-run files, Ctrl+C, `input_renames`.
- `VERBOSITY_LEVELS.md`, `GUI_GUIDE.md`, README, `docs/architecture.md`, `contracts/moldina-runner.md`.
- `docs/plan.md`, and the scopes of Stages 9, 10, 12, 13, 14, 15, 20 and 22.

Sweep at close: no stale reference to a renamed or removed symbol. `INPUT_MODES` in `ui/core/state.py` is still the intended name; only the duplicate in `setup_tab` was renamed. GLOSSARY: the Partial entry.

**4. Acceptance run sheet:** a review stage has no `acceptance.md`. Its exit criteria are the report, the triage and the mechanical runs, all recorded in `docs/reviews/R3-2026-12-06.md`. That includes the real Session sequence table, which the owner can repeat.

**5. Real-data example:** none: a review stage adds no behaviour. The real Session run took its place; its outcome and files on disk are in the review report.

**6. Secrets scan:**
- gitleaks 8.18 `detect --log-opts="9716502^..HEAD"`: 26 commits, no leaks. The stage has no `stage-R3-start` tag: `/review-stage` opened it at 9716502.
- The keyword grep over the diff found only prose and test names. `.env` is ignored.

**7. Commits in this stage:** see `git log --oneline 9716502^..HEAD` (listed in the handover).

Status: AWAITING ACCEPTANCE

## Acceptance findings

## Delivered
Accepted 2026-12-07.

A review report with 52 triaged findings; the fixed ones were committed test-first; the four Q2 paths were closed or deferred with a home (R3-3/R3-5 to Stage 9); one real Session sequence was run through both front ends; mutation survivors on the lines R3 wrote were killed or shown equivalent.
