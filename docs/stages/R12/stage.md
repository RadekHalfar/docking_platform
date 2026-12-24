# Stage R12 - Review: M4 entry points and tooling (Tier 3)

Status: DONE (2026-12-24)
Accepted 2026-12-24 (report `docs/reviews/R12-2026-12-24.md`)

Tier: 3 - Module gate for M4 entry points and tooling:
`installer/`, `docker_build.sh`/`.ps1`, the example and benchmark scripts, the CI
workflows, the test, lint, type and mutation configuration, the throwaway-stack
harness, and the docs tree.
Covers every stage that touched it: 1, 18, 19, 19b. Target: the module's whole path at
`stage-R12-start` (`f994175`); the review's own commits `f994175..HEAD`.

## Goal
The module's acceptance gate: re-verify that every earlier review's findings about this module
still hold against the finished code, and that the module works end to end as a whole.

This module exists so the installer, the scripts, the build and the docs have an owner and a gate of their own.

## Scope
- In:
  - the installer's OS branches and the build scripts
  - the test tiers, markers, socket guard and throwaway-stack harness as they now stand
  - the pins, locks, digests and action SHAs
  - the docs tree against the code, including `docs/install.md` and `docs/security.md`
  - every R1-R8 finding that named these files, re-checked
- Out: product code in M1, M2 and M3.

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner; a clean pass is
  reported as clean (G5).
- Every earlier finding touching this module re-verified against the finished module, each marked
  holds / fixed / superseded.
- Q6 demonstrated: the default suite opens no socket and writes no repo state, the ruff baseline and `.importlinter` exception count are at or below their recorded values, and a deliberate increase in either fails CI.
- Q7 demonstrated: no paid provider is reachable from CI, and the validation tier's budget is recorded and met.
- A clean-checkout build and install exercised as far as this host allows, with every skipped step named.
- Mutation testing on this module's changed files, with surviving mutants listed.
- The module declared done, or the remaining gaps named as stages in the plan.
- Method: `development_process_rules.md` section 4, Tier 3, with a second-model pass.

## Real-data example
From a clean checkout on this host: build every image, bring up the stack the way `docs/install.md` says, run the documented commands, and run the installer in a clean container up to its Docker check.

## Design
### Approach
Full mode (Tier 3 always is). Target `stage-R12-start` (`f994175`) over the module's whole path,
with every earlier report that named an M4 file re-read for re-verification.

Six read-only passes, each a fresh-context subagent, run in parallel: `stage-reviewer`; the
`code-review` skill on the Spec and Standards axes with stages 1, 18, 19 and 19b as the spec;
`improve-codebase-architecture` scoped to the module; `/security-review`; `docs-auditor`; and the
Tier-3 second opinion, `stage-reviewer` again on a different model family (Sonnet). The
mechanical runs (full host suite, the docker-tier spec checks, lint-imports, contracts, ratchet,
CI guard, gitleaks, mutation over every M4 Python file) ran in the main session, never two pytest
sessions at once.

The real-data example ran from a fresh clone in a scratch folder: every image built at tag `r12`,
the installer in an offline `python:3.12-slim` container up to its Docker check, and the
documented scripts through a throwaway stack's script-runner. The owner's live stack was not
touched.

### Risks and open questions
- Q6's guards are in-process: no guard of this kind can see a child process's socket, so the
  promise needs restating whatever Stage 25 decides (R12-18).
- Mutation over M4 is mostly unmeasured, not mostly killed: 2,920 of 5,263 mutants are reached by
  no test until the runner can use the image tiers and the spec tests (R12-21).
- Windows and macOS installer branches, and Linux folder ownership, cannot be exercised on this
  host (R12-26, R12-31, R12-32).

## Spec tests
None: a review stage has no acceptance folder.

## Close report
In the review report: `docs/reviews/R12-2026-12-24.md`, sections "Results by owning pass" and "Close checklist".

## Acceptance findings (2026-12-24)
None: accepted as triaged, with no finding overturned. The owner decisions R12-18..R12-21 stay open and set Stage 25's scope.

## Delivered
- The full Tier-3 review of M4: six passes plus a second-model pass, re-verification of every
  earlier finding that named an M4 file (none regressed in its own file; R6-11's class recurred
  in `ui_nice/pytest.ini` and was fixed), and a clean-checkout build, install and example run.
- 17 findings fixed in 14 commits: the harness's `health` judged every created service and
  `down` reported a failed teardown; the ruff baseline shed 18 stale pairs and gained a working
  regeneration command; the two build scripts agreed on order, folder and name checks; the
  installer read the image tag from `.env`, warned on a weak secret and caught a missing
  `docker`; the CI guard caught the paid-provider forms it missed; `mutate.sh` stopped copying
  `.env`; the import-linter coverage test covered the third contract; comments and 25 doc
  defects were corrected.
- 5 defects filed, Future Work rows added, and Stage 25 opened as the home of the four owner
  decisions.
