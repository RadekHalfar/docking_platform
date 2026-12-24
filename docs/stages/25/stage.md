# Stage 25 - M4 hardening (the Q6 guards, the ratchet, the installer under WSL, mutation over the image tiers)

Status: NOT PLANNED (waiting on R12's owner decisions R12-18..R12-21)

## Goal
Close the gaps review R12 found in M4 (entry points and tooling) that need a planned stage, so
that M4 can be declared done (`docs/reviews/R12-2026-12-24.md`, verdict).

## Scope
- In (R12's owner decisions, each still to decide):
  - R12-18: the default tier's guards do not see a socket opened by a child process, UDP, an
    asyncio connect on Windows, `os.system("docker …")` or a shell string that runs `docker`
    after another command, and the repo-write guard compares names only, so a tracked file
    rewritten in place leaves no trace (Q6). Recommended shape: an audit hook for the in-process
    routes and a `(size, mtime_ns)` snapshot; R1-12 goes with it.
  - R12-19: the ratchet counts only `(file, rule)` pairs and indented `ignore_imports`, so a new
    `# noqa`, a `[lint] ignore`, an `exclude`, a one-line `ignore_imports` or a deleted config
    raises suppressions without changing a count (Q6); R1-19's set comparison with it.
  - R12-20: the installer has no WSL branch, so with Docker Desktop's WSL integration off it
    installs a second Docker engine inside the distro. New scope: detect and refuse with advice.
  - R12-21: one tier manifest read by CI, the docs check and `tools/mutate.sh`, so mutation can
    run over the image tiers and the spec tests, and one import style for `tools/` so mutants in
    path-loaded tools can be attributed. Absorbs R10-50 and R11-25.
- Candidates to fold in when planned: R12-22 (compose hardening and limits, with R11-20, R10-20
  and r6-08), R12-23/R12-25 (tool installs outside the hashed locks), R12-40 (the installer's
  host seam, which R12-20 opens anyway).
- Out: product code in M1, M2 and M3 (Stages 23 and 24).

## Exit criteria
Set by /plan-stage 25.
