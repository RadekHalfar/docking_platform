# docker_build.ps1 may count a failed build as built (unverified)

Status: resolved in Stage 19 (`docker_build.ps1`: `Build-DockerImage` sends docker's output to `Out-Host`, so it returns only its boolean; `-Parallel` reads each job's docker exit code)
Severity: medium if confirmed (a failed build reported as success)
Found in: Stage 18, 2026-12-17, while adding `-Test`.

## Evidence
- `Build-DockerImage` runs `& docker $buildArgs` without capturing its output, so whatever docker
  writes to stdout joins the function's output with the `$true`/`$false` it returns; the caller's
  `if ($result)` then sees an array, which is truthy whenever it is non-empty.
- Unverified: whether a failing `docker build` (BuildKit) writes anything to stdout. With the
  stand-in `docker` of the host-tier checks (no output) the result is exact.

## Recommendation
In Stage 19 (EC9 already covers `-Parallel`'s failure count): pipe the build's output to
`Out-Host` inside `Build-DockerImage`, so only the boolean is returned, and add a stub-docker
check where the failing build prints to stdout.
