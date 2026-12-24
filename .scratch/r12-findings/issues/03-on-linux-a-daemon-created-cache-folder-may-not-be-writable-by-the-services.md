# On Linux, a `cache/` folder the daemon creates may not be writable by the services (unverified)

Status: open (needs a reproduction)
Severity: low
Found in: review R12 (R12-32), 2026-12-24, by reading the code; not reproduced (Docker Desktop host).

## Evidence
`cache/` is not tracked, so on a fresh Linux clone the Docker daemon creates it as root on the
first `docker compose up` (bind mount `./cache:/app/cache`, `docker-compose.yml`). The services run
as `appuser` (uid 1000, `docker/base.Dockerfile`) and may then be unable to write `/app/cache`. The
same applies to `orchestrator_output/` when the cloning user is not uid 1000. Neither the installer
nor `docs/install.md` creates these folders or names the ownership.

## Recommendation
Reproduce on a Linux host first. If it holds: the installer creates `cache/` (and checks
`orchestrator_output/`'s owner) before `up`, or `docs/install.md` gives the `chown`.
