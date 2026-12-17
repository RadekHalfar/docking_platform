"""Stage 19, EC1-EC7 (and EC12's host-tier part): the installer at its public interface,
`installer/install.py`: `docker_download_url`, `docker_problem`, `install_docker` /
`InstallStepError`, `write_launcher` and `main`.

Host tier: nothing is downloaded, installed or started. `docker_problem` takes the test's `run`
and `which` itself; `main` and `install_docker` run inside `harness.installer_world`, which
gives them the test's OS, machine, processes (`stage19_support.FakeSystem`), downloads, temp
folder, `ProgramFiles` folder and a fake clock (so "the 60-second wait" is measured, not spent).
The Linux launcher is run for real by bash with a stub `docker` (`harness.stub_docker`).

    python3 -m pytest tests/acceptance/19/test_stage19_installer.py -p no:cacheprovider
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import pytest
from stage19_support import (
    DAEMON_DOWN_LINUX,
    DAEMON_DOWN_WINDOWS,
    DID_NOT_START,
    DOCKER_GROUP,
    GET_DOCKER_SCRIPT,
    INSTALL_FAILED,
    MAC_DMG,
    PERMISSION_DENIED,
    PLANTED_SCRIPT,
    REPO,
    RESTART_SHELL,
    USERMOD,
    WINDOWS_INSTALLER,
    FakeSystem,
    compose_file,
    desktop_docker_exe,
    docker_calls,
    same_dir,
)

from installer import install
from tests import harness

pytestmark = pytest.mark.acceptance

LINUX_SCRIPT_URL = "https://get.docker.com"
WINDOWS_DOCKER = r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
#: What `platform.machine()` says on each system's common hardware.
MACHINES = {"windows": "AMD64", "mac": "arm64", "linux": "x86_64"}


@pytest.fixture
def world(monkeypatch, tmp_path):
    """`world(os_name, system, machine=..., downloads=...)`: the installer's surroundings for one
    test (undone at teardown); returns the harness's world (`waited`, `fetched`, `temp_dir`,
    `program_files`)."""
    def make(os_name: str, system: FakeSystem, *, machine=None, downloads=None):
        machine = machine or MACHINES[os_name]
        return harness.installer_world(monkeypatch, tmp_path, os_name=os_name, machine=machine,
                                       run=system.run, which=system.which, downloads=downloads or {})
    return make


def _main(tmp_path, capsys):
    """`main` on a compose file in *tmp_path*; returns (exit code, everything printed)."""
    code = install.main(["--compose-file", str(compose_file(tmp_path))])
    printed = capsys.readouterr()
    return code, printed.out + printed.err


def _has(text: str, phrase: str) -> bool:
    return phrase.lower() in text.lower()


# ---------------------------------------------------------------------------
# EC1: the macOS download follows the machine
# ---------------------------------------------------------------------------

def test_mac_arm64_gets_the_arm64_docker_desktop_download():
    """EC1: "`docker_download_url("mac", "arm64")` names the arm64 Docker Desktop download"."""
    url = install.docker_download_url("mac", "arm64")

    assert url.startswith("https://desktop.docker.com/"), url
    assert "/arm64/" in url and url.endswith(".dmg"), url


def test_mac_x86_64_gets_the_amd64_docker_desktop_download():
    """EC1: "… and `docker_download_url("mac", "x86_64")` the amd64 one"."""
    url = install.docker_download_url("mac", "x86_64")

    assert url.startswith("https://desktop.docker.com/"), url
    assert "/amd64/" in url and "arm64" not in url and url.endswith(".dmg"), url


@pytest.mark.parametrize("machine", ["sparc64", "ppc64le", ""])
def test_an_unknown_mac_machine_raises_install_step_error(machine):
    """EC1: "an unknown machine raises `InstallStepError`" (with its step and reason)."""
    with pytest.raises(install.InstallStepError) as caught:
        install.docker_download_url("mac", machine)

    assert isinstance(caught.value.step, str) and caught.value.step.strip()
    assert isinstance(caught.value.reason, str) and caught.value.reason.strip()


def test_windows_on_amd64_keeps_the_amd64_installer():
    """Edge (EC1's rule on Windows): `platform.machine()` there says `AMD64`."""
    url = install.docker_download_url("windows", "AMD64")

    assert url.startswith("https://desktop.docker.com/"), url
    assert "/amd64/" in url and url.endswith(".exe"), url


# ---------------------------------------------------------------------------
# EC2: Linux, permission denied on the socket
# ---------------------------------------------------------------------------

def test_docker_problem_names_the_docker_group_when_the_socket_refuses_the_user():
    """EC2, the diagnosis: `docker info` fails with "permission denied"."""
    system = FakeSystem(info_rc=1, info_err=PERMISSION_DENIED)

    message = install.docker_problem("linux", run=system.run, which=system.which)

    assert message, "permission denied was not diagnosed"
    assert _has(message, DOCKER_GROUP), message
    assert USERMOD in message, message


@pytest.mark.parametrize("os_name, docker_path", [("linux", "/usr/bin/docker"), ("windows", WINDOWS_DOCKER),
                                                  ("mac", "/usr/local/bin/docker")])
def test_docker_problem_is_none_when_docker_answers(os_name, docker_path, world):
    """The public interface: "`None` when Docker answers"."""
    system = FakeSystem(docker_path=docker_path)
    world(os_name, system)

    assert install.docker_problem(os_name, run=system.run, which=system.which) is None


def test_main_reports_the_docker_group_at_once_on_linux(world, tmp_path, capsys):
    """EC2: "`main` prints "add your user to the docker group" with `sudo usermod -aG docker $USER`
    and returns 1 without the 60-second wait"."""
    system = FakeSystem(info_rc=1, info_err=PERMISSION_DENIED)
    built = world("linux", system)

    code, printed = _main(tmp_path, capsys)

    assert code == 1, printed
    assert _has(printed, DOCKER_GROUP) and USERMOD in printed, printed
    assert built.waited < 1, f"waited {built.waited}s before reporting"
    assert not _has(printed, DID_NOT_START), printed


# ---------------------------------------------------------------------------
# EC3: Windows, Docker Desktop installed but docker not on PATH
# ---------------------------------------------------------------------------

def test_docker_problem_says_restart_the_shell_when_docker_desktop_is_there_but_not_on_path(world):
    """EC3, the diagnosis."""
    system = FakeSystem(docker_on_path=False)
    built = world("windows", system)
    desktop_docker_exe(built.program_files)

    message = install.docker_problem("windows", run=system.run, which=system.which)

    assert message and _has(message, RESTART_SHELL), message


def test_main_says_restart_the_shell_at_once_on_windows(world, tmp_path, capsys):
    """EC3: "`main` prints "restart your shell so docker is on PATH" and returns 1 without the
    wait" — and installs nothing (Docker Desktop is already there)."""
    system = FakeSystem(docker_on_path=False)
    built = world("windows", system)
    desktop_docker_exe(built.program_files)

    code, printed = _main(tmp_path, capsys)

    assert code == 1, printed
    assert _has(printed, RESTART_SHELL), printed
    assert built.waited < 1, f"waited {built.waited}s before reporting"
    assert built.fetched == [], f"downloaded {built.fetched} although Docker Desktop is installed"


def test_without_docker_desktop_windows_installs_rather_than_asking_for_a_restart(world, tmp_path, capsys):
    """Edge (EC3's condition is Docker Desktop's `docker.exe` being there): with no Docker at all
    the installer goes for the Docker Desktop download (here unreachable, so EC6's message)."""
    system = FakeSystem(docker_on_path=False)
    built = world("windows", system)

    code, printed = _main(tmp_path, capsys)

    assert code == 1, printed
    assert not _has(printed, RESTART_SHELL), printed
    assert any("desktop.docker.com" in url for url in built.fetched), built.fetched
    assert INSTALL_FAILED in printed, printed


# ---------------------------------------------------------------------------
# EC4: a daemon that is down still gets the wait
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("os_name, docker_path, error", [
    ("linux", "/usr/bin/docker", DAEMON_DOWN_LINUX),
    ("windows", WINDOWS_DOCKER, DAEMON_DOWN_WINDOWS),
])
def test_a_daemon_that_is_down_gets_the_wait_then_did_not_start(os_name, docker_path, error, world,
                                                                 tmp_path, capsys):
    """EC4: "A daemon that is down still gets the wait, then the existing "did not start"
    message" (and neither of EC2's or EC3's diagnoses)."""
    system = FakeSystem(info_rc=1, info_err=error, docker_path=docker_path)
    built = world(os_name, system)

    code, printed = _main(tmp_path, capsys)

    assert code == 1, printed
    assert built.waited >= 60, f"waited only {built.waited}s"
    assert _has(printed, DID_NOT_START), printed
    assert not _has(printed, DOCKER_GROUP) and not _has(printed, RESTART_SHELL), printed


# ---------------------------------------------------------------------------
# EC5: downloads in a fresh private folder; the checked bytes are what runs
# ---------------------------------------------------------------------------

def _private_folder(path: Path, temp_dir: Path) -> None:
    folder = Path(path).parent
    assert not same_dir(str(folder), temp_dir), f"{path} is directly in the shared temp folder"
    assert Path(temp_dir).resolve() in folder.resolve().parents, f"{path} is not under {temp_dir}"
    if os.name == "posix":
        assert folder.stat().st_mode & 0o777 == 0o700, oct(folder.stat().st_mode)


def test_linux_runs_the_downloaded_script_and_never_a_file_planted_at_the_fixed_name(world):
    """EC5: "runs the bytes that passed the check; a file already at `<tempdir>/get-docker.sh`
    is neither read nor run"."""
    system = FakeSystem(docker_on_path=False)
    built = world("linux", system, downloads={LINUX_SCRIPT_URL: GET_DOCKER_SCRIPT})
    planted = Path(built.temp_dir) / "get-docker.sh"
    planted.write_bytes(PLANTED_SCRIPT)

    install.install_docker("linux")

    runs = [call for call in system.calls if call.contents()]
    assert any(GET_DOCKER_SCRIPT in call.contents() for call in runs), system.calls
    for call in runs:
        assert PLANTED_SCRIPT not in call.contents(), call.argv
        assert not any(same_dir(arg, planted) for arg in call.argv if os.path.isabs(arg)), call.argv
        for path, content in call.files.items():
            if content == GET_DOCKER_SCRIPT:
                _private_folder(Path(path), built.temp_dir)
    assert planted.read_bytes() == PLANTED_SCRIPT


def test_windows_runs_the_installer_it_checked_from_a_fresh_private_folder_each_time(world):
    """EC5 on Windows: two runs download into two different fresh folders under the temp folder
    (mode 0700 where POSIX), and run exactly the bytes downloaded."""
    system = FakeSystem(docker_on_path=False)
    built = world("windows", system, downloads={install.docker_download_url("windows", "AMD64"): WINDOWS_INSTALLER})

    install.install_docker("windows")
    install.install_docker("windows")

    started = [call for call in system.calls if call.argv and call.files.get(call.argv[0]) == WINDOWS_INSTALLER]
    assert len(started) == 2, [call.argv for call in system.calls]
    folders = {str(Path(call.argv[0]).parent.resolve()) for call in started}
    assert len(folders) == 2, f"both runs used {folders}"
    for call in started:
        _private_folder(Path(call.argv[0]), built.temp_dir)


def test_mac_mounts_the_image_it_checked_from_a_fresh_private_folder(world):
    """EC5 on macOS, with EC1's download: on arm64 the arm64 image is fetched, and the disk image
    `hdiutil` attaches is the downloaded one, in a fresh private folder."""
    system = FakeSystem(docker_on_path=False)
    url = install.docker_download_url("mac", "arm64")
    built = world("mac", system, machine="arm64", downloads={url: MAC_DMG})

    try:
        install.install_docker("mac")
    except install.InstallStepError:
        pass  # a later step (copying the app) may fail in this fake world; the image check is above it

    assert built.fetched and all("arm64" in fetched for fetched in built.fetched
                                 if "desktop.docker.com" in fetched), built.fetched
    attached = [call for call in system.calls if call.argv[:2] == ["hdiutil", "attach"]]
    assert attached, [call.argv for call in system.calls]
    images = [path for call in attached for path, content in call.files.items() if content == MAC_DMG]
    assert images, [call.argv for call in attached]
    for path in images:
        _private_folder(Path(path), built.temp_dir)


# ---------------------------------------------------------------------------
# EC6: a failed install is one line naming the step, exit 1, no traceback
# ---------------------------------------------------------------------------

LINUX_FAILURES = {
    "download unreachable": ({}, 0),
    "download too small": ({LINUX_SCRIPT_URL: b"#!/bin/sh\necho hi\n"}, 0),
    "download not a script": ({LINUX_SCRIPT_URL: b"<html>" + b"x" * 4000 + b"</html>"}, 0),
    "script fails": ({LINUX_SCRIPT_URL: GET_DOCKER_SCRIPT}, 1),
}


@pytest.mark.parametrize("case", list(LINUX_FAILURES))
def test_any_linux_install_failure_is_one_message_naming_the_step(case, world, tmp_path, capsys):
    """EC6: "Any `install_docker` failure prints `Installing Docker failed: <reason>` naming the
    step and returns 1, with no traceback" — `install_docker` raises `InstallStepError(step,
    reason)`, and `main` prints that step and reason."""
    downloads, other_rc = LINUX_FAILURES[case]
    system = FakeSystem(docker_on_path=False, other_rc=other_rc)
    world("linux", system, downloads=downloads)

    with pytest.raises(install.InstallStepError) as caught:
        install.install_docker("linux")
    capsys.readouterr()
    code, printed = _main(tmp_path, capsys)

    assert code == 1, printed
    assert "Traceback" not in printed, printed
    lines = [line for line in printed.splitlines() if INSTALL_FAILED in line]
    assert lines, printed
    assert caught.value.step and caught.value.step in printed, (caught.value.step, printed)
    assert caught.value.reason and caught.value.reason in printed, (caught.value.reason, printed)


def test_a_failed_download_and_a_failed_script_name_different_steps(world):
    """EC6: "naming the step": the step says which part failed."""
    steps = {}
    for case in ("download unreachable", "script fails"):
        downloads, other_rc = LINUX_FAILURES[case]
        system = FakeSystem(docker_on_path=False, other_rc=other_rc)
        world("linux", system, downloads=downloads)
        with pytest.raises(install.InstallStepError) as caught:
            install.install_docker("linux")
        steps[case] = caught.value.step

    assert steps["download unreachable"] != steps["script fails"], steps


def test_an_unknown_mac_machine_fails_the_install_cleanly(world, tmp_path, capsys):
    """EC6 with EC1's error: `main` on a Mac whose machine has no Docker Desktop build."""
    system = FakeSystem(docker_on_path=False)
    world("mac", system, machine="sparc64")

    code, printed = _main(tmp_path, capsys)

    assert code == 1, printed
    assert INSTALL_FAILED in printed and "Traceback" not in printed, printed


# ---------------------------------------------------------------------------
# EC7: launchers
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("compose_name", ["docker-compose.yml", "my compose.yml"])
def test_the_windows_launcher_is_byte_exact_crlf(tmp_path, compose_name):
    """EC7: "The Windows launcher's bytes contain `\\r\\n` line ends and no `\\r\\r\\n`"."""
    path = install.write_launcher("windows", target_dir=str(tmp_path), compose_name=compose_name)

    data = Path(path).read_bytes()
    assert b"\r\n" in data and b"\r\r\n" not in data, data
    assert data.count(b"\n") == data.count(b"\r\n"), f"a bare LF line end: {data!r}"


@pytest.mark.parametrize("os_name", ["windows", "mac", "linux"])
@pytest.mark.parametrize("compose_name", ["docker-compose.yml", "my compose.yml"])
def test_every_launcher_names_the_compose_file_relative_to_its_folder(tmp_path, os_name, compose_name):
    """EC7: "every launcher contains `-f "<compose file name>"`", relative to the launcher's
    folder (no absolute path of the install folder in it)."""
    path = Path(install.write_launcher(os_name, target_dir=str(tmp_path), compose_name=compose_name))

    assert same_dir(str(path.parent), tmp_path), path
    data = path.read_bytes()
    assert f'-f "{compose_name}"'.encode() in data, data
    for absolute in {str(tmp_path), tmp_path.as_posix(), str(tmp_path.resolve())}:
        assert absolute.encode() not in data, data


@pytest.mark.parametrize("os_name", ["mac", "linux"])
def test_the_posix_launchers_have_lf_line_ends(tmp_path, os_name):
    """Edge (EC7): a `\\r` in a bash launcher breaks it."""
    data = Path(install.write_launcher(os_name, target_dir=str(tmp_path))).read_bytes()

    assert b"\r" not in data, data


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_the_linux_launcher_runs_compose_with_its_file_from_its_own_folder(tmp_path):
    """EC7 and EC12 ("every installer branch runs for real as far as this host allows"): the Linux
    launcher, run by bash from another folder with a stub `docker`, starts compose with
    `-f "<compose file name>"` from the launcher's folder."""
    folder = tmp_path / "install here"
    folder.mkdir()
    launcher = Path(install.write_launcher("linux", target_dir=str(folder), compose_name="docker-compose.yml"))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = harness.stub_docker(bin_dir)

    done = harness.run_build_script(str(launcher), [], bin_dir)

    calls = [call for call in docker_calls(log) if "compose" in call["argv"]]
    assert calls, f"{done.stdout}{done.stderr}"
    argv = calls[0]["argv"]
    assert "-f" in argv and argv[argv.index("-f") + 1] == "docker-compose.yml", argv
    assert "up" in argv, argv
    assert same_dir(calls[0]["cwd"], folder), (calls[0]["cwd"], folder)


# ---------------------------------------------------------------------------
# Scope: the troubleshooting text
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("doc", ["docs/install.md", "docs/INSTALLATION.md"])
def test_the_install_docs_troubleshoot_the_docker_group_and_the_shell_restart(doc):
    """Scope: "the troubleshooting text in `docs/install.md` and `docs/INSTALLATION.md`": both name
    the docker-group fix and the restart-your-shell case."""
    text = (REPO / doc).read_text(encoding="utf-8")

    assert "usermod -aG docker" in text, doc
    assert re.search(r"restart\w*\s+(your|the)\s+(shell|terminal)", text, re.IGNORECASE), doc
