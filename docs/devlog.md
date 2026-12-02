# Development log (unplanned fixes)

Fixes made outside a planned stage, newest first. Each entry comes from /log-fix; fixes
between stages are opened by the owner with /approve-fix and accepted with /accept-stage.

<!--
### YYYY-MM-DD — fix-<slug>: <title>
- Status: AWAITING ACCEPTANCE / Accepted YYYY-MM-DD
- Trigger: <what was observed, where, how>
- Root cause and fix: <cause; the fix; why this fix>
- Files: <paths>
- Regression test: <test name, or why none is possible>
- Verified by: <command and result>
- Commits: <short SHAs>
-->

### 2026-12-02 — fix-moldina-exec-bit: the Moldina binary runs from a checkout
- Status: Accepted 2026-12-02
- Trigger: CI `Tests` run 46837939886 on `82f1599`, the push of fix-ci-after-stage1. Only the
  real-docking job failed: both cases raised `PermissionError: [Errno 13] Permission denied:
  '/workspace/Moldina/moldina'`.
- Root cause and fix: `Moldina/moldina` was committed as 100644 from Windows. The live stack
  never hit this, because the moldina image installs its own copy of the binary. The real-docking
  job, though, runs the binary from the checked-out repo. The fix commits it as 100755.
  fix-ci-after-stage1's mode test covered only `*.sh`, so a new test checks every committed ELF
  binary. Two other files have a shebang but stay 100644, because nothing executes them in place:
  `.playbook/pre-push` is a template the playbook copies into `.git/hooks/`, and
  `docker_build.ps1` runs through PowerShell.
- Files: `Moldina/moldina` (mode only), `tests/test_repo_layout.py`
- Regression test: `tests/test_repo_layout.py::test_committed_binaries_are_executable`. It failed
  before the fix with `{'Moldina/moldina': '100644'}`.
- Verified by:
  - The CI scenario run locally: `git archive <ref>` extracted in `mcp-ligand-preparer:stage1`,
    then `pytest tests/test_real_docking.py -m image`. Before the fix: `-rw-r--r--`, 2 failed.
    After it: `-rwxr-xr-x`, 2 passed.
  - A fresh clone: `python3 -m pytest -q` gave `1594 passed, 95 skipped, 37 deselected`.
  - `pre-commit run --all-files`: every hook passed. gitleaks over the fix's commits: no leaks.
- Commits: `82bebdd`

### 2026-12-02 — fix-ci-after-stage1: CI green on the first push of Stage 1
- Status: Accepted 2026-12-02
- Trigger: `/accept-stage 1` pushed `993e97c`. In `ci` run 46827343168 the ratchet failed
  (`ruff_baseline grew from 0 to 106`). In `Tests` run 46827343075 the host tier failed on
  ubuntu and windows (`new file left in the repo: orchestrator_output`), and gui-tier,
  chemistry and real-docking failed on `./docker_build.sh: Permission denied` (exit 126).
- Root cause and fix: Stage 1 changed the workflows and the guards, but the push waited for
  acceptance, so CI had never run them.
  - (1) The ratchet compared against `98cdbb0`, which has no `ruff.toml`. A missing file counted
    as 0. Now a count whose file is absent at the base is reported and not compared, because
    there is no baseline there to grow.
  - (2) A frozen acceptance test writes a probe job under `./orchestrator_output` and cleans up
    to that folder, assuming it exists. Locally it did; on a fresh checkout it did not. Both
    compose bind-mount folders are now tracked with a `.gitkeep`. That also stops Docker creating
    them root-owned. The frozen test is unchanged.
  - (3) The `.sh` scripts were committed 100644 from Windows. They are now 100755.
- Files: `tools/ratchet.py`, `tests/test_ratchet.py`, `.gitignore`, `orchestrator_output/.gitkeep`,
  `demo_output/.gitkeep`, `tests/test_repo_layout.py`, `docker_build.sh`, `installer/build.sh`,
  `tools/lock_requirements.sh`, `tools/mutate.sh` (mode only)
- Regression test: `tests/test_ratchet.py::TestCheck::test_a_base_without_the_file_has_no_baseline_to_grow`,
  `tests/test_repo_layout.py::test_compose_output_folders_exist_in_a_fresh_checkout`,
  `tests/test_repo_layout.py::test_shell_scripts_are_committed_executable`. Each was red before
  its fix.
- Verified by:
  - A fresh clone of the fix's HEAD with a probe plugin. Before the fix, the folder appeared after
    the `new-job-folder-in-orchestrator_output` acceptance case. After it, `python3 -m pytest -q`
    gave `1593 passed, 95 skipped, 37 deselected` and no guard report.
  - `python3 tools/ratchet.py check --base 98cdbb0` exits 0
    (`ruff_baseline: no ruff.toml at the base -> 106`).
  - `pre-commit run --all-files`: every hook passed. gitleaks over the fix's commits: no leaks.
  - The image jobs (gui-tier, chemistry, real-docking) can only be shown green by CI after the push.
- Commits: `8f5c27b`, `92f186b`, `fbccd4c`
