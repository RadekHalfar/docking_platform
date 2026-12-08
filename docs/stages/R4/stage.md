# Stage R4 - Review: Stages 9-11 (Tier 2)

Status: DONE (2026-12-08)
Accepted 2026-12-08 (owner, `/accept-stage R4 accepted`, no findings)

Tier: 2 - Covers: Stages 9, 10, 11 - Target range: R3's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the run record, the unified Session module and the LLM port: did the CLI and GUI drift really end, does the port earn its interface (A7 deletion test), and do job
folders written before Stage 9 still load.

## Scope
- In:
  - the exit criteria and spec tests of Stages 9-11
  - the swappable fitness test run by the reviewer (swap the whole app to the fake, end to end), not quoted from the stage
  - the deletion test on the port and the fake
  - old job folders from before Stage 9 confirmed still loadable
  - the ratchet list and the LLM common-denominator ADR
- Out: the tool-call port and the contracts (R5).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - the LLM contract suite against the fake and against the local Ollama; a paid provider only if the owner asks (Q7)
  - host tier, GUI tier, `lint-imports`, ruff, mypy, and mutation testing on the changed files
- Method: `development_process_rules.md` section 4.

## Real-data example
none: review stage, no new behaviour.

## Design
### Approach
- **Target:** `1a3ea20` (R3's recorded end commit) to `30a66c0` (`HEAD` when `/review-stage R4`
  started). The range also holds R3's own fix commits and `fix-llm-error-detail`.
- **Mode: full.** 1,622 added and 960 removed lines in product code.
- **Passes**, each in a fresh context, none editing the repo: `stage-reviewer`; `code-review`
  (spec and standards axes); improve-codebase-architecture, scoped to the range; security review;
  `docs-auditor`. No second model: Tier 2 does not require one.
- **Mechanical runs:** host tier from a clone; GUI tier, spec tests, `lint-imports`, ruff, mypy and
  mutation testing; the LLM contract suite against the fakes and the local Ollama; the whole app
  swapped to the fake, end to end; Job folders from before Stage 9 loaded from copies.
### Risks and open questions
- The live `mcp-*` stack is not touched: images are read as tags, Job folders are copied.

## Spec tests
None: a review stage has no acceptance folder.

## Close report (2026-12-08)

**Delivered:** see "Delivered" below. The findings and their triage are in
[R4-2026-12-08.md](../../reviews/R4-2026-12-08.md).

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` in a clone at `4fb95c8` → `4871 passed, 126 skipped, 111
deselected in 679.94s` (includes every spec test). After it, only four tests were added
(`tests/test_run_record.py` → `37 passed`).
· GUI tier at `e106d35`, before R4-6 → `239 passed`. Chemistry and receptor tiers: not run; no chemistry code changed.
· Lint and architecture: `pre-commit run --all-files` all passed; `lint-imports` 8 contracts kept; ratchet
`ruff_baseline: 106 -> 106`, `importlinter_ignores: 3 -> 3`; `check_contracts.py` and `ci_guard.py` ok.
· Types: mypy 20 errors (baseline 20).
· Spec files: no change since `30a66c0` in the spec folders or in Stages 9-11's files.
· Review runs (local Ollama contract suite, the app on the fake, 205 old Job folders): in the report.

**Mutation testing:** `tools/mutate.sh --tag stage11` at `e106d35` on `interactive_session`, `workflow_state_manager`,
`llm_adapters`, `docking_stop` and `http_retry` → **2240/2554 killed (87.7%)**, 276 survived, 38 timeouts. Not
measured: `orchestrator.py`, `nlp_orchestrator.py`, `ui/`, and R4-6. Not re-run after the new tests.
- Pinned by four new tests, each checked by hand against its mutant: which run a Step's files come from
  (`_steps_run`, the one real gap), a key no Step uses, and how an unreadable record is read.
- The survivors left in R4's code, as read: log and error texts, defaults, and equivalents.
- The rest are in functions R4 did not change, the groups Stages 9-11 recorded in Future Work
  (bundle writer 57, state summary and snapshot 29, `list_revisions` 16).

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| In a Job from before Stage 9, with two Sessions open, its first Rerun can still count for a change it did not run | `recorded_pending_parameters` | reading | Leave until reported: needs all three conditions | Future Work (R4-1) |
| The deferred findings R4-12, 13, 15, 17, 18, 23, 29, 31 | see the report | review | as triaged | Future Work |

Deviations:
- Several commits hold more than one finding, where the fixes share files.
- `10fc574` broke a frozen Stage 10 characterisation check, which was not run before the commit; `e5ab85a` fixed it.
- The local Ollama contract run was meant for a clone and ran in the working tree (a reserved Windows folder
  name); it left nothing behind.
- One unit test's input and expectation changed with the owner's approval (R4-6).

**3. Docs updated:** `docs/LLM_ORCHESTRATION.md`, `docs/STATE_PERSISTENCE_STRATEGY.md`, `docs/GUI_GUIDE.md`,
`docs/architecture.md`, `docs/adr/0002-llm-port.md`, `README.md`, `docs/plan.md`, two issue files · GLOSSARY: no new terms.

**4. Acceptance run sheet:** none: a review stage has no acceptance file.

**5. Real-data example:** none: review stage.

**6. Secrets scan:** `gitleaks detect --log-opts="30a66c0..HEAD"` → no leaks found; the keyword grep matches only
text about passwords; `.env` is ignored.

**7. Commits in this stage** (and this close commit; no `stage-R4-start` tag exists, so from `30a66c0`):
```
c15c2fa test(state): pin which run a step's files come from (R4-1)
4fb95c8 docs(review): R4 triage outcomes
0ea9e05 fix(llm): a model download that ends early is a failure (R4-6)
e106d35 docs: bring the docs, docstrings and plan in line with the code (R4-8, R4-9, R4-12, R4-15, R4-32..R4-34)
b76a5a0 fix(cli): the help lists the registered LLM providers (R4-17)
62bc8c0 test(save): pin a killed save's leftovers and a change another session ran (R4-7, R4-18)
27e494b fix(ui): show an outside error in the chat as plain text (R4-20)
b2f7f0f fix(llm): type two more failures, show an error body's reason, hide an endpoint's password (R4-14, R4-19, R4-21)
3c93840 fix(llm): a server cannot make a call wait with Retry-After (R4-5)
e5ab85a fix(cli): decide the rerun of a failed new in the CLI's guard (R4-11)
10fc574 fix(cli): a new that raised can be rerun; a test comment without history (R4-11, R4-24)
7a485a9 fix(state): keep results, history and parameters when a run or file cannot be used (R4-4, R4-15, R4-16, R4-22)
5264c8b refactor(save): read a per-run file's run where its name is defined (R4-10)
c417480 fix(save): leave out converted poses the last run did not write (R4-3)
16c839a fix(save): check the gate again once the save stops waiting (R4-2)
1af98c7 fix(session): a run counts only for the parameters whose steps it ran (R4-1)
932fb43 docs(review): R4 triage accepted
e351aa9 docs(review): R4 report, before triage
5bccd9f docs(plan): start R4, review design
```
Status: AWAITING ACCEPTANCE

## Acceptance findings
Accepted 2026-12-08 (owner, no findings).

## Delivered
Stages 9-11 were reviewed: 34 findings (1 high, 9 medium, 24 low), all triaged. Every exit criterion held. A
Rerun planned in one of two Sessions open on a Job no longer counted for a change it did not run, the save
gate was checked again when a save stopped waiting, and a bundle left out converted Poses of earlier runs. A
run that could not start kept the Job's results. LLM calls ignored `Retry-After`, and a model download that
ended early was reported as a failure.
