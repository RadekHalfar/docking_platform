# Stage 19 — acceptance checks

Written by the acceptance-author subagent before implementation; frozen when the owner
approves the stage. Changes only through `/amend-acceptance 19`, or as a rewire by the
builder (playbook rule P-1.10, commit footer `Rewire: 19`).

Run: `python3 -m pytest tests/acceptance/19 -p no:cacheprovider` (host tier; add
`PLAYBOOK_RUN_ALL_SPECS=1` before the stage starts); the Docker checks:
`DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/19/test_stage19_docker.py -m docker -p no:cacheprovider`.
Files: `test_stage19_installer.py` (EC1–EC7, EC12's host part, the troubleshooting text),
`test_stage19_build_scripts.py` (EC8, EC9), `test_stage19_examples.py` (EC10),
`test_stage19_docker.py` (EC11, EC12's container run); shared pieces in `stage19_support.py`.

| # | Exit criterion / quality attribute | Check | Expected result |
|---|---|---|---|
| A1 | EC1: `docker_download_url("mac", "arm64")` names the arm64 download, `("mac", "x86_64")` the amd64 one | `test_stage19_installer.py::test_mac_arm64_gets_the_arm64_docker_desktop_download`, `::test_mac_x86_64_gets_the_amd64_docker_desktop_download` | `https://desktop.docker.com/…/arm64/….dmg`; `…/amd64/….dmg` with no `arm64` in it |
| A2 | EC1: an unknown machine raises `InstallStepError` | `::test_an_unknown_mac_machine_raises_install_step_error` (`sparc64`, `ppc64le`, empty) | `InstallStepError` with a non-empty `step` and `reason` |
| A3 | EC2: Linux, `docker info` "permission denied" → docker-group message, exit 1, no wait | `::test_docker_problem_names_the_docker_group_when_the_socket_refuses_the_user`, `::test_main_reports_the_docker_group_at_once_on_linux` | `docker_problem` returns a message with "add your user to the docker group" (any case) and `sudo usermod -aG docker $USER`; `main` prints both, returns 1, fake clock advanced < 1 s, no "did not start" |
| A4 | EC3: Windows, Docker Desktop's `docker.exe` present, `docker` not on PATH → "restart your shell so docker is on PATH", exit 1, no wait | `::test_docker_problem_says_restart_the_shell_when_docker_desktop_is_there_but_not_on_path`, `::test_main_says_restart_the_shell_at_once_on_windows` | the message (any case); `main` returns 1, waited < 1 s, nothing downloaded |
| A5 | EC4: a daemon that is down still gets the wait, then "did not start" | `::test_a_daemon_that_is_down_gets_the_wait_then_did_not_start` (Linux and Windows `docker info` errors) | `main` returns 1 after ≥ 60 s on the fake clock, prints "did not start", and neither EC2's nor EC3's message |
| A6 | EC5: downloads into a fresh private folder (0700 on POSIX); runs the bytes that passed the check; a file at `<tempdir>/get-docker.sh` is neither read nor run | `::test_linux_runs_the_downloaded_script_and_never_a_file_planted_at_the_fixed_name`, `::test_windows_runs_the_installer_it_checked_from_a_fresh_private_folder_each_time`, `::test_mac_mounts_the_image_it_checked_from_a_fresh_private_folder` | what runs (stdin or a named file) is exactly the served bytes; the planted file is never in an argument list, never what runs, and unchanged; every file run lies in a folder below the temp folder, not the temp folder itself, mode 0700 on POSIX; two Windows runs use two different folders; on an arm64 Mac only the arm64 image is fetched |
| A7 | EC6: any `install_docker` failure prints `Installing Docker failed: <reason>` naming the step, returns 1, no traceback | `::test_any_linux_install_failure_is_one_message_naming_the_step` (unreachable, too small, not a script, script exits 1), `::test_a_failed_download_and_a_failed_script_name_different_steps`, `::test_an_unknown_mac_machine_fails_the_install_cleanly`, `::test_without_docker_desktop_windows_installs_rather_than_asking_for_a_restart` | `install_docker` raises `InstallStepError`; `main` returns 1 and prints `Installing Docker failed:` with that error's `step` and `reason`, no `Traceback`; the download step and the run step have different names |
| A8 | EC7: the Windows launcher has `\r\n` line ends and no `\r\r\n`; every launcher contains `-f "<compose file name>"` | `::test_the_windows_launcher_is_byte_exact_crlf`, `::test_every_launcher_names_the_compose_file_relative_to_its_folder`, `::test_the_posix_launchers_have_lf_line_ends`, `::test_the_linux_launcher_runs_compose_with_its_file_from_its_own_folder` | every LF of the `.bat` is part of a CRLF and there is no `\r\r\n`; each launcher (also for `my compose.yml`) holds `-f "<name>"` and not the install folder's absolute path; the `.sh`/`.command` launchers hold no `\r`; the Linux launcher, run by bash from another folder, calls `docker compose -f docker-compose.yml … up` from its own folder |
| A9 | EC8: stubbed `docker`, `docker_build.sh --service ui` builds base then ui (base once, also when named); a failing build prints "BUILD SUMMARY", "Failed: 1", exits 1 | `test_stage19_build_scripts.py::test_building_ui_alone_builds_base_first`, `::test_naming_base_and_ui_builds_base_once`, `::test_a_failing_build_prints_the_summary_and_exits_1`, `::test_the_tag_reaches_the_image_names_and_the_base_tag` | builds `[base, ui]`, exit 0, `Successful: 2`, `Failed: 0`; with base named too, still `[base, ui]`; with `Dockerfile.ui` failing: exit 1, `BUILD SUMMARY`, `Failed: 1`; `--tag s19` gives `mcp-docking-base:s19`, `mcp-docking-ui:s19`, `BASE_TAG=s19` |
| A10 | EC9: stubbed `docker`, `docker_build.ps1 -Parallel` exits 1 and reports "Failed: 1" when one service build fails, starts no service build when base fails, builds from the script's folder | `::test_a_parallel_build_with_one_failed_service_exits_1_and_counts_it`, `::test_a_parallel_build_whose_base_fails_starts_no_service_build`, `::test_parallel_jobs_build_from_the_scripts_folder`, `::test_a_parallel_build_that_succeeds_builds_base_first_then_every_service_once`, `::test_the_sequential_ps1_build_of_ui_alone_builds_base_first` | exit 1 + `Failed: 1`; base failing: only the base build is logged, exit 1, `BUILD SUMMARY`; every build's working folder is the repository root; all succeeding: exit 0, `Failed: 0`, base first, each of the six images once; `-Services ui`: `[base, ui]` |
| A11 | EC10: `example_complete_workflow.py` exits 1 on a refused connection, a missing `MCP_SHARED_SECRET`, a `failed` result | `test_stage19_examples.py::test_a_refused_connection_exits_1`, `::test_a_missing_shared_secret_exits_1`, `::test_a_failed_result_exits_1` (download, protein, ligand `failed`; docking refused) | exit code 1 in each case |
| A12 | Public interface: both examples take `MCP_*_URL` and exit 0 on success | `::test_the_example_exits_0_after_calling_the_services_named_by_mcp_url` | with the services only at the `MCP_*_URL` addresses, each script reaches them (and nothing else) and exits 0 |
| A13 | EC11: both example scripts exit 0 in a throwaway stack's `script-runner` | `test_stage19_docker.py::test_the_example_script_exits_0_in_a_throwaway_stack` (`-m docker`) | exit 0 for both scripts |
| A14 | EC12: every installer branch runs for real as far as this host allows; the Linux docker-group branch as a non-root user with the docker CLI and a root-owned dummy socket | `test_stage19_docker.py::test_the_installer_names_the_docker_group_for_a_user_the_socket_refuses` (`-m docker`); `test_stage19_installer.py::test_the_linux_launcher_runs_compose_with_its_file_from_its_own_folder`; Manual: the close report lists each branch not run, with its reason (see "Not covered") | the container run exits 1 with the docker-group message and the `usermod` command, within the 50-second limit (no wait); the close report names the macOS branch, the real Docker install on each OS and the Windows launcher as not run here, each with its reason |
| A15 | Scope: troubleshooting text in `docs/install.md` and `docs/INSTALLATION.md` | `test_stage19_installer.py::test_the_install_docs_troubleshoot_the_docker_group_and_the_shell_restart` | both files hold `usermod -aG docker` and a "restart your/the shell/terminal" instruction |

## Real-data run (performed by the owner)
```
./docker_build.sh --tag s19 --service ui
```
Expected: `base` is built, then `ui`; the output ends with `BUILD SUMMARY`, `Successful: 2`,
`Failed: 0`, exit code 0 (`echo $?`).

```
DOCKING_IMAGE_TAG=s19 python3 -m pytest tests/acceptance/19/test_stage19_docker.py -m docker -p no:cacheprovider
```
Expected: the installer, run as a non-root user in a container with the docker CLI and a root-owned
dummy socket, prints the docker-group message within seconds; both example scripts exit 0 in a
throwaway stack. (Needs `s19` images of all services, e.g. `./docker_build.sh --tag s19`.)

On the owner's Windows machine, in a clone where starting the stack is acceptable: run the
installer once to write the launcher, then double-click `docking-platform.bat`. Expected: a console
runs `docker compose -f "docker-compose.yml" up -d --remove-orphans` in the clone's folder without
"is not recognized" errors, and the browser opens http://localhost:3000. (This recreates the live
stack, so only the owner runs it.)

## Negative and edge cases
- Docker answers on every OS → `docker_problem` returns `None`.
- Windows with no Docker at all (no `docker.exe` in Docker Desktop's folder) → no restart message;
  the installer goes for the Docker Desktop download (A7).
- Windows daemon down (the named-pipe `error during connect`) → the wait, not the restart message (A5).
- Download too small, an HTML page instead of a script, unreachable, the script exiting 1 → one
  `Installing Docker failed:` message, exit 1 (A7).
- A Mac whose machine has no Docker Desktop build → `Installing Docker failed:`, exit 1 (A7).
- A compose file name with a space → quoted in every launcher (A8).
- Bash and `.command` launchers written on Windows → still LF only (A8).
- Base named together with ui → built once (A9).
- Base failing under `-Parallel` → no service build starts (A10).
- Missing secret for `example_prepare_ligand.py` too → exit 1 (A11).
- moldina-runner has no `failed` status: a refused docking call is the failure case (A11).

## Harness needed
Functions in `tests/harness/` these checks call that do not exist yet; the builder adds them.
The first three are named in the stage file; `installer_world` and `run_installer_in_container`
are added here because `main` and `install_docker` take no `run`/`which`/download seams and the
host tier refuses real `docker` processes and sockets.

- `stub_docker(bin_dir: Path, fail_on: Sequence[str] = ()) -> Path`: writes into `bin_dir` an
  executable `docker` stub that bash finds (and on Windows also one PowerShell and cmd find, e.g.
  `docker.cmd`). Each invocation appends one JSON object on its own line,
  `{"argv": [<the arguments after "docker">], "cwd": "<its working directory as a native absolute path>"}`,
  to a log file and exits 1 when any argument, with `\` read as `/`, contains one of `fail_on`,
  else 0; lines from concurrent invocations never interleave. Returns the log file's path (it may
  not exist before the first call). Writes nothing in the repository.
- `run_build_script(script: str, args: Sequence[str], stub_dir: Path) -> subprocess.CompletedProcess`:
  runs `script` (a path relative to the repository root, or absolute) with `args`: a `.ps1` under
  Windows PowerShell 5.1 (`powershell.exe -NoProfile -ExecutionPolicy Bypass -File`) on Windows and
  `pwsh -NoProfile -File` elsewhere; anything else under bash (on Windows Git for Windows' bash, not
  WSL's), the script path given in the form that shell reads. Working directory: the repository
  root. `PATH`: `stub_dir` first, then only folders the shell needs for its own commands (e.g. a
  folder of links to `date`, `dirname`), never a folder holding a real `docker`. Output captured as
  text (UTF-8, undecodable bytes replaced); a non-zero exit is returned, not raised; timeout at most
  300 s.
- `run_example(stack, script: str) -> subprocess.CompletedProcess`: runs `python <script>` in
  `stack`'s `script-runner` (`stack.run`), which reaches the stack's services through its
  `MCP_*_URL`, carries the stack's secret and sees the services' `demo_output` volume; output
  captured; a non-zero exit is returned, not raised.
- `installer_world(monkeypatch, root: Path, *, os_name: str, machine: str, run, which, downloads: Mapping[str, bytes]) -> world`:
  the surroundings of `installer.install` for one test, undone by `monkeypatch` at teardown; may be
  called again in the same test (the last call is in force). Within it:
  - the installer's detected OS is `os_name` and `platform.machine()` is `machine`;
  - every process the installer starts (`subprocess.run`, `call`, `check_call`, `check_output`,
    `Popen`; also those started through `docker_problem`'s default `run`) goes to
    `run(argv, **kwargs)`, which returns a `CompletedProcess` or raises as `subprocess.run` does;
    every `shutil.which` lookup (also `docker_problem`'s default) goes to `which`;
  - `time.sleep` advances a fake clock that `time.time` and `time.monotonic` read; nothing really
    waits; `world.waited` is the total slept, in seconds;
  - every URL fetch (`urllib.request.urlopen`, `urlretrieve`, an opener) is answered from
    `downloads` (keys compared with a trailing `/` ignored; status 200, the bytes as the body);
    any other URL raises `urllib.error.URLError`; no socket is opened; `world.fetched` lists every
    URL requested, in order;
  - the temp folder (`tempfile.gettempdir()`, the default folder of `mkdtemp`/`mkstemp`/
    `NamedTemporaryFile`, `TMP`/`TEMP`/`TMPDIR`) is `world.temp_dir` = `root/"tmp"` (created);
    `ProgramFiles` is `world.program_files` = `root/"ProgramFiles"` (created, empty);
    `webbrowser.open` does nothing.
- `run_installer_in_container(argv: Sequence[str] = ()) -> subprocess.CompletedProcess` (`docker`
  tier): runs `python3 installer/install.py --compose-file <a compose file in a folder the user can
  write> <argv>` from a copy of the repository's installer (repository mounted read-only) in a
  container removed afterwards, from an image with the docker CLI and Python 3, as a non-root user
  who is not in the `docker` group, with `/var/run/docker.sock` a root-owned mode-0600 dummy file
  (the host's socket is never mounted; no compose project is touched), under `timeout 50` so a run
  that reaches the 60-second wait ends with 124. Output captured; the exit is returned, not raised.

## Conflicts with frozen checks
- none. Constraints the builder must keep (from frozen checks that touch the same files):
  - 17: `test_stage17_scripts.py` calls `example_complete_workflow.main()` with the services at
    `localhost:800x` and catches only `SystemExit`: `main()` stays callable, the default URLs stay
    `http://localhost:800x`, and a successful run may end with `SystemExit(0)` or return.
  - 13: `test_stage13_secret.py::test_the_scripts_read_the_secret_and_send_it`: both examples keep
    calling `common.mcp_client.call_mcp_tool` with `secret=` and reading the secret through
    `load_shared_secret` (or `MCP_SHARED_SECRET`).
  - 16 and 13: `harness.prepare_install_env` keeps `ensure_env_secret` and `move_settings_file`
    as they are; `main` still runs both before the Docker steps.
  - 1: `test_stage1_smaller_fixes.py` keeps the installer binary's `--dry-run` smoke run;
    `test_stage1_contracts_guard_ci_docs.py` keeps `docs/install.md`'s installer terms.

## Not covered
- The macOS branch run for real (no Mac here); `hdiutil`/`cp` are faked (A6). The close report
  names it.
- A real Docker install on any OS (it changes the machine; only in a disposable VM). The close
  report names it.
- `main` on Windows for real: with Docker present it builds and starts the stack in the clone,
  which recreates the owner's live stack; the owner runs the Windows launcher (Real-data run).
- "neither read": the checks show the planted `get-docker.sh` is never run, never named and never
  what runs; a read whose content is then discarded is not observable without patching `open`.
- Which `docker_problem` returns for a daemon that is down (a message, or `None`) is not pinned:
  the stage says only "`None` when Docker answers"; A5 checks the behaviour through `main`.
- Where "Docker Desktop's `docker.exe`" lives: the checks use Docker Desktop's install location,
  `%ProgramFiles%\Docker\Docker\resources\bin\docker.exe`.
- Fork 3 (Windows on ARM, Rosetta): not checked; only Windows `AMD64` (A1's edge).
- Fork 2: on Linux CI the `.ps1` checks skip unless `pwsh` is installed; on this Windows host
  they run under Windows PowerShell 5.1 (the shell where `Start-Job`'s folder matters).
- A `partial` Tool result in `example_complete_workflow.py` (exit 0 or 1 is not promised).
- `docker_build.sh` after a failed `base`: whether it still tries the service is not promised.
- The successful `main` path (build, start, health, browser, launcher written with the compose file
  name it was given) is not run on the host tier; A8 checks `write_launcher` directly.
