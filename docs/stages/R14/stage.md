# R14 - review: Stages 26-28 (Tier 2)

Status: DONE (2026-12-29)
Accepted 2026-12-29 (report `docs/reviews/R14-2026-12-28.md`), with the batch 26 27 28
Batch: 26 27 28 → review R14

## Goal
Review the batch of Stages 26, 27 and 28 against their designs, and check both sides of the three
additive contract changes the batch makes.

## Scope
- The Tier-2 review axes over `stage-26-start..HEAD`.
- The compatibility checks of the contract changes: `run_docking`'s `seed` (1.5.0), the job folder's
  progress snapshot and `parameters_<run_id>.txt` (1.4.0), the saved bundle's `metadata.json`
  (1.3.0) and `prepare_proteins`' `dropped_residue_ids` and `renumbered_residues` (1.4.0) —
  producer, consumers, the committed examples, and each side's pinned copy.
- Whether the amendments the batch carried (`/amend-acceptance 4`, `10`, `20`, `24`) left the
  amended checks pinning promises rather than structure.
- The Future Work rows each stage declined, re-read against the code the batch leaves behind:
  the progress file's stale `running`, `log_path`'s asymmetry, R11-28/R11-30's `entry` dict,
  R12-41's URL table and R11-8's launcher split.
- Triage of its own findings; the owner's decisions wait for the acceptance stop.

## Exit criteria
The review's own, as the batch's approval set them:

1. Every exit criterion of Stages 26, 27 and 28 is met by the code, and each stage's frozen checks
   pin the promise rather than the construction.
2. Each stage's detailed design, which the owner has not seen, is listed decision by decision with
   whether the code conforms.
3. Both sides of the four contract changes agree: producer, consumers, the committed examples and
   each side's pinned copy.
4. Every finding is triaged, with the owner's decisions left for the acceptance stop.

## Target
Range `stage-26-start..HEAD` = `7513885..abb1815`, 48 commits, 13 changed source files (502 changed
lines in the source dirs), the working tree clean. Mode: **full** (the plan's profile is Full, and
the diff is over the light-mode line count).

## Close report (2026-12-29)

**Delivered:** The review of batch 26 27 28 ran in full mode: the main reviewer, both axes of
code-review, a security pass, a docs audit and the mechanical runs, with two mutation runs over the
two batch files no close report had measured. It found 30 findings, none high. Twenty-six are
fixed here in ten commits — the unenforced `seed` contract, the validation report that was not on
disk when the first complex fell over, the look-alike digit that ended preparation with a bare
`ValueError`, the shared scratch names in the paired write, the qualifier that worked at one space
only, the `"seed": null` the job-folder schema refuses, and seventeen documentation gaps, chief
among them a service API reference that never heard of the seed and a benchmark note still saying
3PTB's receptor can only be built by the fallback writer. Four are left for the owner, three
because the fix needs a spec test amended.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `9298 passed, 191 skipped, 267
deselected in 1300.03s`, exit 0, no "test-suite guards" section · the covered stages' spec sets ran inside it (`tests/acceptance/26`
35 passed, `27` 57 passed, `28` 29 passed 2 skipped on the host, plus their image tiers below) ·
image tiers on `s28`, all four re-run at the final commit: gui **297 passed**, chemistry
**259 passed**, receptor **121 passed**, real-dock **6 passed**. The chemistry run caught a
regression of this review's own: declaring `run_docking`'s `seed` an `integer` (R14-1) gave the
contract probe a type its sample map had no entry for, so two of its checks ended in a `KeyError`
instead of exercising the Tool. They skip on the host without RDKit, which is why only this tier
saw it; fixed in `db02572`, and the two checks now run (257 → 259) · redocking validation `15 passed in 180.71s` · `pre-commit run --all-files`
(ruff, mypy baseline 0, import-linter, gitleaks) **Passed** · `tools/check_contracts.py` all valid ·
`tools/ci_guard.py` exit 0 · ratchet `ruff_baseline=88, importlinter_ignores=0`, unchanged.
A note on the guard line: three earlier full runs printed a "test-suite guards" section naming a
file this session had edited **while the run was in progress** (`tests/test_protein_preparer.py`,
then `docs/reviews/R14-2026-12-28.md` twice). The guard was right each time and the cause was mine,
not the suite's. The run above is the one taken at the final commit with nothing touched, and it
prints no such section.
**Rewires:** none · **Harness:** `tests/harness/workflow_replies.py` (the fake reports a `seed`,
R14-12) · `harness-ok` lines: none added.
**Build mode:** in this session; five independent passes, four of them as subagents.
**Mutation testing:** two runs, reported in the review report's Mechanical section:
`nlp_orchestrator.py` with `--acceptance 26` → **1595/2578 killed**, 914 survived, 69 timeouts
(Stage 26's acceptance asked this review for exactly this; the branch the stage added to
`_dispatch_intent` has no survivor) · `services/protein_preparer/__init__.py` in the receptor tier
with `--acceptance 28` → **447/673 killed**, 222 survived, 4 timeouts; one survivor in the changed
function was real and is fixed (`dfaf19f`), thirteen are equivalent. Not covered:
`services/protein_preparer/server.py` (R14-6).

**2. Unfixed issues:** the four under "Owner decisions" in the review report (R14-2 the
clarification filter's reach, R14-6 the structural `returns=` check, R14-D5b Stage 24's changelog
row, R14-S5 the `cpu` line published as additive), plus the low findings triaged "deferred" or
"accepted risk" there (R14-8, R14-S6, R14-S3, R14-S4, R14-Std3 … R14-Std7). Each is recorded in its
one home: `.scratch/stage28-findings/issues/01` and `02` for the two amendment questions, and four
Future Work rows in `docs/plan.md` (the run command that names nothing to dock, the truncated-line
narrowing, the residue triple wanting a type, and the 23 unprinted mutant diffs).

**3. Docs updated:** `docs/API.md`, `docs/MOLDINA_DOCKING.md`, `docs/benchmarks/redocking.md`,
`docs/contracts/moldina-runner.md`, `docs/contracts/protein-preparer.md`,
`docs/PROTEIN_PREPARATION.md`, `docs/GUI_GUIDE.md`, `docs/DOCKER_DEPLOYMENT.md`,
`docs/architecture.md`, `docs/DOCKING_PARAMETERS.md`, `GLOSSARY.md`, `README.md`,
`contracts/moldina-runner/moldina-runner.v1.schema.json` · pre-existing drift fixed: the `common/`
tree in the README was four modules out of date, and the `tools/` row of the module map two
imports · GLOSSARY: no new term; two entries corrected.

**4. Acceptance run sheet:** a review has no `acceptance.md`; its checks are the passes above and
its exit criteria at the head of this file. Each is met: every EC of all three stages maps to a
named check and the ones read assert the promise (EC1); each stage's detailed design is listed
decision by decision in the report (EC2); both sides of the four contract changes agree, with the
one non-additive change named out loud for the owner (EC3); every finding is triaged (EC4).

**5. Real-data example:** the batch's own, re-run for this review: the redocking validation on
`s28` images (`15 passed in 180.71s`, every RMSD gate held, `errors: []`) and 3PTB prepared through
the real services (`meeko_polymer`, `amber`, `propka`, `renumbered_residues {A/184A: 246, A/188A:
247, A/221A: 248}`), both recorded in `docs/stages/28/stage.md`. The review added no behaviour of
its own that real data could show beyond those.

**6. Secrets scan:** `gitleaks detect --log-opts="stage-R14-start..HEAD"` → 10 commits scanned, no
leaks found; the diff grep returns only the word `secrets` in `secrets.randbelow`, prose about the
envelope's shared secret, and the report's own sentences. `.gitignore` unchanged and still covers
the secret-bearing files.

**7. Commits in this review:**
```
db02572 test(contract): the contract probe can sample an integer argument
e02a42d docs(R14): close report, the review awaits acceptance
dfaf19f test(receptor): the polymer path passes a request's own values on
02a710e docs(R14): the review report and the rows it defers
d36bb02 docs(plan): two fixed rows go, three statements are corrected
19e386b docs: the seed reaches the service references, and 3PTB prepares
cd5d821 fix(receptor): a failure part-way through a write leaves no scratch file
ee4638d fix(docking): a run without a seed leaves the key out of its snapshot
f1b5ef0 fix(receptor): the receptor pair is staged under names of its own
0b96370 fix(docking): a seed the Tool does not accept is refused
49e2aa7 fix(receptor): a look-alike digit is not read as a residue number
0104cb0 fix(validation): the report is on disk before the first complex
```
`f1b5ef0` also carries R14-7's fix, whose files were still staged from a commit ruff had refused;
the review report says so where a reader of the log would notice.

**Planning ahead (P-2.1):** nothing to plan. R14 is the last row of the plan's stage table, so
there are no next stages to design. What comes after this acceptance is a question for the owner,
in the Next step below.

Status: DONE — accepted by the owner on 2026-12-29, with the batch 26 27 28

## Acceptance findings (2026-12-29)

The acceptance push turned the `ci` workflow's `ratchet` job red: `noqa grew from 216 to 221` over
the pushed range (`de3e042..e105397`, the batch's 72 commits), naming
`tests/acceptance/27/stage27_support.py` (BLE001), both stage-28 acceptance files that import
`stage28_support` (E402) and two further E402 imports in `tools/redocking_run.py`. The counter was
never measured while the batch was built: `tools/ratchet.py count` reported `ruff_baseline` and
`importlinter_ignores` only, so the `noqa` figure could be read only with a base ref. Three of the
five are in frozen spec files. It is a fix of its own, not a reopening of this review; every other
job of both workflows passed. Taken by `fix-ci-ratchet-noqa` (`ff53c47`, 2026-12-29): `count` now
reports every counter `check` compares. The suppressions themselves stay — `python -I` forces the
launcher's import pattern — with the reason in the plan's Future Work.
