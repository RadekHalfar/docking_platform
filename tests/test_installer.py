"""Tests for installer/install.py (stdlib-only installer, run from a repo clone).

install_docker/start_docker_daemon are never exercised against a real
network or a real system installer — that's out of scope for a unit test.
install_docker's own download/verify/execute branching is tested with
urlretrieve and subprocess.run mocked out (see TestInstallDockerRefusesGarbageDownload).
"""
import hashlib
import os
import stat
import subprocess
import urllib.error
from pathlib import Path
from unittest.mock import ANY, Mock, call, patch

import pytest

from installer import install


class TestDetectOs:
    @patch("installer.install.platform.system")
    def test_windows(self, mock_system):
        mock_system.return_value = "Windows"
        assert install.detect_os() == "windows"

    @patch("installer.install.platform.system")
    def test_mac(self, mock_system):
        mock_system.return_value = "Darwin"
        assert install.detect_os() == "mac"

    @patch("installer.install.platform.system")
    def test_linux(self, mock_system):
        mock_system.return_value = "Linux"
        assert install.detect_os() == "linux"

    def test_returns_valid_string(self):
        assert install.detect_os() in ("windows", "mac", "linux")


class TestIsDockerInstalled:
    @patch("installer.install.subprocess.run")
    def test_docker_installed_returns_true(self, mock_run):
        mock_run.return_value = Mock(returncode=0)
        assert install.is_docker_installed() is True

    @patch("installer.install.subprocess.run")
    def test_docker_not_found_returns_false(self, mock_run):
        mock_run.side_effect = FileNotFoundError()
        assert install.is_docker_installed() is False

    @patch("installer.install.subprocess.run")
    def test_docker_nonzero_exit_returns_false(self, mock_run):
        mock_run.return_value = Mock(returncode=1)
        assert install.is_docker_installed() is False


class TestIsDockerRunning:
    @patch("installer.install.subprocess.run")
    def test_running_returns_true(self, mock_run):
        mock_run.return_value = Mock(returncode=0)
        assert install.is_docker_running() is True

    @patch("installer.install.subprocess.run")
    def test_not_running_returns_false(self, mock_run):
        mock_run.return_value = Mock(returncode=1)
        assert install.is_docker_running() is False

    @patch("installer.install.subprocess.run")
    def test_docker_not_found_returns_false(self, mock_run):
        mock_run.side_effect = FileNotFoundError()
        assert install.is_docker_running() is False


class TestWaitForHealth:
    @patch("installer.install.urllib.request.urlopen")
    def test_success_on_first_try(self, mock_urlopen):
        mock_urlopen.return_value.__enter__ = Mock(return_value=Mock(status=200))
        mock_urlopen.return_value.__exit__ = Mock(return_value=False)
        assert install.wait_for_health("http://x", timeout=5, poll_interval=0.01) is True

    @patch("installer.install.time.sleep", return_value=None)
    @patch("installer.install.urllib.request.urlopen")
    def test_timeout_returns_false(self, mock_urlopen, mock_sleep):
        mock_urlopen.side_effect = urllib.error.URLError("refused")
        assert install.wait_for_health("http://x", timeout=0.05, poll_interval=0.01) is False

    @patch("installer.install.time.sleep", return_value=None)
    @patch("installer.install.urllib.request.urlopen")
    def test_non_200_status_keeps_polling_until_timeout(self, mock_urlopen, mock_sleep):
        mock_urlopen.return_value.__enter__ = Mock(return_value=Mock(status=503))
        mock_urlopen.return_value.__exit__ = Mock(return_value=False)
        assert install.wait_for_health("http://x", timeout=0.05, poll_interval=0.01) is False


class TestBuildAndStartServices:
    @patch("installer.install.subprocess.run")
    def test_build_images_builds_the_base_then_compose_in_compose_files_dir(self, mock_run, tmp_path, monkeypatch):
        """Every service image starts FROM mcp-docking-base, which no compose service builds, so a
        clean machine has to build it first."""
        monkeypatch.delenv("DOCKING_IMAGE_TAG", raising=False)
        compose_file = tmp_path / "docker-compose.yml"
        compose_file.write_text("services: {}")
        resolved = str(compose_file.resolve())
        folder = str(Path(resolved).parent)

        install.build_images(str(compose_file))

        assert mock_run.call_args_list == [
            call(["docker", "build", "-f", str(Path(folder) / "docker" / "base.Dockerfile"),
                  "-t", "mcp-docking-base:latest", folder], check=True, cwd=folder),
            call(["docker", "compose", "-f", resolved, "build"], check=True, cwd=folder),
        ]

    @patch("installer.install.subprocess.run")
    def test_the_base_takes_the_tag_compose_builds_with(self, mock_run, tmp_path, monkeypatch):
        monkeypatch.setenv("DOCKING_IMAGE_TAG", "s19")
        compose_file = tmp_path / "docker-compose.yml"
        compose_file.write_text("services: {}")

        install.build_images(str(compose_file))

        assert "mcp-docking-base:s19" in mock_run.call_args_list[0].args[0]

    def test_a_failed_base_build_stops_before_compose(self, tmp_path, monkeypatch):
        calls = []

        def run(argv, check, cwd):
            calls.append(argv)
            raise subprocess.CalledProcessError(1, argv)
        monkeypatch.setattr(install.subprocess, "run", run)
        compose_file = tmp_path / "docker-compose.yml"
        compose_file.write_text("services: {}")

        with pytest.raises(subprocess.CalledProcessError):
            install.build_images(str(compose_file))

        assert len(calls) == 1 and calls[0][:2] == ["docker", "build"]

    @patch("installer.install.subprocess.run")
    def test_start_services_calls_compose_up_in_compose_files_dir(self, mock_run, tmp_path):
        compose_file = tmp_path / "docker-compose.yml"
        compose_file.write_text("services: {}")
        resolved = str(compose_file.resolve())

        install.start_services(str(compose_file))

        mock_run.assert_called_once_with(
            ["docker", "compose", "-f", resolved, "up", "-d", "--remove-orphans"],
            check=True,
            cwd=str(Path(resolved).parent),
        )

    @patch("installer.install.subprocess.run")
    def test_relative_compose_file_does_not_double_apply_dotdot(self, mock_run, tmp_path, monkeypatch):
        # Regression test: a relative "-f ../docker-compose.yml" combined with
        # a cwd naively derived from that same relative path would resolve
        # two directories up instead of one.
        repo_dir = tmp_path / "repo"
        subdir = repo_dir / "dist"
        subdir.mkdir(parents=True)
        compose_file = repo_dir / "docker-compose.yml"
        compose_file.write_text("services: {}")
        monkeypatch.chdir(subdir)

        install.build_images("../docker-compose.yml")

        called_args, called_kwargs = mock_run.call_args
        assert called_kwargs["cwd"] == str(repo_dir.resolve())
        assert called_args[0][3] == str(compose_file.resolve())


class TestWriteLauncher:
    def test_writes_windows_launcher(self, tmp_path):
        path = install.write_launcher("windows", target_dir=str(tmp_path))
        assert path.exists()
        assert path.name == "docking-platform.bat"
        assert 'docker compose -f "docker-compose.yml" up -d --remove-orphans' in path.read_text()

    @pytest.mark.parametrize("name", ['a"b.yml', "a$b.yml", "a`b.yml", "a%b.yml", "a\nb.yml"])
    def test_refuses_a_compose_name_it_cannot_quote(self, tmp_path, name):
        with pytest.raises(ValueError, match="cannot name"):
            install.write_launcher("linux", target_dir=str(tmp_path), compose_name=name)
        assert list(tmp_path.iterdir()) == []

    def test_writes_mac_launcher_executable(self, tmp_path):
        path = install.write_launcher("mac", target_dir=str(tmp_path))
        assert path.exists()
        assert os.access(path, os.X_OK)

    def test_writes_linux_launcher_executable(self, tmp_path):
        path = install.write_launcher("linux", target_dir=str(tmp_path))
        assert path.exists()
        assert os.access(path, os.X_OK)


class TestMainRequiresComposeFile:
    def test_missing_compose_file_prints_helpful_message_and_exits_nonzero(self, tmp_path, capsys):
        rc = install.main(["--compose-file", str(tmp_path / "does-not-exist.yml")])
        out = capsys.readouterr().out

        assert rc == 1
        assert "not found" in out
        assert "clone" in out


class TestMainBuildAndStartFailures:
    @patch("installer.install.build_images")
    @patch("installer.install.is_docker_running", return_value=True)
    @patch("installer.install.is_docker_installed", return_value=True)
    @patch("installer.install.docker_problem", return_value=None)
    def test_build_failure_prints_clean_message_and_exits_nonzero(
        self, mock_problem, mock_installed, mock_running, mock_build, tmp_path, capsys
    ):
        compose_file = tmp_path / "docker-compose.yml"
        compose_file.write_text("services: {}")
        mock_build.side_effect = subprocess.CalledProcessError(1, ["docker", "compose", "build"])

        rc = install.main(["--compose-file", str(compose_file)])
        out = capsys.readouterr().out

        assert rc == 1
        assert "  Building the images failed: " in out
        assert "Traceback" not in out

    @patch("installer.install.start_services")
    @patch("installer.install.build_images")
    @patch("installer.install.is_docker_running", return_value=True)
    @patch("installer.install.is_docker_installed", return_value=True)
    @patch("installer.install.docker_problem", return_value=None)
    def test_start_services_failure_prints_clean_message_and_exits_nonzero(
        self, mock_problem, mock_installed, mock_running, mock_build, mock_start, tmp_path, capsys
    ):
        compose_file = tmp_path / "docker-compose.yml"
        compose_file.write_text("services: {}")
        mock_start.side_effect = subprocess.CalledProcessError(1, ["docker", "compose", "up", "-d"])

        rc = install.main(["--compose-file", str(compose_file)])
        out = capsys.readouterr().out

        assert rc == 1
        assert "'docker compose up' failed" in out
        assert "Traceback" not in out

    @patch("installer.install.write_launcher")
    @patch("installer.install.open_browser")
    @patch("installer.install.wait_for_health", return_value=True)
    @patch("installer.install.start_services")
    @patch("installer.install.build_images")
    @patch("installer.install.is_docker_running", return_value=True)
    @patch("installer.install.is_docker_installed", return_value=True)
    @patch("installer.install.docker_problem", return_value=None)
    def test_success_path_calls_steps_in_order_and_returns_zero(
        self,
        mock_problem,
        mock_installed,
        mock_running,
        mock_build,
        mock_start,
        mock_wait,
        mock_open_browser,
        mock_write_launcher,
        tmp_path,
    ):
        compose_file = tmp_path / "docker-compose.yml"
        compose_file.write_text("services: {}")

        rc = install.main(["--compose-file", str(compose_file)])

        assert rc == 0
        mock_build.assert_called_once_with(str(compose_file), host=ANY)
        mock_start.assert_called_once_with(str(compose_file), host=ANY)
        mock_open_browser.assert_called_once_with("http://localhost:3000", host=ANY)
        mock_write_launcher.assert_called_once_with(
            install.detect_os(), target_dir=str(tmp_path), compose_name="docker-compose.yml")

    @patch("installer.install.open_browser")
    @patch("installer.install.wait_for_health", return_value=True)
    @patch("installer.install.start_services")
    @patch("installer.install.build_images")
    @patch("installer.install.is_docker_running", return_value=True)
    @patch("installer.install.is_docker_installed", return_value=True)
    @patch("installer.install.docker_problem", return_value=None)
    def test_a_compose_name_no_launcher_can_quote_still_succeeds_without_one(
        self, mock_problem, mock_installed, mock_running, mock_build, mock_start, mock_wait,
        mock_open_browser, tmp_path, capsys,
    ):
        compose_file = tmp_path / "my$compose.yml"
        compose_file.write_text("services: {}")

        rc = install.main(["--compose-file", str(compose_file)])

        assert rc == 0
        assert "No launcher written" in capsys.readouterr().out
        assert not any(p.name.startswith("docking-platform") for p in tmp_path.iterdir())


class TestDryRun:
    def test_dry_run_prints_expected_steps(self, capsys):
        rc = install.main(["--dry-run"])
        out = capsys.readouterr().out

        assert rc == 0
        assert "[DRY RUN] [1/5] Would: Checking Docker...\n" in out
        assert "[DRY RUN] [3/5] Would: Building platform images (first run ~5 min)...\n" in out
        assert "[DRY RUN] [4/5] Would: Starting services...\n" in out
        assert "[DRY RUN] Would open http://localhost:3000\n" in out

    @patch("installer.install.subprocess.run")
    @patch("installer.install.urllib.request.urlretrieve")
    @patch("installer.install.urllib.request.urlopen")
    def test_dry_run_touches_neither_subprocess_nor_network(
        self, mock_urlopen, mock_urlretrieve, mock_run
    ):
        install.main(["--dry-run"])
        mock_run.assert_not_called()
        mock_urlretrieve.assert_not_called()
        mock_urlopen.assert_not_called()


class TestDownloadAndVerify:
    """_download_and_verify() sanity-checks a downloaded installer before
    anything is allowed to execute it -- it can't pin a hash for Docker's
    own upstream installers (they're versioned and change over time), so
    this is the next-best defense: reject non-HTTPS, reject a suspiciously
    small/corrupted download, and reject a shell script missing its shebang."""

    def test_rejects_non_https_url(self, tmp_path):
        with pytest.raises(ValueError, match="HTTPS"):
            install._download_and_verify("http://example.com/x.sh", tmp_path / "x.sh")

    @patch("installer.install.urllib.request.urlretrieve")
    def test_rejects_download_smaller_than_min_size(self, mock_urlretrieve, tmp_path):
        dest = tmp_path / "get-docker.sh"

        def _fake_download(url, path):
            Path(path).write_bytes(b"<html>captive portal</html>")

        mock_urlretrieve.side_effect = _fake_download

        with pytest.raises(RuntimeError, match="corrupted"):
            install._download_and_verify(
                "https://get.docker.com", dest, min_size=1024, expect_shebang=True
            )

    @patch("installer.install.urllib.request.urlretrieve")
    def test_rejects_script_without_shebang(self, mock_urlretrieve, tmp_path):
        dest = tmp_path / "get-docker.sh"

        def _fake_download(url, path):
            Path(path).write_bytes(b"not a shell script " * 100)

        mock_urlretrieve.side_effect = _fake_download

        with pytest.raises(RuntimeError, match="shebang"):
            install._download_and_verify(
                "https://get.docker.com", dest, min_size=10, expect_shebang=True
            )

    @patch("installer.install.urllib.request.urlretrieve")
    def test_accepts_plausible_shell_script_and_prints_checksum(self, mock_urlretrieve, tmp_path, capsys):
        dest = tmp_path / "get-docker.sh"

        def _fake_download(url, path):
            Path(path).write_bytes(b"#!/bin/sh\necho installing docker\n" * 50)

        mock_urlretrieve.side_effect = _fake_download

        install._download_and_verify(
            "https://get.docker.com", dest, min_size=10, expect_shebang=True
        )

        out = capsys.readouterr().out
        content = b"#!/bin/sh\necho installing docker\n" * 50
        assert f"sha256={hashlib.sha256(content).hexdigest()})" in out
        assert "https://get.docker.com" in out


class TestInstallDockerRefusesGarbageDownload:
    """A corrupted/intercepted download must never reach subprocess.run."""

    @patch("installer.install.subprocess.run")
    @patch("installer.install.urllib.request.urlretrieve")
    def test_linux_install_docker_aborts_before_running_garbage_script(
        self, mock_urlretrieve, mock_run, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(install.tempfile, "gettempdir", lambda: str(tmp_path))

        def _fake_download(url, path):
            Path(path).write_bytes(b"tiny")

        mock_urlretrieve.side_effect = _fake_download

        with pytest.raises(RuntimeError):
            install.install_docker("linux")

        mock_run.assert_not_called()


class TestInstallSteps:
    """A program that cannot start is the step's failure, not a traceback."""

    @patch("installer.install.subprocess.run", side_effect=FileNotFoundError(2, "No such file or directory"))
    def test_a_missing_program_names_the_step(self, mock_run):
        with pytest.raises(install.InstallStepError) as caught:
            install._run_step("open the Docker Desktop disk image", ["hdiutil", "attach", "x.dmg"])

        assert caught.value.step == "open the Docker Desktop disk image"
        assert caught.value.reason == "could not start hdiutil: No such file or directory"

    @patch("installer.install.subprocess.run",
           side_effect=subprocess.CalledProcessError(3, ["/private/tmp/x/get-docker.sh"]))
    def test_a_failed_program_names_its_status_not_its_path(self, mock_run):
        with pytest.raises(install.InstallStepError) as caught:
            install._run_step("run the Docker install script", ["/private/tmp/x/get-docker.sh"])

        assert caught.value.reason == "get-docker.sh exited with status 3"

    def test_windows_on_arm_gets_the_arm64_installer(self):
        assert "/win/main/arm64/" in install.docker_download_url("windows", "ARM64")

    def test_linux_gets_the_convenience_script_on_any_cpu(self):
        assert install.docker_download_url("linux", "riscv64") == "https://get.docker.com"

    def test_the_error_reads_as_step_and_reason(self):
        assert str(install.InstallStepError("a step", "a reason")) == "a step: a reason"

    def test_a_download_folder_that_cannot_be_made_is_a_step_failure(self, monkeypatch):
        def no_folder(prefix):
            raise PermissionError(13, "Permission denied")
        monkeypatch.setattr(install.tempfile, "mkdtemp", no_folder)

        with pytest.raises(install.InstallStepError) as caught:
            install.install_docker("linux")

        assert caught.value.step == "make a private download folder"
        assert caught.value.reason == "could not create a temporary folder: Permission denied"

    def test_a_cleanup_that_fails_keeps_the_steps_own_error(self, tmp_path, monkeypatch):
        """Deleting the download is best effort: a locked file must not replace the real failure."""
        folder = tmp_path / "dl"
        folder.mkdir()
        monkeypatch.setattr(install.tempfile, "mkdtemp", lambda prefix: str(folder))

        def fetch(url, dest, **checks):
            dest.write_bytes(b"#!/bin/sh\n")
        monkeypatch.setattr(install, "_fetch", fetch)
        monkeypatch.setattr(install, "_run_step", _raise_step("run the Docker install script", "sh exited with status 1"))
        monkeypatch.setattr(install.Path, "unlink", _raise_locked)

        with pytest.raises(install.InstallStepError) as caught:
            install.install_docker("linux")

        assert caught.value.step == "run the Docker install script"

    def test_a_cleanup_that_fails_after_success_raises_nothing(self, tmp_path, monkeypatch):
        folder = tmp_path / "dl"
        folder.mkdir()
        monkeypatch.setattr(install.tempfile, "mkdtemp", lambda prefix: str(folder))
        monkeypatch.setattr(install, "_fetch", lambda url, dest, **checks: dest.write_bytes(b"#!/bin/sh\n"))
        monkeypatch.setattr(install, "_run_step", lambda step, argv, **_: None)
        monkeypatch.setattr(install.Path, "unlink", _raise_locked)

        assert install.install_docker("linux") is None

    def test_a_detach_that_cannot_start_keeps_the_copy_steps_error(self, tmp_path, monkeypatch):
        folder = tmp_path / "dl"
        folder.mkdir()
        monkeypatch.setattr(install.tempfile, "mkdtemp", lambda prefix: str(folder))
        monkeypatch.setattr(install.platform, "machine", lambda: "arm64")
        monkeypatch.setattr(install, "_fetch", lambda url, dest, **checks: dest.write_bytes(b"x"))
        calls = []

        def run_step(step, argv, **_):
            calls.append(step)
            if step == "copy Docker.app to /Applications":
                raise install.InstallStepError(step, "cp exited with status 1")
        monkeypatch.setattr(install, "_run_step", run_step)

        def no_hdiutil(argv, check=False, **_):
            raise FileNotFoundError(2, "No such file or directory")
        monkeypatch.setattr(install.subprocess, "run", no_hdiutil)

        with pytest.raises(install.InstallStepError) as caught:
            install.install_docker("mac")

        assert caught.value.step == "copy Docker.app to /Applications"
        assert calls == ["open the Docker Desktop disk image", "copy Docker.app to /Applications"]


def _raise_step(step, reason):
    def run_step(step_name, argv, **_):
        raise install.InstallStepError(step, reason)
    return run_step


def _raise_locked(self, missing_ok=False):
    raise PermissionError(13, "The process cannot access the file")


def test_the_env_file_the_installer_writes_is_readable_by_its_owner_only(tmp_path):
    """The secret and the LLM key live in .env, so on a shared host no other local user may
    read it. On Windows the mode bits mean little, so only POSIX is asserted."""
    assert install.ensure_env_secret(tmp_path) is True

    mode = stat.S_IMODE((tmp_path / ".env").stat().st_mode)
    if os.name == "posix":
        assert mode == 0o600, oct(mode)


def test_an_env_file_that_already_exists_keeps_its_own_permissions(tmp_path):
    """Only a file the installer creates is narrowed: it does not change a mode the owner chose."""
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_PROVIDER=none\n", encoding="utf-8")
    if os.name == "posix":
        env_file.chmod(0o640)

    assert install.ensure_env_secret(tmp_path) is True

    if os.name == "posix":
        assert stat.S_IMODE(env_file.stat().st_mode) == 0o640
    assert "LLM_PROVIDER=none" in env_file.read_text(encoding="utf-8")


class TestSharedEnvFileWarning:
    """An existing .env keeps its owner's mode, so the installer says when other users can read it."""

    def _env(self, tmp_path, mode):
        env_file = tmp_path / ".env"
        env_file.write_text("MCP_SHARED_SECRET=x\n", encoding="utf-8")
        env_file.chmod(mode)
        return env_file

    @pytest.mark.skipif(os.name != "posix", reason="mode bits are POSIX")
    @pytest.mark.parametrize("mode", [0o644, 0o640, 0o604, 0o620, 0o602])
    def test_a_group_or_world_bit_is_reported(self, tmp_path, mode):
        self._env(tmp_path, mode)
        assert install.env_file_readable_by_others(tmp_path) is True

    @pytest.mark.skipif(os.name != "posix", reason="mode bits are POSIX")
    @pytest.mark.parametrize("mode", [0o600, 0o400, 0o700])
    def test_an_owner_only_file_is_not(self, tmp_path, mode):
        self._env(tmp_path, mode)
        assert install.env_file_readable_by_others(tmp_path) is False

    def test_a_missing_file_is_not(self, tmp_path):
        assert install.env_file_readable_by_others(tmp_path, posix=True) is False

    def test_off_posix_nothing_is_reported(self, tmp_path):
        (tmp_path / ".env").write_text("x\n", encoding="utf-8")
        assert install.env_file_readable_by_others(tmp_path, posix=False) is False

    def test_main_prints_the_warning_after_the_secret_step(self, tmp_path, monkeypatch, capsys):
        compose = tmp_path / "docker-compose.yml"
        compose.write_text("services: {}\n", encoding="utf-8")
        monkeypatch.setattr(install, "env_file_readable_by_others", lambda install_dir: True)
        monkeypatch.setattr(install, "docker_problem", lambda os_name, **_: "stop here")
        assert install.main(["--compose-file", str(compose)]) == 1
        out = capsys.readouterr().out
        assert f"  Warning: {install.ENV_SHARED_MESSAGE}\n" in out
        assert out.index("Warning:") < out.index("[1/5]")

    def test_main_is_silent_when_the_file_is_private(self, tmp_path, monkeypatch, capsys):
        compose = tmp_path / "docker-compose.yml"
        compose.write_text("services: {}\n", encoding="utf-8")
        monkeypatch.setattr(install, "env_file_readable_by_others", lambda install_dir: False)
        monkeypatch.setattr(install, "docker_problem", lambda os_name, **_: "stop here")
        install.main(["--compose-file", str(compose)])
        assert "Warning:" not in capsys.readouterr().out

    def test_the_message_says_how_to_fix_it(self):
        assert install.ENV_SHARED_MESSAGE == (
            ".env is readable by other users on this machine, and it holds the shared secret. "
            "Make it private: chmod 600 .env"
        )


SETTINGS = ".docking_platform_settings.json"


def _old_settings(install_dir: Path, text: str = '{"provider": "openai"}') -> Path:
    old = install_dir / "cache" / SETTINGS
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text(text, encoding="utf-8")
    return old


def test_move_settings_file_moves_the_file_into_ui_settings_and_says_so(tmp_path, capsys):
    old = _old_settings(tmp_path)

    install.move_settings_file(tmp_path)

    new = tmp_path / "ui_settings" / SETTINGS
    assert new.read_text(encoding="utf-8") == '{"provider": "openai"}'
    assert not old.exists()
    assert capsys.readouterr().out == (
        f"  Moved {old} to {new} (the GUI's settings now live in ui_settings/).\n")


def test_move_settings_file_leaves_both_when_ui_settings_has_one(tmp_path, capsys):
    old = _old_settings(tmp_path, "old")
    new = tmp_path / "ui_settings" / SETTINGS
    new.parent.mkdir()
    new.write_text("new", encoding="utf-8")

    install.move_settings_file(tmp_path)

    assert (old.read_text(encoding="utf-8"), new.read_text(encoding="utf-8")) == ("old", "new")
    assert capsys.readouterr().out == (
        f"  {new} already exists, so {old} was left where it is. Delete {old}: "
        "it may hold a remembered API key.\n")


def test_move_settings_file_makes_the_folder_even_with_nothing_to_move(tmp_path, capsys):
    install.move_settings_file(tmp_path)
    install.move_settings_file(tmp_path)

    assert (tmp_path / "ui_settings").is_dir()
    assert list((tmp_path / "ui_settings").iterdir()) == []
    assert capsys.readouterr().out == ""


@patch("installer.install.docker_problem", return_value="first line\nsecond line")
def test_a_docker_problem_is_printed_with_every_line_indented(mock_problem, tmp_path, capsys):
    compose_file = tmp_path / "docker-compose.yml"
    compose_file.write_text("services: {}")

    assert install.main(["--compose-file", str(compose_file)]) == 1
    assert "  first line\n  second line\n" in capsys.readouterr().out


# --- The secret's exact shape, the Windows daemon start, the tag from .env, OS errors ------------

HEX64 = r"MCP_SHARED_SECRET=[0-9a-f]{64}"


class TestEnvSecretShape:
    def test_a_new_env_holds_exactly_one_line_with_64_hex_characters(self, tmp_path):
        import re

        assert install.ensure_env_secret(tmp_path) is True
        text = (tmp_path / ".env").read_text(encoding="utf-8")
        assert re.fullmatch(HEX64 + r"\n", text), text

    def test_the_other_lines_are_kept_exactly_and_the_secret_goes_last(self, tmp_path):
        import re

        env_file = tmp_path / ".env"
        env_file.write_text("LLM_PROVIDER=none\nLLM_BASE_URL=http://h/?a=b\n# note\n", encoding="utf-8")

        assert install.ensure_env_secret(tmp_path) is True
        text = env_file.read_text(encoding="utf-8")
        assert re.fullmatch(r"LLM_PROVIDER=none\nLLM_BASE_URL=http://h/\?a=b\n# note\n" + HEX64 + r"\n", text), text

    def test_an_empty_secret_line_is_replaced_not_kept_beside_the_new_one(self, tmp_path):
        env_file = tmp_path / ".env"
        env_file.write_text("MCP_SHARED_SECRET=\nLLM_PROVIDER=none\n", encoding="utf-8")

        assert install.ensure_env_secret(tmp_path) is True
        lines = env_file.read_text(encoding="utf-8").splitlines()
        assert [line for line in lines if line.startswith("MCP_SHARED_SECRET")] == [lines[-1]]
        assert lines[0] == "LLM_PROVIDER=none"

    def test_a_set_secret_is_reported_as_not_written(self, tmp_path):
        env_file = tmp_path / ".env"
        env_file.write_text("MCP_SHARED_SECRET=" + "k" * 40 + "\n", encoding="utf-8")
        assert install.ensure_env_secret(tmp_path) is False


class TestWeakEnvSecretWarning:
    """A secret the services will refuse (under 32 characters, or quotes around nothing) is kept,
    since the installer never replaces a secret, but main says so before Docker is touched."""

    @pytest.mark.parametrize("value", ['""', "''", "short", '"' + "k" * 31 + '"'])
    def test_a_value_the_services_refuse_is_named(self, tmp_path, value):
        (tmp_path / ".env").write_text(f"MCP_SHARED_SECRET={value}\n", encoding="utf-8")
        assert install.weak_env_secret(tmp_path) is True

    @pytest.mark.parametrize("value", ["k" * 32, '"' + "k" * 32 + '"'])
    def test_a_usable_value_is_not(self, tmp_path, value):
        (tmp_path / ".env").write_text(f"MCP_SHARED_SECRET={value}\n", encoding="utf-8")
        assert install.weak_env_secret(tmp_path) is False

    def test_a_missing_file_is_not(self, tmp_path):
        assert install.weak_env_secret(tmp_path) is False

    def test_main_warns_and_keeps_the_value(self, tmp_path, monkeypatch, capsys):
        compose = tmp_path / "docker-compose.yml"
        compose.write_text("services: {}\n", encoding="utf-8")
        (tmp_path / ".env").write_text('MCP_SHARED_SECRET=""\n', encoding="utf-8")
        monkeypatch.setattr(install, "docker_problem", lambda os_name, **_: "stop here")

        assert install.main(["--compose-file", str(compose)]) == 1

        assert f"  Warning: {install.WEAK_SECRET_MESSAGE}\n" in capsys.readouterr().out
        assert (tmp_path / ".env").read_text(encoding="utf-8") == 'MCP_SHARED_SECRET=""\n'


class TestStartDockerDaemon:
    def test_windows_launches_docker_desktop_from_program_files(self, tmp_path, monkeypatch):
        exe = tmp_path / "Docker" / "Docker" / "Docker Desktop.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"")
        monkeypatch.setenv("ProgramFiles", str(tmp_path))
        launched = []
        monkeypatch.setattr(install.subprocess, "Popen", lambda argv: launched.append(argv))

        install.start_docker_daemon("windows")

        assert launched == [[str(exe)]]

    def test_windows_without_docker_desktop_launches_nothing(self, tmp_path, monkeypatch):
        monkeypatch.setenv("ProgramFiles", str(tmp_path))
        launched = []
        monkeypatch.setattr(install.subprocess, "Popen", lambda argv: launched.append(argv))

        install.start_docker_daemon("windows")

        assert launched == []

    def test_mac_opens_the_docker_app_and_linux_launches_nothing(self, monkeypatch):
        launched = []
        monkeypatch.setattr(install.subprocess, "Popen", lambda argv: launched.append(argv))

        install.start_docker_daemon("mac")
        install.start_docker_daemon("linux")

        assert launched == [["open", "-a", "Docker"]]


class TestBaseTagFromEnvFile:
    """Compose reads DOCKING_IMAGE_TAG from the shell, else from .env beside the compose file; the
    base must carry the tag the services are then built FROM."""

    def _build(self, tmp_path, monkeypatch):
        calls = []
        monkeypatch.setattr(install.subprocess, "run", lambda argv, check, cwd: calls.append(argv))
        compose = tmp_path / "docker-compose.yml"
        compose.write_text("services: {}", encoding="utf-8")
        install.build_images(str(compose))
        return calls[0]

    def test_the_env_file_tag_is_used_when_the_shell_has_none(self, tmp_path, monkeypatch):
        monkeypatch.delenv("DOCKING_IMAGE_TAG", raising=False)
        (tmp_path / ".env").write_text("LLM_PROVIDER=none\nDOCKING_IMAGE_TAG=v2\n", encoding="utf-8")
        assert "mcp-docking-base:v2" in self._build(tmp_path, monkeypatch)

    def test_the_shell_wins_over_the_env_file(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DOCKING_IMAGE_TAG", "shell")
        (tmp_path / ".env").write_text("DOCKING_IMAGE_TAG=v2\n", encoding="utf-8")
        assert "mcp-docking-base:shell" in self._build(tmp_path, monkeypatch)

    def test_an_empty_env_file_value_means_latest(self, tmp_path, monkeypatch):
        monkeypatch.delenv("DOCKING_IMAGE_TAG", raising=False)
        (tmp_path / ".env").write_text("DOCKING_IMAGE_TAG=\n", encoding="utf-8")
        assert "mcp-docking-base:latest" in self._build(tmp_path, monkeypatch)


class TestDockerMissingMidway:
    """docker gone from PATH after the checks (a half-finished install) is a message, not a traceback."""

    @patch("installer.install.is_docker_running", return_value=True)
    @patch("installer.install.is_docker_installed", return_value=True)
    @patch("installer.install.docker_problem", return_value=None)
    def test_a_build_that_cannot_start_docker_is_a_message(self, _p, _i, _r, tmp_path, monkeypatch, capsys):
        compose = tmp_path / "docker-compose.yml"
        compose.write_text("services: {}", encoding="utf-8")

        def run(argv, check, cwd):
            raise FileNotFoundError(2, "No such file or directory", "docker")
        monkeypatch.setattr(install.subprocess, "run", run)

        assert install.main(["--compose-file", str(compose)]) == 1
        out = capsys.readouterr().out
        assert "  Building the images failed: " in out

    @patch("installer.install.build_images")
    @patch("installer.install.is_docker_running", return_value=True)
    @patch("installer.install.is_docker_installed", return_value=True)
    @patch("installer.install.docker_problem", return_value=None)
    def test_a_start_that_cannot_run_docker_is_a_message(self, _p, _i, _r, _b, tmp_path, monkeypatch, capsys):
        compose = tmp_path / "docker-compose.yml"
        compose.write_text("services: {}", encoding="utf-8")

        def run(argv, check, cwd):
            raise PermissionError(13, "Permission denied", "docker")
        monkeypatch.setattr(install.subprocess, "run", run)

        assert install.main(["--compose-file", str(compose)]) == 1
        assert "'docker compose up' failed" in capsys.readouterr().out
