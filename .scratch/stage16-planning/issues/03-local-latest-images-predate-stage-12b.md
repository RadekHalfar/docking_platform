# The local `mcp-*:latest` images predate Stage 12b

Status: resolved (2026-12-27: the `latest` images were rebuilt from `de3e042`)
Severity: low (local environment)
Found in: `/plan-stage 15 16 17`, Stage 16's acceptance-author, 2026-12-16.

## Evidence
`run_docking` in the local `latest` images rejects `co_dock`, so docker-tier checks that use
`co_dock` fail on `latest`. Stage tags (`--tag <tag>`) are unaffected.

## Recommendation
`./docker_build.sh` (tag `latest`) before the next docker-tier run on `latest`; the batch's own
closes build their own tags.

## Comments
2026-12-27: `./docker_build.sh` rebuilt all six `latest` images. `common/` and `services/` inside them
match the repository, and the four tool services came up healthy in a throwaway stack.
