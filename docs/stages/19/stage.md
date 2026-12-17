# Stage 19 — D: installer, build and example scripts

Status: APPROVED
Batch: 18 19 19b → review R7
Design approved 2026-12-17 (`/approve-stage 18 19 19b`; no owner notes: each fork in "Forks (owner, at approval)" as recommended)

Kind: **defect** · Module: M4 · Closes: R0-37, R0-38, R0-39 (its `example_complete_workflow.py`
half), R0-90, R0-91, SEC-04 and R0-83's installer and script test gaps
(`.scratch/r0-baseline/issues/07-stage-d-installer-scripts-docs.md`)

## Goal
A first run should work on the three platforms the installer claims, and the build and example
scripts should fail when the thing they ran failed.

## Scope
Planned 2026-12-17 against `98740ab`. Already done: `example_prepare_ligand.py` reads the v1 result
shapes and exits 1 on a failure (`e6976bb`); `docker_build.ps1` puts `base` first when it is
missing; the installer's secret and settings steps (`ensure_env_secret`, `move_settings_file`); the
installer binary's `--dry-run` smoke run in CI.
- In:
  - `installer/install.py`:
    - the macOS Docker download chosen from `platform.machine()` (arm64 / x86_64);
    - a Docker diagnosis before the 60-second wait: on Linux, a `docker info` that fails with
      "permission denied" reports the docker-group condition at once; on Windows, Docker Desktop's
      `docker.exe` present but `docker` not on PATH reports "restart your shell"; a daemon that is
      down still gets the wait and its message;
    - every download into a fresh `tempfile.mkdtemp()` (0700 on POSIX) on all three systems, and
      the Linux script run from the bytes that passed the check (SEC-04), never from a fixed
      `/tmp` name;
    - a boundary catch around `install_docker` that prints the failing step and returns 1;
    - launchers written byte-exact (no `\r\r\n` in the Windows one) and carrying
      `-f "<compose file name>"`, relative to the launcher's folder;
    - the troubleshooting text in `docs/install.md` and `docs/INSTALLATION.md` in the same commits.
  - `docker_build.sh`: `--service ui` builds `base` first; a failed build is counted and the summary
    printed before the non-zero exit (no `set -e` exit at the bare call).
  - `docker_build.ps1`: `-Parallel` counts a job whose build failed as a failure and returns
    non-zero; a failed base starts no service build; jobs build from the script's folder (under
    Windows PowerShell 5.1 `Start-Job` starts in the user's Documents folder).
  - `example_complete_workflow.py`: service URLs from `MCP_*_URL` (default `localhost:800x`), each
    Tool result's `status` checked, exit 1 on any failure (refused connection, missing secret, a
    `failed` result).
  - `docker/compose.harness.yml`: `script-runner` sees the services' `demo_output` volume, so both
    examples run in a throwaway stack.
- Out: the docs pass beyond the installer's troubleshooting text (Stage 19b); image and PyInstaller
  pinning (Stage 18); publishing installer binaries; `benchmark_docking.py` (R0-92 stays in Future
  Work); deleting the example scripts (Stage 17's frozen `test_stage17_scripts.py` runs both).

## Exit criteria
1. `docker_download_url("mac", "arm64")` names the arm64 Docker Desktop download and
   `docker_download_url("mac", "x86_64")` the amd64 one; an unknown machine raises
   `InstallStepError`.
2. On Linux, when `docker info` fails with "permission denied", `main` prints "add your user to the
   docker group" with `sudo usermod -aG docker $USER` and returns 1 without the 60-second wait.
3. On Windows, when Docker Desktop's `docker.exe` exists
   (`%ProgramFiles%\Docker\Docker\resources\bin\docker.exe`) and `docker` is not on PATH, `main` prints
   "restart your shell so docker is on PATH" and returns 1 without the wait.
4. A daemon that is down still gets the wait, then the existing "did not start" message
   (`docker_problem` returns `None` for it: the wait handles it).
5. `install_docker` downloads into a fresh private directory (mode 0700 on POSIX) and runs the bytes
   that passed the check; a file already at `<tempdir>/get-docker.sh` is neither run nor named in
   any command, and stays unchanged.
6. Any `install_docker` failure prints `Installing Docker failed: <reason>` naming the step and
   returns 1, with no traceback.
7. The Windows launcher's bytes contain `\r\n` line ends and no `\r\r\n`; every launcher contains
   `-f "<compose file name>"`.
8. With a stubbed `docker`, `docker_build.sh --service ui` builds `docker/base.Dockerfile` then
   `Dockerfile.ui` (base once, also when named); a failing build prints "BUILD SUMMARY" and
   "Failed: 1" and exits 1.
9. With a stubbed `docker`, `docker_build.ps1 -Parallel` exits 1 and reports "Failed: 1" when one
   service build fails, starts no service build when base fails, and builds from the script's folder.
10. `example_complete_workflow.py` exits 1 on a refused connection, a missing `MCP_SHARED_SECRET`
    or a `failed` result.
11. Both example scripts exit 0 in a throwaway stack's `script-runner` (`-m docker`).
12. Every installer branch runs for real as far as this host allows (the Linux docker-group branch
    as a non-root user in a container with the docker CLI and a root-owned dummy socket, never the
    host's socket); each step that cannot run is named in the close report with the reason.

## Real-data example
`./docker_build.sh --tag s19 --service ui` from a clean checkout builds `base` then `ui` and prints
the summary; the installer, run as a non-root user in a container with the docker CLI and a
root-owned dummy socket, prints the docker-group message within seconds; the owner runs the
Windows launcher on their machine (it starts `docker compose up` in the clone, which would
recreate the live stack, so only the owner runs it).

## Design
Batch contract only (P-2.4): the detailed design (slices, seams, files, risks) is written when the
stage starts, against the code as it then is.

### Public interface (used by the acceptance checks)
- `installer/install.py`:
  - `docker_download_url(os_name: str, machine: str) -> str`
  - `docker_problem(os_name: str, *, run=subprocess.run, which=shutil.which) -> Optional[str]`
    (`None` when Docker answers; otherwise the message to print)
  - `install_docker(os_name: str) -> None`, raising `InstallStepError(step: str, reason: str)`
  - `write_launcher(os_name: str, target_dir=".", compose_name="docker-compose.yml") -> Path`
  - `main(argv: Optional[list[str]] = None) -> int` (0 or 1)
- `docker_build.sh` and `docker_build.ps1`: flags unchanged (`--service`, `--tag`, `--no-cache`;
  `-Services`, `-Parallel`, `-Tag`); exit 0 when every build succeeded, 1 otherwise; the summary
  lines `BUILD SUMMARY`, `Successful: <n>`, `Failed: <n>`.
- `example_complete_workflow.py`, `example_prepare_ligand.py`: exit 0 on success, 1 on any failure;
  URLs from `MCP_RCSB_DOWNLOADER_URL`, `MCP_LIGAND_PREPARER_URL`, `MCP_PROTEIN_PREPARER_URL`,
  `MCP_MOLDINA_RUNNER_URL`.
- Existing harness: `harness.prepare_install_env`, the `throwaway_stack` fixture.
- Harness needed: `stub_docker(bin_dir: Path, fail_on: Sequence[str] = ()) -> Path` (a logging
  `docker` stub; the host tier refuses a real `docker` process),
  `run_build_script(script: str, args: Sequence[str], stub_dir: Path) -> CompletedProcess` (bash or
  powershell with PATH limited to the stub), `run_example(stack, script: str) -> CompletedProcess`,
  `installer_world(monkeypatch, root, *, os_name, machine, run, which, downloads)` (a fake clock,
  faked downloads and a redirected temp folder for `main` and `install_docker`; added by the
  acceptance-author, since they have no seams for processes, downloads or time), and
  `run_installer_in_container(argv=()) -> CompletedProcess` (docker tier: a non-root user, a
  root-owned dummy socket, `timeout 50`).

### Level check
No A0 trigger.

### Contract changes
None.

### Open defects and triggers
- Fold in: R0-83's installer and script half (its Future Work row names Stage 19).
- Leave: `.scratch/stage16-findings/issues/02` (one owner action); `.scratch/stage16-planning/issues/03`
  (local images); R0-92 and the benchmark's memory (benchmark only); R0-93 (Stage 18).

### Forks (owner, at approval)
1. Example scripts: fix (recommended: no amendment needed, and Stage 17's check already runs them)
   or delete (needs `/amend-acceptance 17`).
2. How the `.ps1` checks run: on the Windows host tier and wherever `pwsh` exists (recommended;
   `pwsh` on GitHub's ubuntu runners is unverified), or Windows-only.
3. Windows on ARM and Rosetta: pick by `platform.machine()` only, no Rosetta detection
   (recommended; the macOS installer binary is arm64-only anyway).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/19/`
- Characterisation: not needed (the scripts have no tests at their public interface today, but every
  behaviour this stage keeps is pinned by the acceptance checks directly)
- Port contract suite: not needed
- Eval set: not needed

## Working notes

## Close report

## Acceptance findings

## Delivered
