# Stage 1's "pip freeze is a subset of the locks" check reads the `:stage1` images against today's locks

Status: open (needs triage: an owner decision, `/amend-acceptance 1`)
Severity: low (Docker tier only, which CI does not run; no product behaviour affected)
Found in: Stage 18, 2026-12-17, running Stages 1-3's `-m docker` checks at `s18`.

## Evidence
- `tests/acceptance/1/test_stage1_images_and_locks.py::test_pip_freeze_is_a_subset_of_base_plus_the_image_lock`
  runs `pip freeze` in `<image>:stage1` (`IMAGE_TAG = "stage1"`, fixed, not `DOCKING_IMAGE_TAG`)
  and compares it with `requirements/*.txt` as they are in the working tree.
- Stage 18 took pytest, pytest-mock, pytest-cov, coverage, iniconfig, pluggy, pygments and
  packaging out of the runtime locks (EC4). The `:stage1` images still carry them, so all six
  cases fail, for example `mcp-docking-base: installed but not pinned by ('base',): {'coverage':
  '7.18.0', ..., 'pytest': '9.2.0', ...}`.
- Stage 18's acceptance.md lists the Stage 2 and Stage 3 checks of the same kind under "Conflicts
  with frozen checks" (both amended on 2026-12-17); this one was not listed.
- Rebuilding `:stage1` from today's Dockerfiles would make it pass but fake the baseline, so the
  builder does not.

## Recommendation
`/amend-acceptance 1`: compare the `:stage1` images with the locks as they were at
`stage-1-done` (`git show stage-1-done:requirements/<lock>.txt`), or run the check on
`DOCKING_IMAGE_TAG` against today's locks. Either keeps EC5's meaning ("nothing installed that
its locks do not pin"). The second also covers every later image, which `test_stage18_images.py`
now checks for test tooling only.
