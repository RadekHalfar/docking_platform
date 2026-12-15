# Stage R5 - Review: Stages 12-14 (Tier 2)

Status: DONE (2026-12-15)
Accepted 2026-12-15 (`/accept-stage R5 accepted`), which accepts the batch 13 14 too

Tier: 2, with X1's compatibility checks - Covers: Stages 12, 12b, 13, 14, and X1's seven contracts - Target range: R4's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the LLM boundary, the tool-call port and the contracts: do the contracts describe what the code really sends, and is the shared secret wired everywhere the documented
setup needs it. It also carries X1, the cross-module compatibility review (owner, 2026-12-11): X1's scope and exit
criteria (`docs/stages/X1/stage.md`) run here, after Stage 14, and their findings are triaged in
the same pass.

## Scope
- In:
  - the exit criteria and spec tests of Stages 12-14
  - X1's findings re-verified against the code
  - the contract examples checked against a real run's files
  - where the run-id / live-run file protocol lives (R2-20): `current_docking_run.json`,
    `STOP_REQUESTED_<run_id>` and the per-run names are shared by the orchestrator, the GUI and
    moldina-runner but documented only in the moldina-runner contract; decide whether Stage 14's
    job-folder contract takes them
  - the shared secret's effect on the documented local setup, compose, `.env.example` and the installer
  - the architecture pass
- Out: the Workflow runner and the security stages (R6).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - the contract tier against the real services and against the fake
  - host tier, `lint-imports`, ruff, mypy, and mutation testing on the changed files
- Method: `development_process_rules.md` section 4.

## Compatibility (X1, carried here)
- Method: the `/compat-review` steps (`development_process_rules.md` §5) without its own work item
  or start tag: the review's range is R5's.
- Scope and exit criteria: X1's, unchanged: all seven contracts checked in both directions and
  recorded per contract; the authentication requirement consistent across the services, the port's
  adapter, compose, `.env.example`, the installer and `docs/API.md`; one real Workflow's job folder
  read by the GUI and the CLI containers through their own mounts; unknown-key tolerance in every
  reader; a disagreement fixed on the producing side or scheduled, never a quietly relaxed contract.
- Report: `docs/reviews/compat-orchestrator-services-<YYYY-MM-DD>.md`, from the review report
  template, beside R5's own report; both are accepted with `/accept-stage R5`.
- The close report states which later stages make a breaking contract change and so need their own
  `/compat-review` (Stage 21's log format is the one known now).

## Real-data example
none: review stage, no new behaviour.

## Design
### Approach
### Risks and open questions

## Spec tests
None: a review stage has no acceptance folder.

## Close report (2026-12-15)

**Delivered:** R5 reviewed Stages 12, 12b, 13 and 14 over `30a66c0..1dcdffd` in full mode, and
carried X1's compatibility checks. Five independent passes ran (stage-reviewer, code-review's Spec
and Standards axes, security, docs-auditor) besides the mechanical runs and the compatibility work.
They produced 25 findings: 1 high, 6 medium, 18 low. Fifteen were fixed here, eight deferred with a
Future Work row each, and two left for the owner. Both reports are in `docs/reviews/`:
[R5-2026-12-15.md](../../reviews/R5-2026-12-15.md) and
[compat-orchestrator-services-2026-12-15.md](../../reviews/compat-orchestrator-services-2026-12-15.md).

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `6326 passed, 128 skipped, 153
deselected in 1430.44s`, with no failure: the Windows save-bundle rename flake
(`.scratch/stage12b-findings/issues/02`) did not trip in this run, though it reddened all three of
the previous day's runs.
- Spec tests of the covered stages, host tier: Stage 13 and Stage 14 (acceptance, characterisation
  and contract) green throughout; Stage 14's full set 147 passed, and 14 more in the Docker and live
  tiers after its amendment.
- Contract tier both ways: against the real services in a throwaway stack and against the fake
  (`tests/contract/13`, `tests/contract/14`) — green.
- Lint: pre-commit (ruff, gitleaks, import-linter) passed on every commit; `tools/ratchet.py check
  --base 30a66c0` → ruff 106 → 106, import-linter ignores 3 → 3. Architecture: `lint-imports` 8
  kept, 0 broken. Types: mypy 18 errors, equal to the baseline. `tools/check_contracts.py` → all
  valid. `tools/ci_guard.py` → clean.
- Image tiers on the `stage14` images: GUI 246, chemistry 231, receptor 108, real dock 2 — all
  passed.

**Rewires:** none. **Harness:** `git diff --stat stage-R5-start..HEAD -- tests/harness` → no change;
the five `# harness-ok` lines are unchanged.

**Mutation testing:** `tools/mutate.sh --tag stage14` over the 14 product modules the batch changed
was started first, as the method asks. **It did not finish inside this review**: generating the
mutants alone took 2149 s (14 files), and the run was still in its stats phase after an hour. The
container was left running, so its numbers can be appended at acceptance. The review is not without
mutation evidence meanwhile: Stage 12b's close measured its six files (1946/2371 killed, 82.1%),
Stage 13's and Stage 14's closes measured their named seams (Stage 14 ends with 0 survivors in
`workflow_results.py` and 2 equivalent ones in `check_contracts._validator_for`), and this review's
R5-21 judges the checker's remaining 45 survivors and records them in Future Work. A narrower,
repeatable scope for the next review's pass is the modules a batch adds, not every module it
touches.

**2. Unfixed issues:** every finding has its one home — the two owner decisions in the report's
"Owner decisions" section (R5-4, R5-5, the latter also
`.scratch/r5-findings/issues/01-the-gui-fails-at-the-first-run-click-without-the-shared-secret.md`),
the eight deferred ones as Future Work rows naming their trigger, and R5-8's trigger as a comment on
`downloaded_per_copy`. Nothing was noticed and left unrecorded.

**3. Docs updated:** `README.md`, `QUICK_START.md`, `docs/GETTING_STARTED.md`, `docs/install.md`,
`docs/INSTALLATION.md`, `docs/DOCKER_DEPLOYMENT.md`, `docs/MOLDINA_DOCKING.md`,
`docs/PROTEIN_PREPARATION.md`, `docs/LLM_ORCHESTRATION.md`, `docs/BATCH_DOCKING.md`,
`docs/security.md`, `docs/API.md`, `docs/architecture.md`, `docs/contracts/mcp-envelope.md`,
`docs/contracts/job-folder.md`, `docs/contracts/moldina-runner.md`, `.env.example`,
`docker-compose.yml`, and three docstrings. GLOSSARY: no new term (Stage 14 added
**Interchange contract** and **Job folder**).

**4. Acceptance run sheet:** a review stage has no `acceptance.md`.

**5. Real-data example:** the review's own real-data work is X1's: one 6LU7 Workflow with ATP and
MK1 run in the CLI's container against a throwaway stack (`dockingtest-780adab7`, removed
afterwards), then read back by the front ends' own readers in three containers with different
mounts. All three gave identical answers (status `completed`, five Steps, 14 and 15 pose records,
affinities ATP −5.3 and MK1 −4.7), and all 28 service-written paths resolved to files that exist in
each container. Details in the compatibility report.

**6. Secrets scan:** `gitleaks detect --log-opts="stage-R5-start..HEAD"` → no leaks found; the
key-shaped grep over the range found nothing. `.gitignore` still covers `.env`.

**7. Commits in this review:**
```
cd8fedb docs(R5): the review report, X1's compatibility report and the deferred findings
b07f306 docs: what the services hold, who reads the run pointer, and no history in comments
3306ce1 fix(installer): the .env it creates is readable by its owner only
086c940 fix(mcp): a tool name that is not a string is bad params, not an internal error
a9ff544 docs(contracts): the documented run_docking examples validate against the schema
77d1ae3 fix(contracts): an example named after no definition is reported, not waved through
d34bff1 docs: the secret's effect on the surfaces, the mount paths and the import graph
93ab307 docs: the shared secret, everywhere the setup needs it
f2c478c fix(parser): a copy count no configuration could allow is not built into a list
4625abf fix(moldina): the co-dock cap and runtime limit come from the injected settings
(plus this close-report commit)
```

## Acceptance findings

## Delivered
Reviewed Stages 12, 12b, 13 and 14 with X1's compatibility checks: 25 findings (1 high, 6 medium, 18 low), fifteen fixed here, eight deferred to Future Work and two left for the owner. Both sides of all seven contracts were checked against each other, and one real Workflow's Job folder was read back identically through all three container mounts.
