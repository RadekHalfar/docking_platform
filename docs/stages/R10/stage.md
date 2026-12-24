# Stage R10 - Review: M3 front ends (Tier 3)

Status: DONE (2026-12-23)
Accepted 2026-12-23

Tier: 3 - Module gate for M3 front ends:
`ui/`, `ui/core/`, `ui_nice/`, `nlp_orchestrator.py`.
Covers every stage that touched it: 7, 8, 10, 16, 20. Target: the module's whole path at `stage-R10-start` (`14ee781`); the review's commits `14ee781..HEAD`.

## Goal
The module's acceptance gate: re-verify that every earlier review's findings about this module
still hold against the finished code, and that the module works end to end as a whole.

It also carries the hand review that import-linter cannot do for `nlp_orchestrator.py` (CF-9).

## Scope
- In:
  - M3's views and core, the Session and Intent modules as the front ends use them
  - the save and run gates, the Comparison cross-version warning, the settings surface after Stage 16
  - a hand review of `nlp_orchestrator.py`'s imports and remaining responsibilities, on top of Stage 10's allow-list proxy
  - every R1-R8 finding that named these files, re-checked
  - a headless browser pass over the real GUI
- Out: orchestrator internals (R9), tool services (R11), installer and tooling (R12).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner; a clean pass is
  reported as clean (G5).
- Every earlier finding touching this module re-verified against the finished module, each marked
  holds / fixed / superseded.
- Q3 demonstrated by the reviewer: the shared command table run against both front ends with identical outcomes and identical files on disk.
- `nlp_orchestrator.py`'s remaining responsibilities listed, with anything that is still a Session rule reported as a finding.
- Mutation testing on this module's changed files, with surviving mutants listed.
- The module declared done, or the remaining gaps named as stages in the plan.
- Method: `development_process_rules.md` section 4, Tier 3, with a second-model pass.

## Real-data example
One real Session driven through the GUI in a headless browser and the same Session driven through the CLI: identical Revisions, identical inputs and identical derived files. The Poses are exempt: docking is unseeded and no seed is recorded (R10-14; relaxed 2026-12-24 by the owner's decision, Stage 23), so two docks of the same inputs may differ there.

## Design
### Approach
### Risks and open questions

## Spec tests
None: a review stage has no acceptance folder.

## Close report (2026-12-22)

**Delivered:** The module gate for M3 ran all seven passes plus a second-model reviewer over the
front ends as a whole. Nothing an earlier review found has regressed; one high finding (a geometry
command taking its box from the previous protein's receptor) was reproduced and fixed, with ten
more fixed test-first behind it. Q3 was demonstrated by the shared command table and by one real
Session driven through both front ends, which agreed on every file but the Poses. The findings and
their triage are in `docs/reviews/R10-2026-12-22.md`; M3 is not declared done, and its remaining
gaps are Stage 23.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `8261 passed, 171 skipped, 244
deselected in 1337.14s` · GUI tier (`mcp-docking-ui-test:r10`, the CI `gui-tier` file list) → 291
passed; the three files commented after the suite run re-checked: host `396 passed, 1 skipped`,
GUI `72 passed` · spec tests: this review has no spec folder (a review stage adds none); the spec
folders of the covered stages ran inside the full suite, and `git diff stage-R10-start..HEAD --
tests/acceptance tests/characterization tests/contract` is empty · lint / types / architecture:
`pre-commit` (gitleaks, large files, private key, merge conflicts, ruff, import-linter, mypy)
passed on every commit; `lint-imports` in a throwaway container → 8 contracts kept, 0 broken;
`tools/ratchet.py count` → `ruff_baseline=106 importlinter_ignores=0`, unchanged;
`tools/check_contracts.py` and `tools/ci_guard.py` clean.
**Rewires:** none · **Harness:** `git diff --stat stage-R10-start..HEAD -- tests/harness` → no
files changed · `harness-ok` lines: 25, all pre-existing.
**Build mode:** in this session · main-session compactions: not measured.
**Mutation testing:** `tools/mutate.sh --tag r9 ui/core/*.py ui/*.py` → 3275/3735 killed (87.7%),
352 survived, 106 with no tests, 2 timed out (24 min); `tools/mutate.sh --tag r10
nlp_orchestrator.py` → 1648/2621 killed (62.9%), 899 survived, 65 timed out, 9 with no tests ·
not covered (budget): none of the module's files · triage: the 81 `ui` survivors in state-bearing
and security functions were judged one by one — 3 real gaps, killed by new tests in `4f34c99`; 3
still open (`.scratch/r10-findings/issues/02`); 13 killed by the spec or GUI tiers, which the
runner cannot see; the rest equivalent or text-only. Of the 899 CLI survivors the runner printed
diffs for 590: 413 change only printed text, a prompt or an argparse help string, 64 are
behavioural and 113 replace an argument of a print, prompt or argparse call. Every behavioural one
sits in a function R10-17 or R10-21 already names, except `_handle_save_results`' `scope` and
`recheck`, which went to the tracker.

**2. Unfixed issues:** 39 findings left unfixed, each triaged in
`docs/reviews/R10-2026-12-22.md` — seven as owner decisions (R10-12 to R10-20), the rest deferred
with a reason. Their homes: `.scratch/r10-findings/issues/01` (the GUI write handlers report only
form and value failures), `/02` (three state-bearing functions with no test, five public functions
with no docstring), `/03` (three small GUI page fixes), comments added to
`.scratch/r6-findings/issues/05` (the `/files` half fixed, the picker half open) and `/08` (upload
bounds), and 13 new Future Work rows in `docs/plan.md`. Defects this review closed:
`.scratch/stage12-findings/issues/01`'s GUI half (`af3faa1`). Three deferred findings whose trigger
lives in code carry a comment at the fix site: `PICKER_DEFAULT_BOX_SIZE` in `ui/core/box_picker.py`,
`collect_form_params` in `ui/core/form.py`, `_read_text` in `ui_nice/box_picker_panel.py`.

**3. Docs updated:** `docs/VERBOSITY_LEVELS.md`, `docs/BATCH_DOCKING.md`, `docs/plan.md` (three
stale rows, two duplicate Future Work rows, 13 new rows), `nlp_orchestrator.py`'s `--verbose` help
and one docstring, `docs/reviews/R10-2026-12-22.md` (new) · pre-existing drift fixed: the same
files · GLOSSARY: no new terms; the "Session" collision is R10-18, an owner decision.

**4. Acceptance run sheet:** this review has no `acceptance.md`; its exit criteria are the run
sheet, and each is answered in the report — findings report, every earlier finding re-verified, Q3
demonstrated, `nlp_orchestrator.py`'s responsibilities listed, mutation survivors listed, the
module not declared done with its gaps named, and the second-model pass run.
Executable acceptance tests: the covered stages' spec folders, inside the full suite above ·
acceptance files unchanged since approval: yes.

**5. Real-data example:** one Session — 1HSG/MK1, centre 13.0 22.5 5.6, box 20, Moldina,
exhaustiveness 1; change the centre and redock; restore revision 1 and rerun; save scope all —
driven through the GUI in a headless browser and through the CLI in a throwaway stack
(`dockingtest-a64c3bd9`, torn down; the live `mcp-*` stack untouched; local MetaCentrum LLM, no
paid call):

```
manifest.json          12 events, identical
run_record.json        3 runs, parameter revisions 1/7/10, end 6/9/12, identical
rev_*/parameters.json  identical but box_size [20.0, 20.0, 20.0] (GUI) / [20, 20, 20] (CLI)
prepared files         byte-identical
bundle r10_bundle      same file list, same scope, same source_revision 12
poses                  differ: GUI run 1 -8.9 kcal/mol, 15 poses; run 3 -8.6, 14 poses, same params
job.log                max_workers None -> 8 (GUI) / None -> 1 (CLI), expected
```

The pose difference is R10-14: Moldina is unseeded and no seed is recorded, so "identical saved
bundle contents" cannot be met exactly — an owner decision on the criterion.

**6. Secrets scan:** `gitleaks detect --log-opts="stage-R10-start..HEAD"` → 11 commits scanned, no
leaks; `git diff stage-R10-start..HEAD | grep -nE 'key|token|secret|...'` → matches are prose and
variable names only, no values. `.gitignore` covers `.env`, `.env.*` and `ui_settings/`.

**7. Commits in this stage:**
```
ceb325a docs(R10): the review report, its triage and the deferred findings' triggers
454434a docs(R10): the verbosity and batch pages, the CLI help and three plan rows match the code
4f34c99 test(gui): pin the redock replace, the blank key field and the default endpoint (R10-11)
435c3ca fix(gui): a geometry read keeps to its session, and a failed prep start is reported (R10-9, R10-10)
af3faa1 fix(gui): a box of fewer than three numbers is not half-applied (R10-8)
d6b09b8 fix(gui): LLM text echoed into the page goes in as text (R10-6, R10-7)
1a3f0d7 fix(gui): a download is served from the descriptor its check opened (R10-5)
ec95e47 fix(gui): the form refuses a non-finite pH, box or exhaustiveness (R10-4)
4caf3b9 fix(gui): an unreadable or busy revision history is answered, not raised (R10-3)
ea991d9 fix(session): a geometry command refuses a receptor of another protein (R10-1)
2863289 fix(gui): a failed Intent recognition leaves the chat input usable (R10-2)
62583e9 docs(R10): open review R10; target recorded
```
Status: AWAITING ACCEPTANCE

## Acceptance findings
CI on the accepted commit (`7977672`, run 51290487194) is red in one job: `test (windows-latest)`,
`tests/test_ui_core_results_view.py::test_open_job_file_refuses_a_file_swapped_for_a_symlink_after_the_check`
→ `assert 11 is None`. Windows has no `O_NOFOLLOW`, so `open_job_file` follows a link swapped in
after the check and returns a descriptor; the runner may create symlinks, so the test runs there
where it skips on the owner's machine and on Linux it passes. The route is safe in the Linux
container the GUI ships in, and unsafe when `ui_nice` is run directly on Windows. The fix is to
confirm after the open that the descriptor is the file the check saw (`os.fstat` against
`os.lstat`), which also holds where `O_NOFOLLOW` is missing. Fixed in
`fix-results-view-nofollow` (`f3615a5`, `docs/devlog.md`), accepted 2026-12-23.

Otherwise accepted as triaged on 2026-12-23. The nine owner decisions (R10-12 to R10-20) stay open
and feed Stage 23 and R12; they are carried in the plan's "Next step".

## Delivered
- `docs/reviews/R10-2026-12-22.md`: the findings report — 50 findings (1 high, 12 medium, 37 low),
  every one triaged, with the owner decisions in their own table and a clean pass reported as clean.
- Every earlier finding that named these files re-verified by both main reviewers: nothing
  regressed; five hold only partly; R3-5 is superseded by the run record.
- Q3 demonstrated: the shared command table run against both front ends, plus one real Session
  driven through the GUI in a headless browser and through the CLI in a throwaway stack. Identical
  manifest, run record, checkpoints and byte-identical prepared files; the differences that remain
  are R10-12 (the parity rule), R10-14 (unseeded docking), R10-15 and R10-16.
- `nlp_orchestrator.py`'s responsibilities listed by hand (CF-9): its imports are clean apart from
  R8-8, and three Session rules still live in it (R10-21).
- Mutation testing over both halves of the module, with the survivors triaged and listed.
- Eleven findings fixed test-first, one commit each: R10-1 to R10-11.
- M3 is **not** declared done: its remaining gaps are Stage 23 (R10-21, R10-22, and R10-12 once the
  owner has decided the parity rule).
