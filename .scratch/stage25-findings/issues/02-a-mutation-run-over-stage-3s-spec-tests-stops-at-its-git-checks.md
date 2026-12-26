# A mutation run over Stage 3's spec tests stops at its git checks

Status: fixed (`e8248f8`, 2026-12-26: the owner chose the untried approach; `.git` is copied into `mutants/`)
Severity: medium (EC7's `--acceptance` works for spec tests that do not ask git about the repository; the owner's real-data command does not run)
Found in: Stage 25 close, 2026-12-26, running the real-data command from `docs/stages/25/acceptance.md`.

## Evidence
- `tools/mutate.sh --tag s25 --tier chemistry --acceptance 3 services/ligand_preparer/chemistry.py`
  → exit 1: `FAILED tests/acceptance/3/test_stage3_docs_and_contract.py::test_the_golden_folder_of_this_stage_is_kept_at_lf`
  (`git ls-files` → `fatal: not a git repository`), `failed to collect stats. runner returned 1`.
- `tools/mutate.sh --tag s25 services/ligand_preparer/chemistry.py` (host tier) → exit 0,
  `mutants: 133`, all "no tests".
- A30 (`-m docker`) is green because it runs `--tier chemistry` without `--acceptance`.
- Stage 3's spec tests ask git about the repository: `git ls-files --eol`, `git log
  stage-3-start..HEAD`, `git status --porcelain`, whether a real input is tracked. mutmut runs
  every test inside its own copy, `mutants/`, which holds only the files `also_copy` names.

## What was tried (patch: `.scratch/stage25-findings/02-attempt.patch`, not committed)
A Docker-tier regression test, `tests/test_mutation_plan.py::test_a_run_over_a_stages_spec_tests_gives_them_the_repositorys_git_history`
(`--acceptance 3` over `common/http_retry.py` in the base image, about 80 s), red at the start.
1. `.git` kept in the container copy, and a run over spec tests copies every top-level entry
   (`also_copy_all` in `tools/mutation.py`'s plan, the listing read in the copy): the spec tests
   then find `GLOSSARY.md` and the docs. Next failure: git lists `mutants/` as untracked.
2. `/mutants/` added to the copy's `.git/info/exclude`. Next failure: the tests ask about paths
   relative to `mutants/`, which git does not track there (`test_the_real_input_of_the_metal_check_is_committed`).
3. `GIT_DIR` and `GIT_WORK_TREE=mutants/` exported (with `core.autocrlf`): every Stage 3 check
   passed (3354 passed), but the variables reach tests that build their own throwaway git
   repository (`tests/test_ratchet.py::TestCounting::test_count_prints_both`, error).

## Proposed fix (one approach not yet tried)
Copy `.git` into `mutants/` itself (name `.git` in `also_copy` for a run over spec tests, and set
`core.autocrlf` in the copy's local config before mutmut starts). Git then discovers the
repository from `mutants/` with `mutants/` as the work tree, and nothing is exported, so tests that
make their own repositories are untouched. Cost: about 42 MB more per copy. Alternative: leave
`--acceptance` as is and document that a stage whose spec tests ask git about the repository
(Stage 3, and any stage with the same checks) cannot be mutation-tested over them; the owner's
real-data command then uses another stage.

## Comments
- 2026-12-26: owner: try copying `.git` into `mutants/`. Done in `e8248f8`: a run with `--acceptance` names every top-level entry of the copy in `also_copy`, `.git` included, and the copy's local config sets `core.autocrlf`. The regression test passed (7 min 51 s); the real-data command then gave 82 killed, 50 survived, 1 segfault of 133 (exit 0). The patch file of the failed attempts was removed.
