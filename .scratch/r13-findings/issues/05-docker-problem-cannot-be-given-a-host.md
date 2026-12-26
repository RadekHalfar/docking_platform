# `docker_problem` cannot be given a host

Status: open (needs an owner decision; R13-q, Spec axis c1)
Severity: medium as a conformance gap; no effect on users (`main` is never given a host in production)
Found in: review R13, 2026-12-26.

## Evidence
- `installer/install.py::docker_problem` takes `run` and `which`, and builds Docker Desktop's
  path from `current_host()`. `main(host=...)` passes its host's `run` and `which` only, so with
  a host that is not also registered through `use_host` the Desktop check reads this machine.
- `env_file_readable_by_others` reads `os.name` outside the host seam.
- Hosts are injected in two ways because of this: the `host=` argument, and the process-wide
  `use_host` that `tests/installer_fakes.World` calls.

## Proposed fix
`docker_problem(os_name, *, host=None)`, then drop `use_host`. Stage 25's frozen EC5 check pins
today's signature and Stages 19 and 25 call it with `run=`/`which=`, so it needs
`/amend-acceptance 19 25`. Worth doing when the installer is next opened, not for its own sake.
