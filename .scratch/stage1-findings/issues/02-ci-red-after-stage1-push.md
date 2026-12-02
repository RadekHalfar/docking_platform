# CI red on the first push of Stage 1 (993e97c)

Status: fixed in fix-ci-after-stage1 (8f5c27b, 92f186b, fbccd4c); Node 20 warnings moved to the plan's Future Work
Found in: `/accept-stage 1`, 2026-12-02. The CI runs were `ci` 46827343168 and `Tests` 46827343075.
Severity: high. CI cannot gate anything until these are fixed. None of them came from a defect in
the platform code. Stage 1 changed the workflows and the guards, and the push waited for
acceptance, so these jobs first ran on that push.

## Failures
1. **`ci` / ratchet**
   - Output: `ruff_baseline grew from 0 to 106`.
   - The base is the push's `before` commit, `98cdbb0`. That commit predates `ruff.toml`'s
     baseline, so the check reads it as 0.
   - Any comparison against a pre-Stage-1 base fails the same way.
   - Likely fix: treat a base without a baseline as "no ratchet yet", or compare from the first
     commit that has one. Not verified.
2. **`Tests` / host tier on ubuntu-latest and windows-latest**
   - Output: `new file left in the repo: orchestrator_output`. Ubuntu reported
     `1598 passed, 86 skipped`; Windows reported `1525 passed, 159 skipped`.
   - Some host-tier test writes the default `orchestrator_output/` in the repo root.
   - Locally the folder already exists, so the guard sees nothing new there.
   - Which test does it is unverified. Find it by running the host tier in a fresh clone.
3. **`Tests` / gui-tier, chemistry, real-docking**
   - Output: `./docker_build.sh: Permission denied` (exit 126).
   - The script is committed as mode 100644. `tools/mutate.sh` and `tools/lock_requirements.sh`
     have the same mode.
   - Fix: `git update-index --chmod=+x`, or have the workflow call `bash docker_build.sh`.

## Also noticed (not failing)
- Every job warns that `actions/checkout@v4`, `actions/setup-python@v5` and
  `gitleaks/gitleaks-action@v2` target Node.js 20, which is deprecated, and are forced onto
  Node 24. Fix: bump the action versions.
