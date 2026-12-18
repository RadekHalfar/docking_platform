# Stage R7 - Review: Stages 18-19b (Tier 2)

Status: DONE (2026-12-18)
Accepted 2026-12-18 (`/accept-stage R7 accepted`, which accepts the batch 18 19 19b too)

Tier: 2 - Covers: Stages 18, 19, 19b - Target range: R6's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check that the build, the installer and the docs work: does a clean checkout really build and install, and do the documents now match the code.

## Scope
- In:
  - the exit criteria and spec tests of Stages 18, 19 and 19b
  - a clean-checkout build reproducing the pinned versions and digests
  - the installer branches exercised as far as this host allows, with everything skipped named rather than covered by a blanket note
  - an independent `docs-auditor` pass over the whole repo
- Out: the last structural stages (R8).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - a clean-checkout build of every image, then the chemistry, GUI and real-docking jobs on those images
  - host tier, ruff, mypy, and mutation testing on the changed files
- Method: `development_process_rules.md` section 4.

## Real-data example
none: review stage, no new behaviour.

## Design
### Approach
### Risks and open questions

## Spec tests
None: a review stage has no acceptance folder.

## Close report (2026-12-18)

**Delivered:** R7 reviewed Stages 18, 19 and 19b in full mode, over `9c49a3e..fd66730`
(`stage-R6-done..stage-R7-start`). Fixes run through `0be30e4`.

Six passes ran:
- stage-reviewer;
- code-review's Spec and Standards axes;
- a security pass;
- docs-auditor;
- a clean-checkout build of every image;
- the mechanical runs.

They produced 37 findings: 1 high, 6 medium and 30 low.
- 22 were fixed here, among them the high one (R7-1): the installer could not build on a clean
  machine, because nothing built `mcp-docking-base`.
- 7 are deferred or accepted, each with its one home.
- 7 are for the owner.
- 1 was rejected.

The report is [R7-2026-12-18.md](../../reviews/R7-2026-12-18.md).

**1. Full suite and checks** (the report's "Mechanical" section has the detail):
- Host tier at `0be30e4`: 7514 passed, 167 skipped, 232 deselected.
- On the clean-checkout `r7` images:
  - chemistry 233 passed;
  - receptor 108 passed;
  - GUI 289 passed;
  - real dock 2 passed.
- Docker tier for Stages 18 and 19 at `r7`: 48 passed. The first run failed 1 (Stage 18's
  `mutate.sh` check). The new `docker_build.sh` test needed the script inside mutmut's copy;
  `0be30e4` fixed it.
- pre-commit (ruff, gitleaks, import-linter, blocking mypy): all passed.
- Ratchet: ruff 106 → 106; import-linter ignores 3 → 3.
- Spec files of the covered stages: unchanged since each start tag. No rewires.
- Mutation over the range's five changed files (at `s19`): 1051/1163 killed (90.4%). Triaged in
  the report; two kills were added (`ab0f483`).

**2. Unfixed:**
- Defects: `.scratch/r7-findings/issues/01` (weak or history-bearing frozen checks, for the next
  amendments) and `02` (the installer test image left on the host).
- Future Work rows: R7-5 (example `main` coverage), R7-19 (the image table in three places) and
  R7-36 (unpinned dev-tooling installs).
- Accepted risks: R7-6, R7-20 and R7-21 (reasons in the report).
- R0 issue 07 is marked fixed.

**3. Docs sweep:**
- The docs audit's ten fixable items were fixed in `b9d31da` and `941fc1f`; R7-26 was rejected
  (already fixed).
- The plan's Future Work, stage table and Next step are updated.

**4. Run sheet:** none (a review has no acceptance rows).

**5. Real-data example:** none (review stage). The clean-checkout build ran the installer's own
build path (base, then compose) from a `git archive`, and reproduced R7-1 before the fix.

**6. Secrets:**
- `gitleaks detect --log-opts="stage-R7-start..HEAD"`: no leaks (15 commits).
- The keyword grep finds names only.
- `.gitignore` covers `.env` and `ui_settings/`.

**7. Planned ahead:** Stages 20, 21 and 22, as batch `20 21 22 → review R8`. Their contracts and
spec tests are committed, AWAITING APPROVAL.

## Acceptance findings

## Delivered
