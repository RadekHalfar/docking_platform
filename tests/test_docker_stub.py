"""tests/docker_stub.py: the logging `docker` stand-in and the script runner the build-script
and installer checks use (no real `docker` is started)."""

import os
import shutil

import pytest

from tests import docker_stub

needs_powershell = pytest.mark.skipif(os.name != "nt" and shutil.which("pwsh") is None, reason="needs PowerShell")


def _script(tmp_path, body, suffix=".sh"):
    path = tmp_path / f"probe{suffix}"
    path.write_text(body, encoding="utf-8", newline="\n" if suffix == ".sh" else "\r\n")
    return str(path)


def test_the_stub_logs_each_call_with_its_folder_and_exits_0(tmp_path):
    log = docker_stub.write_stub(tmp_path / "bin")
    script = _script(tmp_path, 'docker build -f "docker/base.Dockerfile" -t "a b:t" .\ndocker image ls\n')

    done = docker_stub.run_script(script, [], tmp_path / "bin")

    assert done.returncode == 0, done.stderr
    calls = docker_stub.read_log(log)
    assert [c["argv"] for c in calls] == [["build", "-f", "docker/base.Dockerfile", "-t", "a b:t", "."], ["image", "ls"]]
    assert os.path.samefile(calls[0]["cwd"], docker_stub.REPO)


def test_the_stub_fails_a_call_naming_a_fail_on_text(tmp_path):
    log = docker_stub.write_stub(tmp_path / "bin", fail_on=["Dockerfile.ui"])
    script = _script(tmp_path, 'docker build -f Dockerfile.ui .; echo "rc=$?"\ndocker build -f other .; echo "rc=$?"\n')

    done = docker_stub.run_script(script, [], tmp_path / "bin")

    assert "rc=1" in done.stdout and "rc=0" in done.stdout, done.stdout + done.stderr
    assert len(docker_stub.read_log(log)) == 2


def test_the_only_docker_on_path_is_the_stub(tmp_path):
    docker_stub.write_stub(tmp_path / "bin")
    script = _script(tmp_path, "command -v docker\n")

    done = docker_stub.run_script(script, [], tmp_path / "bin")

    assert "bin/docker" in done.stdout.replace("\\", "/"), done.stdout + done.stderr


def test_no_log_before_the_first_call(tmp_path):
    assert docker_stub.read_log(docker_stub.write_stub(tmp_path / "bin")) == []


@needs_powershell
def test_powershell_finds_the_stub_and_reads_its_exit_code(tmp_path):
    log = docker_stub.write_stub(tmp_path / "bin", fail_on=["bad"])
    script = _script(tmp_path, '& docker build -f "x y" .\nWrite-Output "rc=$LASTEXITCODE"\n'
                               '& docker build -f bad .\nWrite-Output "rc=$LASTEXITCODE"\n', suffix=".ps1")

    done = docker_stub.run_script(script, [], tmp_path / "bin")

    assert "rc=0" in done.stdout and "rc=1" in done.stdout, done.stdout + done.stderr
    assert docker_stub.read_log(log)[0]["argv"] == ["build", "-f", "x y", "."]
