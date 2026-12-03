# Stage R1 - Review: Stages 1-3 (Tier 2)

Status: DONE (2026-12-03)
Accepted 2026-12-03 (owner, `/accept-stage R1 accepted`, no findings)

Tier: 2 - Covers: Stages 1, 2, 3 - Target range: `stage-1-start` to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the foundations and the two preparation stages before the docking runner is touched: are the chemistry fixes real, is the suite now evidence, and did
`preparation_version` land everywhere a result is written.

## Scope
- In:
  - the exit criteria and spec tests of Stages 1-3
  - correctness, exceptions and test quality over their diff
  - the architecture pass (A7), including the ratchet list
  - the chemistry tier and the GUI tier
  - the new dependencies' licence, maintenance and per-image cost (CF-5), checked against the recorded sizes rather than the stage's claim
  - whether Stage 1's socket guard and throwaway-stack harness really hold: the reviewer runs the default suite with the owner's stack up and inspects the stack afterwards
- Out: redocking quality (Stage 5 measures it); anything Stages 4 onward will change.

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - host tier, GUI tier, chemistry tier, `lint-imports`, ruff, the mypy baseline, and one proven `mutmut` run
- Method: `development_process_rules.md` section 4, with a second-model pass on the chemistry diff.

## Real-data example
none: review stage, no new behaviour.

## Design
Run by `/review-stage R1 tier2`, which opens the work item, so fixes for findings triaged as
fixed can be committed in this stage.

### Approach
- **Target:** `stage-1-start` (99e0067) to the commit `HEAD` points at when `/review-stage R1`
  starts. The range starts where R0 ended: the only commits between `stage-R0-done` and
  `stage-1-start` are the plan and Stage 1's design. It also covers the fixes accepted between
  stages (`fix-ci-after-stage1`, `fix-moldina-exec-bit`, `fix-ci-tag-trigger`), whose devlog
  entries are part of the spec. The report records the start and end commits.
- **Mode: full.** Measured at design time, `git diff --shortstat stage-1-start..HEAD` gives
  1,727 added and 394 removed lines in product code (services, common, ui, ui_nice, docker,
  build scripts), plus 1,135 in tooling (`tools/`, the suite plugin, CI, lint config). That is
  far over the 400-line light-mode limit.
- **Passes**, each run in a fresh context, none of them editing files (P-4.3, P-4.4):

  | Pass | Runs as | Spec it reads |
  |---|---|---|
  | Main reviewer: exit criteria and spec tests of Stages 1–3 re-verified against the code, correctness, exceptions, test quality, A7 architecture and the ratchet list | `stage-reviewer` subagent on the session model | `docs/stages/{1,2,3}/stage.md`, the devlog entries of the three fixes |
  | Second model, scoped to the chemistry diff: `services/protein_preparer/`, `services/ligand_preparer/`, `common/pdb_geometry.py` (1,343 added, 355 removed lines) | `stage-reviewer` with `model: sonnet` | the Stage 2 and 3 designs |
  | Spec and standards | `code-review` skill, fixed point `stage-1-start` | the covered stage designs; `CODING_STANDARDS.md` |
  | Deepening, reuse, deletion test | `improve-codebase-architecture`, following its `SKILL.md` and scoped to the changed modules | — |
  | Security | `/security-review` over the range | — |
  | Docs against code, plan against stage files | `docs-auditor` subagent | the docs the range changed: README, `docs/install.md`, `docs/contracts/`, `CLAUDE.md` commands |
  | Dependencies (CF-5) | me, from lockfiles and image inspection | licence and maintenance of rdkit, meeko, gemmi, pdb2pqr, propka and dimorphite-dl as pinned in `requirements/*.txt`; per-image sizes measured on the `r1` build and compared with the Stage 2 and 3 recorded ceilings, not with their close-report claims |
  | Mechanical runs | me | the list below |

  Findings both models report on the chemistry diff are confirmed. A finding only one model
  reports is marked "single-model" and I check it before triage.
- **Mechanical runs,** all recorded in the report with their counts:
  1. Images: `./docker_build.sh --tag r1` from the target end commit. The owner's `:latest` images
     are 3–5 weeks old and predate Stage 1, so `CLAUDE.md`'s tier commands run with `r1` in place
     of `latest`. The `:latest` images and the live stack stay untouched.
  2. Host tier: `python3 -m pytest -q -p no:cacheprovider`, run while the owner's live `mcp-*`
     stack is up. Before and after the run, I record `docker ps` (names, `StartedAt`) for the
     `mcp-*` containers and a listing of the newest entries in the live output volume. The
     socket-guard check passes when the run is green, the container start times are unchanged
     and no new job folder appears.
  3. GUI tier and chemistry tier in `mcp-docking-ui:r1` and `mcp-ligand-preparer:r1`, each with
     `--fail-on-skip`. Also the real-dock test (`-m image`) in `mcp-ligand-preparer:r1`.
  4. Spec tests of Stages 1–3 (`tests/acceptance/{1,2,3}`, `tests/characterization/{2,3}`),
     in the host tier and in the tier image each one names, plus `-m docker` with
     `DOCKING_IMAGE_TAG=r1`. Afterwards I check that `docker ps -a` and `docker volume ls` show
     no leftover `dockingtest-*` project.
  5. `pre-commit run --all-files` (ruff, gitleaks), `python3 tools/ratchet.py check --base
     stage-1-start`, mypy against its `[tool.stage-baselines]` count, `lint-imports` in the
     throwaway container (exception count compared with the 7 recorded at R0),
     `python3 tools/check_contracts.py`, `python3 tools/ci_guard.py`.
  6. One proven mutmut run: `tools/mutate.sh --tag r1 services/protein_preparer/naming.py
     services/ligand_preparer/status.py`. Both are pure modules that the host tier reaches, so
     the scores can be compared with those in the Stage 2 and 3 close reports. "Proven" means I
     kill one reported survivor by hand on a copy, or confirm by hand that a mutant reported
     killed really fails a test.
  7. Secrets over the range: `gitleaks detect --log-opts="stage-1-start..HEAD"`. Future Work
     records that the documented `gitleaks git` form fails with the pinned binary.
  8. CI: the latest run on `main` is green for every job Stage 1 added (`chemistry`,
     `contracts`), checked with `gh run list` and `gh run view`.
- **Report:** `docs/reviews/R1-<YYYY-MM-DD>.md` from the review-report template. Every finding
  is triaged with the owner (fixed, deferred or accepted risk, each with a recommendation).
  Findings triaged as fixed are fixed test-first in R1, one commit each, with footer `Stage: R1`.

### Public interface
None. A review adds no behaviour. Its outputs are the report, the triage homes (issue tracker,
Future Work, code comments for "revisit if" triggers) and the fix commits.

### Level check
This stage fires no A0 trigger by itself. The architecture pass checks whether Stages 1–3 did:
`receptor.py`, `chemistry.py`, `naming.py` and `status.py` are new modules, and the question is
whether they cross a part boundary or call for a port.

### Risks and open questions
- **Stale images.** Running the tiers against `:latest` would test pre-Stage-1 code and pass
  for the wrong reason. Building `r1` handles this. The cost is a full image build, about 15
  minutes on this host based on the Stage 3 builds.
- **The live stack runs pre-Stage-1 images.** Stages 1–3 are accepted but not deployed to the
  owner's stack. This is an observation for the report, not a finding: rebuilding or redeploying
  `:latest` is the owner's decision.
- **Mutation reach.** The chemistry modules still cannot be mutation-scored (Future Work). The
  review records this gap. It does not reopen the gap unless a finding shows a chemistry branch
  that no test reaches.
- **Second-model availability.** If the `sonnet` alias is refused, the report says so, as the
  review-stage skill requires.
- **Owner's untracked files.** `before.txt` and `docs/docking_platform.lnk` were untracked at
  design time. They are not part of the review, and they are never committed or deleted by it.

## Spec tests
None: a review stage has no acceptance folder. The covered stages' frozen spec tests are re-run
as mechanical runs; they are not rewritten.

## Close report
In the review report: `docs/reviews/R1-2026-12-03.md` § Close report (2026-12-03).

## Acceptance findings

## Delivered
R1 reviewed Stages 1-3 (`99e0067..7ad0c6c`, full mode) with the main reviewer on Opus 5.5, a Sonnet 5.5 pass on the
chemistry diff, code-review, deepening, security and docs-audit passes, a dependency check and mechanical runs on fresh
images. It reported no high finding, 10 medium and 25 low; the owner triaged them. R1 fixed 19 rows test-first: the
receptor path's unreported `add_hydrogens`, dropped cofactors and fallback drops; the guards lost under
`-m "not integration"`; hydrogen names read as elements; a bundle recording only the receptor's version; the ligand
schema rejecting a real result; and the docs that still described the pre-Stage-2 receptor. Two Stage 3 spec tests
were amended and re-approved. The deferred rows went to Stages 6b, 10 and 18 and to Future Work, each with a revisit
comment at its code.
Accepted 2026-12-03.
