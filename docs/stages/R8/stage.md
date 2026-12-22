# Stage R8 - Review: Stages 20-22 (Tier 2)

Status: DONE (2026-12-22)
Accepted 2026-12-22 (`/accept-stage R8 accepted`, which accepts the batch 20 21 22 too)

Tier: 2 - Covers: Stages 20, 21, 22 - Target range: R7's end commit to this review's end commit; the next
review starts at that end commit, so nothing falls between two reviews.

## Goal
Check the last structural stages - one Intent module, one Pose table parser, one RCSB port - and the import ratchet at zero.

## Scope
- In:
  - the exit criteria and spec tests of Stages 20-22
  - `.importlinter` confirmed at 0 exceptions, with the architecture pass run against the contracts as they now stand
  - the message-to-Intent table re-run by the reviewer against both front ends
  - the pose parser's golden fixtures read for a rule the old code applied and the new one drops
  - ADR 0001's note on the flat-module decision (CF-11)
- Out: the module gates themselves (R9-R12).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner, each deferred one
  given its one home (the issue tracker, Future Work, or a ratchet comment); a clean pass is
  reported as clean (G5).
- Each covered stage's exit criteria re-verified against the code, not against its close report.
- Mechanical runs recorded:
  - host tier, GUI tier, chemistry tier, contract tier, `lint-imports`, ruff, mypy, and mutation testing on the changed files
- Method: `development_process_rules.md` section 4.

## Real-data example
none: review stage, no new behaviour.

## Design
### Approach
### Risks and open questions

## Spec tests
None: a review stage has no acceptance folder.

## Close report (2026-12-22)

**Delivered:** The review ran five passes over `4918e14..dc8ab45`: stage-reviewer, code-review on two axes, security and docs-auditor. It also ran the mechanical tiers, and wrote `docs/reviews/R8-2026-12-22.md` with 32 findings (1 high, 6 medium, 25 low). The high finding (R8-1) was fixed: a GUI undo whose revision the LLM classifier gave as a word now asks which revision, and the chat drawer answers any failure while acting on an Intent. The other fixes:
- the search reply's typed errors (R8-5), with the fake normalising hit ids as the adapter does (R8-23);
- the downloader's test gaps (R8-4);
- the CLI's own `new`/`then` regex (R8-7);
- `__all__` (R8-12);
- the URL functions (R8-17);
- eleven docs items.

R8-2, R8-3 and R8-8 change frozen checks and wait for the owner.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `8195 passed, 168 skipped, 244 deselected in 1176.30s` · GUI tier (`mcp-docking-ui-test:r7`) → `291 passed` · chemistry tier (`mcp-ligand-preparer-test:r7`) → `240 passed` (before the fixes; none touched its files) · `pre-commit run --all-files` (ruff, mypy, gitleaks, import-linter hook) → all passed · `lint-imports` → 8 kept, 0 broken · `tools/check_contracts.py` → all valid · `tools/ratchet.py count` → `ruff_baseline=106 importlinter_ignores=0` · `tools/ci_guard.py` → clean
**Rewires:** none · **Harness:** `tests/harness/__init__.py` (4 lines marked, R8-14) · new `harness-ok` lines:
- `tests/harness/__init__.py` `scripted_input`: "the one typed message, then end of input as the terminal gives it";
- `cli_turn`'s return: "\"none\" names a turn with no reply";
- `gui_turn`'s LLM choice: "the test asks for a GUI with or without an LLM";
- `gui_turn`'s kind: "names what submit did when no handler was recorded".

**Build mode:** in this session · main-session compactions: not measured
**Mutation testing:** the plan names no mutation targets.
- The review fixes: `tools/mutate.sh --tag r7 services/rcsb_downloader/structure_source.py services/rcsb_downloader/structure_source_fake.py services/llm_orchestrator/intent.py` → 625/635. Two new survivors in `_hits`' message, killed by `2fc1677` (`structure_source.py` then 205/207).
- The survivors left are the equivalents Stages 20 and 22 argued and the reviewer re-checked: `is_probable_component_id` #7, `_typed` #11, `deterministic_intent` #112 and #140, `split_command_sequence` #3, #5 and #16, `classify_session_intent` #4.
- `services/rcsb_downloader/__init__.py` with R8-4's tests: 476/540, every named survivor killed but `search_ligands` #9 (equivalent: the cache key's case).
- `ui/core/sessions.py` and `ui_nice/chat_drawer.py` were not mutated: one guard line each, pinned by the new tests.

**2. Unfixed issues:** the report's Owner decisions (R8-2, R8-3, R8-8, O-1 to O-7) and its deferred and accepted lows (R8-6, R8-10, R8-11, R8-15, R8-16, R8-18, R8-20, R8-21 as Future Work, R8-22's `as_result`).
- The R8-4 tests landed in the ADR commit `3647e65` through a `commit -a`. The content is right; splitting it would be a history rewrite, so it stays.
- None other found.

**3. Docs updated:** `docs/adr/0001-architecture-level.md`, `docs/architecture.md`, `docs/LLM_ORCHESTRATION.md`, `README.md`, `GLOSSARY.md`, `.importlinter`, `docs/plan.md` (CF-11, the classifier-latency row, two Future Work rows), `docs/status/status.json` · pre-existing drift fixed: ADR 0001's contracts bullet; the status page, last updated at Stage 12b · GLOSSARY: **Mode table**, **Structure source**, the **Intent** kinds

**4. Acceptance run sheet:** a review has no `acceptance.md`; the owner's checks are those of Stages 20, 21 and 22 (their close reports carry the run sheets).

**5. Real-data example:** none: review stage, no new behaviour.

**6. Secrets scan:** `gitleaks detect --log-opts="stage-R8-start..HEAD"` → no leaks found; the keyword grep hits only `__all__` names and the report's own text

**7. Commits in this stage:**
```
2fc1677 test(rcsb): pin the unreadable result_set message (R8-5)
c417c41 docs(status): stages 13 to R7 done; 20 to 22 and R8 built, awaiting the owner
6a5d45a test(harness): the turn functions' branches carry their harness-ok reasons (R8-14)
6dbec8f docs(plan): Future Work row for Intent kinds as a type (R8-21)
96c0ef1 docs(rcsb): http= is the wire seam for tests, with its Future Work row (R8-9)
be18a37 fix(rcsb): the fake normalises search hit ids as the adapter does (R8-23)
519aaa1 refactor(rcsb): one pair of URL functions for files and components (R8-17)
c4ba0ed refactor(rcsb): the phrase search is a plain fallback, not an assert (R8-32)
900bba2 fix(rcsb): a search reply with an unreadable hit is a BadResponse (R8-5)
26aa1f8 test(rcsb): the structure-source tests' docstring names no stage (R8-13)
5a94689 refactor(ui): llm_settings and results_view name their exports in __all__ (R8-12)
a7ad0c2 docs(intent): the classifier sets scope on every Intent (R8-19)
a6b4779 refactor(intent): the save-scope map is built once, at module level (R8-22)
e9b021c refactor(intent): the CLI's chain note asks the intent module (R8-7)
8adf815 docs(plan): CF-11 names the three slice triggers ADR 0001 records (R8-30)
aebf749 docs(plan): the classifier-latency row names every GUI handler it can reach (R8-31)
82f9c28 docs(importlinter): the ratchet comment states the rule, not its history (R8-29)
1d5f59a docs(glossary): Mode table, Structure source, and every Intent kind (R8-28)
94f1b3d docs(readme): the repository tree names intent, pose_table and structure_source (R8-27)
e8eec45 docs(architecture): RCSB's port lives in structure_source; the downloader builds it (R8-26)
b6f3a32 docs(architecture): the CLI's import of the component-ID check (R8-8)
e28aeec docs(llm): only the CLI splits chained commands (R8-25)
3647e65 docs(adr): ADR 0001 names the contracts and both true-external ports as they are (R8-24)
a8825dd fix(gui): an undo name that is not a number asks which revision (R8-1)
602a2e7 docs(R8): review report
```
Status: DONE (2026-12-22)

## Acceptance findings

## Delivered
Review R8 ran on 2026-12-22 and reported 32 findings in `docs/reviews/R8-2026-12-22.md`. The high finding and the in-contract medium and low ones were fixed, one commit each. Three medium findings that would change frozen checks were left for the owner.
