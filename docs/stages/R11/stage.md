# Stage R11 - Review: M1 tool services (Tier 3)

Status: DONE (2026-12-23)
Accepted 2026-12-23

Tier: 3 - Module gate for M1 tool services:
the four services (`rcsb_downloader`, `ligand_preparer`, `protein_preparer`,
`moldina_runner`) plus `common/mcp_base`, `common/mcp_client`, `common/pdb_geometry`,
`common/docking_algorithm`, `common/docking_stop`, `common/schemas`.
Covers every stage that touched it: 2, 3, 4, 5, 13, 14, 17, 21, 22. Target range: recorded when it runs.

## Goal
The module's acceptance gate: re-verify that every earlier review's findings about this module
still hold against the finished code, and that the module works end to end as a whole.

This is the gate that decides whether the scientific output can be trusted.

## Scope
- In:
  - the four services and the MCP base
  - the Stage 14 contracts re-checked against the finished code
  - the validation harness re-run
  - the `StructureSource` port and the Pose table parser
  - every R1-R8 and X1 finding that named these files, re-checked
  - a security pass over the services
- Out: the orchestrator (R9), the front ends (R10) and the tooling (R12).

## Exit criteria
- A findings report in `docs/reviews/`, every finding triaged with the owner; a clean pass is
  reported as clean (G5).
- Every earlier finding touching this module re-verified against the finished module, each marked
  holds / fixed / superseded.
- Q1 demonstrated: `-m validation` re-run by the reviewer, all three complexes within 2.0 A, affinities inside the Stage 5 tolerance, and any drift explained with its number.
- Q5 demonstrated: the reviewer's own path-escape probes refused, with and without a valid shared secret.
- Every contract validated against the finished services' real replies.
- Mutation testing on this module's changed files, with surviving mutants listed.
- The module declared done, or the remaining gaps named as stages in the plan.
- Method: `development_process_rules.md` section 4, Tier 3, with a second-model pass.

## Real-data example
The three validation complexes re-docked end to end in a throwaway stack, plus one real multi-ligand batch, with every tool reply validated against its contract.

## Design
### Approach
Full mode (Tier 3 always is). Target range `stage-R11-start` (`92c9cb2`) over the module's whole
path, with every earlier report that named these files re-read for re-verification.

Seven passes, each a fresh-context read-only subagent, run in parallel: `stage-reviewer`; the
`code-review` skill on the Spec and Standards axes with the covered stage files as the spec;
`improve-codebase-architecture` scoped to the module; `/security-review`; `docs-auditor`; and the
mechanical runs (full suite, the container tiers, architecture tests, contracts, ratchet, two
mutation runs). The Tier-3 second opinion ran `stage-reviewer` again on a different model family.

The images were rebuilt at tag `r11` first: the `r10` images predate two `common/` fixes, so the
validation re-dock would otherwise not have exercised the finished code.

### Risks and open questions
- The validation gate is three repeats against a five-repeat baseline, so a PSO affinity median
  can sit just outside its tolerance while the geometry is good (seen once; see the close report).
- An envelope-wide declared-type check (R11-1) widens the `-32602` cases the envelope contract
  documents, so it is a minor contract version and a compatibility review, not a review fix.

## Spec tests
None: a review stage has no acceptance folder.

## Close report (2026-12-23)

**Delivered:** The module gate for M1 ran all seven passes plus a second-model reviewer over the
four tool services and the MCP base as a whole, on images rebuilt at tag `r11` so the finished
code was the code under test. Forty-one findings: four medium ones go to the owner, the rest were
triaged by me and seven were fixed test-first (37 source lines across 6 files). Q1 was demonstrated
by re-docking the three validation complexes end to end, twice, and Q5 by my own path-escape and
authentication probes against a throwaway stack. The findings and their triage are in
`docs/reviews/R11-2026-12-23.md`; M1 is **not** declared done, and its remaining gaps are Stage 24.

**1. Full suite:** `python3 -m pytest -q -p no:cacheprovider` → `8273 passed, 176 skipped, 244
deselected in 1096.92s`, after two failures of the run were resolved: `test_no_path_an_image_copies
_is_checked_out_with_crlf` reported two working-tree files with CRLF, which my own editing had
written (the index was already LF, so nothing committed differed) — restored to LF and green;
`test_the_temp_file_is_unique_per_call_and_beside_the_target` asserted `4 == 3` recorded
`os.replace` calls, because the accepted atomic-write retry retried one busy replace under load —
product behaviour correct, the test counts calls, filed as `.scratch/r11-findings/issues/09`
(needs `/amend-acceptance 6`; passes on its own and in its own file).
Container tiers: chemistry (`mcp-ligand-preparer-test:r11`, the CI file list) → `244 passed`, no
skips; receptor (`mcp-protein-preparer-test:r11`) → `108 passed`, no skips; the live contract tier
`tests/contract/14 -m "docker or integration"` → `7 passed`; validation (`-m validation`, three
complexes in a throwaway stack) → run 1 `1 failed, 14 passed` (the 1STP affinity drift explained
with its numbers in the report), run 2 `15 passed`.
Spec tests: this review has no spec folder (a review stage adds none); the spec folders of the
covered stages ran inside the full suite, and `git diff stage-R11-start..HEAD -- tests/acceptance
tests/characterization tests/contract` is empty.
Lint / types / architecture: `pre-commit run --all-files` (gitleaks, large files, private key,
merge conflicts, ruff, import-linter, mypy) → all passed; `lint-imports` in a throwaway container
→ 8 contracts kept, 0 broken, before and after the `.importlinter` widening of `ca00e99`;
`tools/ratchet.py count` → `ruff_baseline=106 importlinter_ignores=0`, unchanged;
`tools/check_contracts.py` → all valid; `tools/ci_guard.py` → clean.
**Rewires:** none · **Harness:** `git diff --stat stage-R11-start..HEAD -- tests/harness` → no
files changed · `harness-ok` lines: 25, all pre-existing.
**Build mode:** in this session · main-session compactions: not measured.
**Mutation testing:** `tools/mutate.sh --tag r11 common/mcp_base.py common/mcp_client.py
common/pdb_geometry.py common/docking_algorithm.py common/docking_stop.py common/schemas.py
common/mcp_tooling.py services/rcsb_downloader/*.py services/moldina_runner/*.py` → 2642/3636
killed (72.7%), 877 survived, 116 with no tests, 1 timed out; `tools/mutate.sh --tag r11
services/ligand_preparer/*.py services/protein_preparer/*.py` → 613/2949 killed (20.8%), 866
survived, **1469 with no tests** (the chemistry tiers are not in the mutation runner's fast tier,
so most of the two preparers is unmeasured, not untested — recorded as R11-25). Triage: all 60
kernel survivors judged one by one — text or equivalent except seven real gaps in
`common/pdb_geometry.py`, killed by the new tests of `742f463` (`line[22:27]` needed the trypsin
`184A` insertion-code case; after it all seven die). Of the 217 behavioural survivors elsewhere in
run A, 153 sit in the six Windows/WSL launcher functions the review recorded as R11-8, and 441 +
393 sit in the four `server.py` tool-declaration blocks nothing asserts (R11-26). Elsewhere:
counts only.

**2. Unfixed issues:**

| What | Where | Observed how | Recommendation | Recorded in |
|---|---|---|---|---|
| The atomic-write uniqueness spec test counts `os.replace` calls, so the accepted retry reddens it under load | `tests/acceptance/6/test_stage6_atomic_write.py:49` | the full-suite run above: `assert 4 == 3` | fix after `/amend-acceptance 6`: assert three distinct temp paths beside the target, not three calls — the product behaviour is right and the count is not a property worth pinning | `.scratch/r11-findings/issues/09` |
| The 38 findings not fixed in this review | see the report's tables | the seven passes | as triaged there, per finding | `docs/reviews/R11-2026-12-23.md`; issues 01-08; plan Future Work |

**3. Docs updated:** `docs/security.md`, `docs/contracts/rcsb-downloader.md`,
`docs/contracts/moldina-runner.md`, `docs/contracts/protein-preparer.md`,
`docs/contracts/mcp-envelope.md`, `docs/architecture.md`, `docs/MOLDINA_DOCKING.md`,
`docs/PROTEIN_PREPARATION.md`, `docs/SERVICE_SELECTION_AND_DEPENDENCIES.md`, `README.md`,
`common/docking_stop.py` (a stale Revisit note), `docs/plan.md`, `docs/status/` ·
pre-existing drift fixed: all of the above — every one was drift the `docs-auditor` pass found,
not a consequence of this review's own changes · GLOSSARY: no new terms (R11-36 records the
glossary slips still in user-visible text, deferred into the existing R9-28 wording pass).

**4. Acceptance run sheet:** none — a review stage has no `acceptance.md`. Its exit criteria are
checked in the report: the findings report with every finding triaged, every earlier finding
re-verified (the report's Tier-3 table), Q1 and Q5 demonstrated, every contract validated against
real replies, mutation testing with its survivors, and the module's gaps named as Stage 24.

**5. Real-data example:** the three validation complexes re-docked end to end in a throwaway
`dockingtest-*` project on freshly built `r11` images, twice, plus a real multi-ligand download and
pose conversion, with every tool reply validated against its contract.

```
run 1  1HSG 1.266 / 0.898 / 1.838 A   6W63 1.507 / 1.244 / 1.661   1STP 0.436 / 0.480 / 1.601
run 2  1HSG 0.616 / 0.967 / 1.981 A   6W63 1.331 / 1.176 / 1.437   1STP 0.823 / 0.443 / 0.831
vina   run 1  0.389 / 6.203 / 0.813   run 2  0.315 / 6.198 / 0.861
```

Every PSO best and every gated Vina run inside the 2.0 A gate; 6W63's Vina 6.2 A is the recorded
ungated ranking behaviour. Run 1 failed the 1STP/moldina affinity check at median -6.8 against the
recorded -5.7 +/- 1.0; all three repeats found the pose and the baseline's own median mixes hits
and misses, so the score moved with better geometry, not against it, and run 2 passed at -6.5. The
numbers and the reading are in the report. The owner's `mcp-*` containers were untouched and each
throwaway project was torn down.

**6. Secrets scan:** `gitleaks detect --log-opts="stage-R11-start..HEAD"` → 10 commits scanned, no
leaks found; `git diff stage-R11-start..HEAD | grep -nE 'key|token|secret|password|BEGIN .*PRIVATE
KEY|Authorization:|sk-|ghp_|glpat-|AKIA'` → 20 matches, every one prose or an argument name, no
value. `.gitignore` still covers `.env` and `ui_settings/`.

**7. Commits in this stage:**

```
89c1e5f docs(review): report R11 and plan M1's remaining gaps as Stage 24
b37fec9 docs(issues): file review R11's open defects
cfec4c1 docs: correct what the services' pages say about paths, clamping and names
22791f9 fix(ligand-preparer): one unusable ligand id loses only its own poses
ca00e99 fix(architecture): the transport-free contract covers every logic module
12fb671 fix(rcsb-downloader): refuse ligand_ids and formats of the wrong shape
3a7bbf9 fix(moldina-runner): a missing binary says so in the reply
8d9cea8 fix(mcp_base): a body nested past the recursion limit is a parse error
452c42b fix(tests): the Moldina stub carries the settings a co-dock reads
742f463 test(pdb_geometry): pin the fixed columns and the centre's rounding
```

Status: AWAITING ACCEPTANCE.

## Acceptance findings (2026-12-23)
None: accepted as triaged, with no finding overturned.

The acceptance test re-ran the real-data row twice on the `r11` images: redocking validation
`15 passed in 141.07s` and `15 passed in 192.12s` (168.8 s of docking against a 600 s budget), and
the live contract tier `tests/contract/14 -m "docker or integration"` → `7 passed in 46.82s`.

| Complex | PSO RMSD, 3 repeats (gate 2.0 Å) | PSO top affinity, median | Baseline median | Vina RMSD | Vina affinity |
|---|---|---|---|---|---|
| 1HSG / MK1 | 0.519, 0.914, 0.586 | −10.2 | −10.3 | 0.403 | −11.54 (baseline −11.5) |
| 6W63 / X77 | 1.245, 1.379, 1.390 (best mode 1.094, 1.130, 1.390) | −7.9 | −7.4 | 6.196, best mode 1.437 (ungated) | −7.841 (baseline −7.946) |
| 1STP / BTN | 0.448, 0.510, 0.991 | −6.4 | −5.7 | 0.800 | −7.45 (baseline −7.37) |

The review's one affinity drift (1STP at −6.8) did not recur. Every receptor took
`meeko_polymer`/`amber`/`propka`, every ligand `meeko`/`dimorphite-dl` with no fallback, every
pose came back through Meeko, each native ligand was dropped from its own receptor, no pose was an
echo. The owner's `mcp-*` stack and both watched folders were untouched and no throwaway project
was left behind.

## Delivered
The Tier-3 gate for M1 ran in full mode over the module's whole path: `stage-R11-start` (`92c9cb2`)
to `89c1e5f`, 40 files changed, 621 insertions, 52 deletions, of which 37 lines are source.

Seven passes and a second-model `stage-reviewer` produced 41 findings. Seven were fixed test-first,
one commit each: the fixed columns and the centre's rounding in `common/pdb_geometry` pinned after
mutation found seven live gaps there; the Moldina stub given the settings a co-dock reads; a body
nested past the recursion limit answered as a parse error rather than a 500; a missing Moldina
binary named in the reply instead of becoming an internal error; `ligand_ids` and `formats` of the
wrong shape refused by name; the transport-free import contract widened to every logic submodule;
and one unusable ligand id made to lose only its own poses instead of the whole call's. Ten
documentation pages were corrected against the code.

Q1 was demonstrated rather than argued: three complexes re-docked twice end to end on `r11`
images, every pose inside the 2.0 A gate, with the single affinity drift explained by its numbers.
Q5 likewise: path escapes refused `-32602` by argument name, authentication answered before any
path check, a foreign `Host` refused. All six Tools' real replies validated against their schemas.

M1 is not declared done. Four medium findings need the owner — the envelope's missing declared-type
check, a docking box never checked against the receptor, an empty dock that fails naming nothing,
and SDF records dropped without a word — and together they are Stage 24's scope. Nine defects are
filed under `.scratch/r11-findings/issues/`, and ten deferred improvements are in the plan's Future
Work.
