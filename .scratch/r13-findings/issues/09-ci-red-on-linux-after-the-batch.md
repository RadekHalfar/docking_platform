# CI's `Tests` workflow is red on Linux after the batch 23 24 25

Status: resolved (`fix-ci-after-r13`, `9ed8a03`; the Linux command for the host tier is in `docs/DOCKER_DEPLOYMENT.md`)
Severity: medium (two CI jobs red; test support only, no product defect)
Found in: CI run 52082990683 on `8c1c1f5`, 2026-12-27.

## Evidence
All three pass or are not run on the Windows host. The first two were reproduced, and their fixes
tried, in a Linux container (`mcp-docking-base-test:s25`, uid 1000): 3 failed and 2 errors before,
46 passed after.

1. `test (ubuntu-latest)`, three EC5 checks of Stage 19's installer: `tests/installer_fakes.py`
   `World.make_temp_dir` makes its folder with a plain `mkdir` (0755), and the checks ask for 0700.
   The real `Host.make_temp_dir` uses `mkdtemp` (0700).
2. `test (ubuntu-latest)`, Stage 23's A13 (a run going in another process), cli and gui:
   `[Errno 13] Permission denied: '/app/out'`. The other process starts in the test's temp folder,
   the orchestrator takes its working folder as the workspace, and so maps the Job's paths to
   `/app/...`, which the fake Tool services then write to. On Windows the same test passes and
   leaves files in `C:\app\out`, outside its temp folder.
3. `real-docking`, both algorithms: `tests/test_real_docking.py` docks with a 20 A box at the centre
   of a four-atom protein whose atoms are all outside it. Stage 24's refusal of a box that holds no
   receptor atom is right to stop it. With a 40 A box both docks pass (tried in the `s25`
   ligand-preparer image).

Review R13 did not see them: its full host runs were on Windows, and its report does not list a run
of the real-dock tier.

## Proposed fix
1. `World.make_temp_dir`: `mkdir(mode=0o700, ...)`.
2. `tests/harness/__init__.py` `orchestrator`: set the workspace to the repository, as it is for a
   test in the suite's own process. No frozen file changes.
3. `tests/test_real_docking.py`: a box that holds the protein (40 A).
4. A Linux run of the host tier and the real-dock tier belong in a review's mechanical runs.
