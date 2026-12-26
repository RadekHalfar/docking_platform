"""installer/install.py end to end in a fake world (`harness.installer_world`): the exact lines
`main` prints and the exact commands it and `install_docker` start, per system.

The acceptance checks (tests/acceptance/19) pin the promises; these pin the wording and the
command lines, so a changed message or argument is a failing test, not a silent drift.
"""
import http.client
import os
import stat
import subprocess
import urllib.error
from pathlib import Path
from unittest.mock import patch

import pytest

from installer import install
from tests import harness

SCRIPT = b"#!/bin/sh\n" + b"#" * 1014  # exactly 1024 bytes
DESKTOP = b"MZ" + b"\0" * 999_998  # exactly 1_000_000 bytes
LINUX_URL = "https://get.docker.com"
WINDOWS_URL = "https://desktop.docker.com/win/main/amd64/Docker%20Desktop%20Installer.exe"
MAC_ARM_URL = "https://desktop.docker.com/mac/main/arm64/Docker.dmg"
MAC_AMD_URL = "https://desktop.docker.com/mac/main/amd64/Docker.dmg"


class Host:
    """`run` and `which` of a host: `docker` on PATH or not, what `docker info` answers (one
    `(returncode, stderr)` per call, the last repeated), which programs exit non-zero or are
    missing. Installing (the get-docker script) puts `docker` on PATH."""

    def __init__(self, *, docker=True, info=((0, ""),), fail=(), missing=()):
        self.docker = docker
        self.info = list(info)
        self.fail = dict(fail)
        self.missing = set(missing)
        self.calls = []

    def which(self, name):
        return "/usr/bin/docker" if name == "docker" and self.docker else None

    def run(self, argv, **kwargs):
        argv = [str(a) for a in argv]
        self.calls.append((argv, kwargs))
        program = Path(argv[0]).name
        if program in self.missing or (program == "docker" and not self.docker):
            raise FileNotFoundError(2, "No such file or directory")
        rc, err = 0, ""
        if argv[:2] == ["docker", "info"]:
            rc, err = self.info[0] if len(self.info) == 1 else self.info.pop(0)
        elif program in self.fail:
            rc = self.fail[program]
        if program == "sh" and rc == 0:
            self.docker = True
        out, err = ("", err) if kwargs.get("text") else (b"", err.encode())
        if kwargs.get("check") and rc:
            raise subprocess.CalledProcessError(rc, argv, out, err)
        return subprocess.CompletedProcess(argv, rc, out, err)

    def argvs(self):
        return [argv for argv, _ in self.calls]


def _refusing(host, word, *, reported=None):
    """*host*, but every `run` of an argv holding *word* fails as *reported* (the argv by default)."""

    class Refusing:
        which = host.which
        calls = host.calls
        argvs = host.argvs

        def run(self, argv, **kwargs):
            argv = [str(a) for a in argv]
            if word in argv:
                raise subprocess.CalledProcessError(1, reported or argv)
            return host.run(argv, **kwargs)

    return Refusing()


@pytest.fixture
def world(monkeypatch, tmp_path):
    def make(os_name, host, *, machine="x86_64", downloads=None, wsl=False):
        return harness.installer_world(monkeypatch, tmp_path, os_name=os_name, machine=machine,
                                       run=host.run, which=host.which, downloads=downloads or {},
                                       wsl=wsl)
    return make


def _main(tmp_path, capsys, *argv):
    (tmp_path / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    code = install.main(["--compose-file", str(tmp_path / "docker-compose.yml"), *argv])
    return code, capsys.readouterr().out


def _compose(tmp_path, *args):
    compose = str((tmp_path / "docker-compose.yml").resolve())
    return ["docker", "compose", "-f", compose, *args]


def _base_build(tmp_path):
    folder = str(tmp_path.resolve())
    return ["docker", "build", "-f", str(Path(folder) / "docker" / "base.Dockerfile"),
            "-t", "mcp-docking-base:latest", folder]


HEALTHY = {install.HEALTH_URL: b"ok"}


# --- main: what it prints and starts ------------------------------------------------------------

def test_a_full_run_prints_each_step_and_starts_build_then_up(world, tmp_path, capsys):
    host = Host()
    world("linux", host, downloads=HEALTHY)

    code, out = _main(tmp_path, capsys)

    assert code == 0
    assert out == (
        f"  Wrote a new MCP_SHARED_SECRET into {tmp_path.resolve() / '.env'}.\n"
        "[1/5] Checking Docker...\n"
        "[2/5] Checking Docker is running...\n"
        "[3/5] Building platform images (first run ~5 min)...\n"
        "[4/5] Starting services...\n"
        "[5/5] Waiting for UI to be ready...\n"
        "Done! Platform is running at http://localhost:3000\n")
    assert host.argvs() == [["docker", "info"], ["docker", "--version"], ["docker", "info"],
                            _base_build(tmp_path),
                            _compose(tmp_path, "build"),
                            _compose(tmp_path, "up", "-d", "--remove-orphans")]
    assert (tmp_path / "docking-platform.sh").is_file()


def test_the_checks_capture_output_and_never_raise(world, tmp_path, capsys):
    host = Host()
    world("linux", host, downloads=HEALTHY)

    _main(tmp_path, capsys)

    problem, version, running = (kwargs for _, kwargs in host.calls[:3])
    assert problem == {"capture_output": True, "text": True, "check": False}
    assert version == {"capture_output": True, "text": True, "check": False}
    assert running == {"capture_output": True, "text": True, "check": False}


def test_a_daemon_that_comes_up_during_the_wait_ends_it(world, tmp_path, capsys):
    # Windows: docker_problem asks nothing, so the first answer is is_docker_running's.
    host = Host(info=[(1, "down"), (1, "down"), (1, "down"), (0, "")])
    built = world("windows", host, machine="AMD64", downloads=HEALTHY)

    code, out = _main(tmp_path, capsys)

    assert code == 0
    assert "  Starting Docker...\n[3/5]" in out
    assert built.waited == 4


def test_a_daemon_that_stays_down_is_polled_every_2_seconds_for_60(world, tmp_path, capsys):
    host = Host(info=[(1, "Cannot connect to the Docker daemon")])
    built = world("linux", host)

    code, out = _main(tmp_path, capsys)

    assert code == 1
    assert out.endswith(
        "[2/5] Checking Docker is running...\n"
        "  Starting Docker...\n"
        "  Docker daemon did not start within 60s. Please start Docker manually and re-run.\n")
    assert built.waited == 60
    # docker_problem, is_docker_running, 30 polls in the wait, the check after it
    assert host.argvs().count(["docker", "info"]) == 1 + 1 + 30 + 1


def test_the_health_timeout_message(world, tmp_path, capsys):
    world("linux", Host())

    code, out = _main(tmp_path, capsys)

    assert code == 1
    assert out.endswith("[5/5] Waiting for UI to be ready...\n"
                        "Timeout waiting for services. Run 'docker compose logs' to debug.\n")


def test_a_failed_build_says_what_to_check(world, tmp_path, capsys):
    world("linux", _refusing(Host(), "build"))

    code, out = _main(tmp_path, capsys)

    assert code == 1
    assert out.endswith(
        f"  Building the images failed: Command '{_base_build(tmp_path)}' returned non-zero exit status 1.\n"
        "  Make sure you're running this from inside a full clone of the repo "
        "(the Dockerfiles must be present alongside docker-compose.yml).\n")


def test_a_failed_up_says_what_to_check(world, tmp_path, capsys):
    world("linux", _refusing(Host(), "up", reported=["docker", "compose", "up"]))

    code, out = _main(tmp_path, capsys)

    assert code == 1
    assert out.endswith(
        "  'docker compose up' failed: Command '['docker', 'compose', 'up']' returned non-zero exit status 1.\n"
        "  Run 'docker compose logs' (or check for a port/container-name "
        "conflict with an existing stack) to debug.\n")


def test_a_missing_compose_file_says_where_to_run_it(tmp_path, capsys):
    missing = tmp_path / "nope.yml"

    assert install.main(["--compose-file", str(missing)]) == 1
    assert capsys.readouterr().out == (
        f"  {missing.resolve()} not found.\n"
        "  Run this from inside a clone of the docking-platform repo, "
        "or pass --compose-file path/to/docker-compose.yml.\n")


def test_the_dry_run_prints_every_step(capsys):
    assert install.main(["--dry-run"]) == 0
    assert capsys.readouterr().out == (
        "[DRY RUN] Would write a generated MCP_SHARED_SECRET into .env if it has none...\n"
        "[DRY RUN] Would move a settings file left in cache/ into ui_settings/...\n"
        "[DRY RUN] [1/5] Would: Checking Docker...\n"
        "[DRY RUN] [2/5] Would: Checking Docker is running...\n"
        "[DRY RUN] [3/5] Would: Building platform images (first run ~5 min)...\n"
        "[DRY RUN] [4/5] Would: Starting services...\n"
        "[DRY RUN] [5/5] Would: Waiting for UI to be ready...\n"
        "[DRY RUN] Would open http://localhost:3000\n")


def test_the_help_names_both_options(capsys):
    with pytest.raises(SystemExit) as stopped:
        install.main(["--help"])

    printed = capsys.readouterr().out
    help_text = " ".join(printed.split())
    assert "Docking platform installer — run from inside a clone of the repo." in [
        line.strip() for line in printed.splitlines()]
    assert stopped.value.code == 0
    assert "--dry-run Print steps without doing anything" in help_text
    assert ("--compose-file COMPOSE_FILE Path to docker-compose.yml (defaults to the one in the "
            "current directory)") in help_text


# --- main: installing Docker --------------------------------------------------------------------

def test_after_a_linux_install_the_docker_group_is_checked_again(world, tmp_path, capsys):
    host = Host(docker=False, info=[(1, "dial unix /var/run/docker.sock: connect: permission denied")])
    world("linux", host, downloads={LINUX_URL: SCRIPT})

    code, out = _main(tmp_path, capsys)

    script = host.argvs()[1][1]
    assert code == 1
    assert out.split("[1/5] Checking Docker...\n", 1)[1].startswith(
        "  Docker not found. Installing...\n"
        f"  Downloaded {LINUX_URL}\n"
        f"  -> {script} (1,024 bytes, sha256=")
    assert out.endswith("  " + "\n  ".join(install.DOCKER_GROUP_MESSAGE.splitlines()) + "\n")


def test_a_failed_install_is_one_line(world, tmp_path, capsys):
    world("linux", Host(docker=False))

    code, out = _main(tmp_path, capsys)

    assert code == 1
    assert out.endswith(
        "  Docker not found. Installing...\n"
        "  Installing Docker failed: download the Docker installer: could not download "
        f"{LINUX_URL}: no route to {LINUX_URL} in this test\n")


# --- install_docker: what runs ------------------------------------------------------------------

def _folder(world_, path):
    folder = Path(path).parent
    assert folder.parent == world_.temp_dir and folder.name.startswith("docking-docker-")
    return folder


def test_linux_runs_the_script_with_sh_and_deletes_it_afterwards(world):
    host = Host(docker=False)
    built = world("linux", host, downloads={LINUX_URL: SCRIPT})

    install.install_docker("linux")

    ((argv, kwargs),) = host.calls
    assert argv[0] == "sh" and len(argv) == 2 and Path(argv[1]).name == "get-docker.sh"
    assert kwargs == {"check": True}
    folder = _folder(built, argv[1])
    assert folder.is_dir() and list(folder.iterdir()) == []
    assert built.fetched == [LINUX_URL]


def test_windows_runs_the_desktop_installer_quietly(world):
    host = Host(docker=False)
    built = world("windows", host, machine="AMD64", downloads={WINDOWS_URL: DESKTOP})

    install.install_docker("windows")

    ((argv, kwargs),) = host.calls
    assert Path(argv[0]).name == "DockerDesktopInstaller.exe"
    assert argv[1:] == ["install", "--quiet", "--accept-license"] and kwargs == {"check": True}
    _folder(built, argv[0])
    assert built.fetched == [WINDOWS_URL]


def test_mac_attaches_copies_and_detaches(world):
    host = Host(docker=False)
    built = world("mac", host, machine="x86_64", downloads={MAC_AMD_URL: DESKTOP})

    install.install_docker("mac")

    (attach, a_kw), (copy, c_kw), (detach, d_kw) = host.calls
    assert attach[:2] == ["hdiutil", "attach"] and Path(attach[2]).name == "Docker.dmg"
    assert attach[3:] == ["-mountpoint", "/Volumes/Docker"] and a_kw == {"check": True}
    _folder(built, attach[2])
    assert copy == ["cp", "-R", "/Volumes/Docker/Docker.app", "/Applications/"] and c_kw == {"check": True}
    assert detach == ["hdiutil", "detach", "/Volumes/Docker"] and d_kw == {"check": False}
    assert built.fetched == [MAC_AMD_URL]


def test_a_failed_copy_still_detaches_the_image(world):
    host = Host(docker=False, fail={"cp": 1})
    world("mac", host, machine="arm64", downloads={MAC_ARM_URL: DESKTOP})

    with pytest.raises(install.InstallStepError) as caught:
        install.install_docker("mac")

    assert (caught.value.step, caught.value.reason) == ("copy Docker.app to /Applications", "cp exited with status 1")
    assert host.argvs()[-1] == ["hdiutil", "detach", "/Volumes/Docker"]


def test_a_missing_hdiutil_names_the_step(world):
    world("mac", Host(docker=False, missing={"hdiutil"}), machine="arm64", downloads={MAC_ARM_URL: DESKTOP})

    with pytest.raises(install.InstallStepError) as caught:
        install.install_docker("mac")

    assert (caught.value.step, caught.value.reason) == (
        "open the Docker Desktop disk image", "could not start hdiutil: No such file or directory")


def test_a_failed_desktop_installer_names_its_status(world):
    world("windows", Host(docker=False, fail={"DockerDesktopInstaller.exe": 3}), machine="AMD64",
          downloads={WINDOWS_URL: DESKTOP})

    with pytest.raises(install.InstallStepError) as caught:
        install.install_docker("windows")

    assert (caught.value.step, caught.value.reason) == (
        "run the Docker Desktop installer", "DockerDesktopInstaller.exe exited with status 3")


def test_a_failed_script_names_its_status(world):
    world("linux", Host(docker=False, fail={"sh": 100}), downloads={LINUX_URL: SCRIPT})

    with pytest.raises(install.InstallStepError) as caught:
        install.install_docker("linux")

    assert (caught.value.step, caught.value.reason) == ("run the Docker install script", "sh exited with status 100")


@pytest.mark.parametrize("os_name, machine, url, body", [
    ("linux", "x86_64", LINUX_URL, SCRIPT[:-1]),
    ("windows", "AMD64", WINDOWS_URL, DESKTOP[:-1]),
    ("mac", "arm64", MAC_ARM_URL, DESKTOP[:-1]),
], ids=["linux", "windows", "mac"])
def test_one_byte_under_the_minimum_is_refused_before_anything_runs(world, os_name, machine, url, body):
    host = Host(docker=False)
    world(os_name, host, machine=machine, downloads={url: body})

    with pytest.raises(install.InstallStepError) as caught:
        install.install_docker(os_name)

    assert caught.value.step == "check the Docker download"
    assert caught.value.reason.startswith(f"Downloaded file from {url} is only {len(body)} bytes")
    assert host.calls == []


def test_a_script_without_a_shebang_is_refused(world):
    world("linux", Host(docker=False), downloads={LINUX_URL: b"<html>" + b"x" * 2000})

    with pytest.raises(install.InstallStepError) as caught:
        install.install_docker("linux")

    assert caught.value.step == "check the Docker download"
    assert caught.value.reason == (f"Downloaded file from {LINUX_URL} doesn't start with a shebang — doesn't "
                                   "look like the expected shell script. Refusing to run it.")


def test_a_download_error_without_a_reason_names_the_error(tmp_path):
    with patch.object(install, "_download_and_verify", side_effect=OSError("disk full")):
        with pytest.raises(install.InstallStepError) as caught:
            install._fetch(LINUX_URL, tmp_path / "x")

    assert (caught.value.step, caught.value.reason) == (
        "download the Docker installer", f"could not download {LINUX_URL}: disk full")


def test_a_url_error_names_its_reason(tmp_path):
    with patch.object(install, "_download_and_verify", side_effect=urllib.error.URLError("refused")):
        with pytest.raises(install.InstallStepError) as caught:
            install._fetch(LINUX_URL, tmp_path / "x")

    assert caught.value.reason == f"could not download {LINUX_URL}: refused"


def test_fetch_passes_the_destination_and_checks_on(tmp_path):
    with patch.object(install, "_download_and_verify") as verify:
        install._fetch(LINUX_URL, tmp_path / "x", min_size=7, expect_shebang=True)

    verify.assert_called_once_with(LINUX_URL, tmp_path / "x", min_size=7, expect_shebang=True,
                                   host=None)


# --- docker_download_url ------------------------------------------------------------------------

@pytest.mark.parametrize("os_name, machine, url", [
    ("mac", "arm64", MAC_ARM_URL),
    ("mac", "aarch64", MAC_ARM_URL),
    ("mac", "x86_64", MAC_AMD_URL),
    ("mac", "AMD64", MAC_AMD_URL),
    ("windows", "AMD64", WINDOWS_URL),
    ("windows", "x86_64", WINDOWS_URL),
    ("windows", "ARM64", "https://desktop.docker.com/win/main/arm64/Docker%20Desktop%20Installer.exe"),
    ("linux", "s390x", LINUX_URL),
])
def test_the_download_for_each_system_and_cpu(os_name, machine, url):
    assert install.docker_download_url(os_name, machine) == url


def test_an_unknown_cpu_names_the_step_and_the_cpu():
    with pytest.raises(install.InstallStepError) as caught:
        install.docker_download_url("windows", "i686")

    assert (caught.value.step, caught.value.reason) == (
        "choose the Docker download", "no Docker Desktop build for the CPU 'i686' on windows")


# --- docker_problem -----------------------------------------------------------------------------

def test_permission_denied_on_linux_is_the_docker_group():
    host = Host(info=[(1, "connect: Permission Denied")])

    assert install.docker_problem("linux", run=host.run, which=host.which) == install.DOCKER_GROUP_MESSAGE
    assert host.calls == [(["docker", "info"], {"capture_output": True, "text": True, "check": False})]


@pytest.mark.parametrize("info", [(0, ""), (1, "Cannot connect to the Docker daemon"), (0, "permission denied")])
def test_anything_else_on_linux_is_left_to_the_wait(info):
    host = Host(info=[info])

    assert install.docker_problem("linux", run=host.run, which=host.which) is None


def test_a_docker_that_cannot_start_is_left_to_the_install():
    host = Host(missing={"docker"})

    assert install.docker_problem("linux", run=host.run, which=host.which) is None


@pytest.mark.parametrize("os_name", ["windows", "mac"])
def test_docker_info_is_asked_on_linux_only(os_name):
    host = Host(info=[(1, "permission denied")])

    assert install.docker_problem(os_name, run=host.run, which=host.which) is None
    assert host.calls == []


@pytest.mark.parametrize("os_name, expected", [("windows", install.RESTART_SHELL_MESSAGE), ("mac", None),
                                               ("linux", None)])
def test_docker_desktops_cli_off_path_means_restart_on_windows_only(world, os_name, expected):
    host = Host(docker=False)
    built = world(os_name, host)
    exe = Path(built.program_files) / "Docker" / "Docker" / "resources" / "bin" / "docker.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")

    assert install.docker_problem(os_name) == expected


def test_no_docker_anywhere_is_left_to_the_install(world):
    world("windows", Host(docker=False))

    assert install.docker_problem("windows") is None


def test_the_defaults_are_the_installers_run_and_which(world):
    host = Host(info=[(1, "permission denied")])
    world("linux", host)

    assert install.docker_problem("linux") == install.DOCKER_GROUP_MESSAGE
    assert host.argvs() == [["docker", "info"]]


# --- write_launcher -----------------------------------------------------------------------------

@pytest.mark.skipif(os.name != "posix", reason="POSIX mode bits")
@pytest.mark.parametrize("os_name", ["mac", "linux"])
def test_posix_launchers_gain_execute_bits_only(tmp_path, os_name):
    path = install.write_launcher(os_name, target_dir=str(tmp_path))

    mode = stat.S_IMODE(path.stat().st_mode)
    assert mode & 0o111 == 0o111 and mode & 0o022 == 0, oct(mode)


def test_the_windows_launcher_is_left_as_written(tmp_path):
    path = install.write_launcher("windows", target_dir=str(tmp_path), compose_name="c.yml")

    assert path.read_bytes() == (b'@echo off\r\ncd /d "%~dp0"\r\ndocker compose -f "c.yml" up -d '
                                 b'--remove-orphans\r\nstart "" http://localhost:3000\r\n')


def test_without_compose_file_it_uses_the_one_in_the_current_folder(world, tmp_path, capsys, monkeypatch):
    host = Host()
    world("linux", host, downloads=HEALTHY)
    (tmp_path / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    assert install.main([]) == 0
    assert _compose(tmp_path, "build") in host.argvs()


def test_windows_installs_docker_desktop_for_its_cpu(world, tmp_path, capsys):
    built = world("windows", Host(docker=False), machine="ARM64")

    code, out = _main(tmp_path, capsys)

    assert code == 1 and "Installing Docker failed: download the Docker installer" in out
    assert built.fetched == ["https://desktop.docker.com/win/main/arm64/Docker%20Desktop%20Installer.exe"]


def test_a_mac_with_the_daemon_down_opens_docker_desktop(world, tmp_path, capsys):
    host = Host(info=[(1, "Cannot connect")])
    world("mac", host, machine="arm64")

    code, _ = _main(tmp_path, capsys)

    assert code == 1
    assert ["open", "-a", "Docker"] in host.argvs()


def test_without_programfiles_docker_desktop_is_looked_for_in_c_program_files(monkeypatch):
    monkeypatch.delenv("ProgramFiles", raising=False)

    assert install._desktop_docker_exe() == Path("C:/Program Files/Docker/Docker/resources/bin/docker.exe")


def test_the_launcher_goes_to_the_current_folder_by_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    path = install.write_launcher("linux")

    assert path.resolve() == (tmp_path / "docking-platform.sh").resolve()


def test_a_truncated_download_is_a_download_failure(tmp_path):
    """http.client.HTTPException (an IncompleteRead) is not an OSError, so it needs its own catch."""
    failure = http.client.IncompleteRead(b"partial", 100)
    with patch.object(install, "_download_and_verify", side_effect=failure):
        with pytest.raises(install.InstallStepError) as caught:
            install._fetch(LINUX_URL, tmp_path / "x")

    assert (caught.value.step, caught.value.reason) == (
        "download the Docker installer", f"could not download {LINUX_URL}: {failure}")


# --- the host a caller passes is the host that is used ------------------------------------------

class _Elsewhere:
    """The current host while a test passes its own: any use of it is the bug."""

    def __getattr__(self, name):
        raise AssertionError(f"the installer used the current host ({name}) instead of the one it was given")


def _main_on(given, tmp_path, capsys, *argv):
    (tmp_path / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    install.use_host(_Elsewhere())
    code = install.main(["--compose-file", str(tmp_path / "docker-compose.yml"), *argv], host=given)
    return code, capsys.readouterr().out


def test_a_full_run_on_a_given_host_touches_nothing_else(world, tmp_path, capsys):
    given = world("linux", Host(docker=False), downloads={LINUX_URL: SCRIPT, **HEALTHY})

    code, out = _main_on(given, tmp_path, capsys)

    assert code == 0, out
    assert given.opened == ["http://localhost:3000"]


def test_a_daemon_started_on_a_given_host_is_started_and_awaited_there(world, tmp_path, capsys):
    host = Host(info=[(1, "down"), (1, "down"), (1, "down"), (0, "")])
    given = world("windows", host, machine="AMD64", downloads=HEALTHY)
    (given.program_files / "Docker" / "Docker").mkdir(parents=True)

    code, out = _main_on(given, tmp_path, capsys)

    assert code == 0, out
    assert "  Starting Docker...\n[3/5]" in out


@pytest.mark.parametrize("os_name, machine, url, payload", [
    ("windows", "AMD64", WINDOWS_URL, DESKTOP),
    ("mac", "arm64", MAC_ARM_URL, DESKTOP),
    ("linux", "x86_64", LINUX_URL, SCRIPT),
], ids=["windows", "mac", "linux"])
def test_install_docker_on_a_given_host_downloads_and_runs_there(world, os_name, machine, url, payload):
    host = Host(docker=False)
    given = world(os_name, host, machine=machine, downloads={url: payload})
    install.use_host(_Elsewhere())

    install.install_docker(os_name, host=given)

    assert given.fetched == [url]
    assert host.calls, "nothing was run on the given host"


def test_wsl_without_docker_is_refused_with_the_integration_advice(world, tmp_path, capsys):
    host = Host(docker=False)
    given = world("linux", host, wsl=True, downloads={LINUX_URL: SCRIPT})

    code, out = _main_on(given, tmp_path, capsys)

    assert code == 1
    assert out.endswith(f"[1/5] Checking Docker...\n  {install.WSL_MESSAGE}\n")
    assert given.fetched == [] and ["sh"] not in [argv[:1] for argv in host.argvs()]


def test_a_wsl1_kernel_release_names_microsoft_capitalised():
    class Wsl1:
        def release(self):
            return "4.4.0-19041-Microsoft"

    assert install.is_wsl(Wsl1()) is True


def test_a_ui_that_never_answers_is_polled_every_2_seconds_for_120_each_fetch_waiting_5(world):
    given = world("linux", Host())

    assert install.wait_for_health(install.HEALTH_URL, host=given) is False

    assert given.waited == 120
    assert len(given.fetched) == 60
    assert set(given.timeouts) == {5}


@pytest.mark.parametrize("size, accepted", [(1024, True), (1023, False)])
def test_a_download_is_at_least_1024_bytes_unless_told_otherwise(world, tmp_path, size, accepted):
    given = world("linux", Host(), downloads={LINUX_URL: b"x" * size})
    dest = tmp_path / "download"

    if accepted:
        install._fetch(LINUX_URL, dest, host=given)
        assert dest.stat().st_size == size
    else:
        with pytest.raises(install.InstallStepError) as caught:
            install._fetch(LINUX_URL, dest, host=given)
        assert caught.value.reason.endswith("Refusing to run it."), caught.value.reason


# --- the real host hands each call to the standard library --------------------------------------

def test_the_real_host_passes_every_argument_through(monkeypatch):
    seen = {}
    monkeypatch.setattr(install.subprocess, "Popen", lambda args, **kw: seen.setdefault("popen", (args, kw)))
    monkeypatch.setattr(install.urllib.request, "urlopen", lambda url, **kw: seen.setdefault("urlopen", (url, kw)))
    monkeypatch.setattr(install.urllib.request, "urlretrieve",
                        lambda url, filename: seen.setdefault("urlretrieve", (url, filename)))
    real = install.Host()

    real.popen(["program", "arg"], cwd="here")
    real.urlopen("http://localhost:3000", timeout=5)
    real.urlretrieve("https://get.docker.com", "dest")

    assert seen == {"popen": (["program", "arg"], {"cwd": "here"}),
                    "urlopen": ("http://localhost:3000", {"timeout": 5}),
                    "urlretrieve": ("https://get.docker.com", "dest")}


def test_the_real_host_sleeps_and_makes_its_folder_with_the_prefix_asked_for():
    real = install.Host()

    real.sleep(0)
    folder = real.make_temp_dir("docking-probe-")
    try:
        assert folder.is_dir() and folder.name.startswith("docking-probe-")
    finally:
        folder.rmdir()
