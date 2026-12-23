"""tests/docker_stub.py: the logging `docker` stand-in and the script runner the build-script
and installer checks use (no real `docker` is started)."""

import os
import shutil
import subprocess
import sys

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


#: Calls the stub *count* times, tagging each call, from one process among several.
_LAUNCHER = """\
import subprocess, sys
stub, tag, count = sys.argv[1], sys.argv[2], int(sys.argv[3])
for i in range(count):
    done = subprocess.run([stub, "build", "-f", f"docker/{tag}-{i}.Dockerfile", "-t", "mcp-x:latest", "."])
    if done.returncode != 0:
        sys.exit(done.returncode)
"""

_WRITERS, _CALLS_EACH = 12, 25


def test_every_call_of_concurrent_writers_reaches_the_log(tmp_path):
    """The parallel build (PowerShell's `Start-Job`) runs one stub per service against one log
    file, so concurrent calls must all land in it. Windows is where this can fail: its C runtime
    turns an `O_APPEND` write into a seek and a write, so two processes can take the same offset
    and one line overwrites the other. The POSIX append is atomic, and there this passes either
    way."""
    log = docker_stub.write_stub(tmp_path / "bin")
    stub = str(tmp_path / "bin" / ("docker.cmd" if os.name == "nt" else "docker"))
    launcher = tmp_path / "launch.py"
    launcher.write_text(_LAUNCHER, encoding="utf-8")
    tags = [f"writer{i}" for i in range(_WRITERS)]

    running = [subprocess.Popen([sys.executable, str(launcher), stub, tag, str(_CALLS_EACH)]) for tag in tags]
    for process in running:
        assert process.wait(timeout=300) == 0

    expected = sorted(f"docker/{tag}-{i}.Dockerfile" for tag in tags for i in range(_CALLS_EACH))
    logged = sorted(call["argv"][2] for call in docker_stub.read_log(log))
    assert logged == expected, f"{len(logged)} of {len(expected)} calls logged"


@needs_powershell
def test_powershell_finds_the_stub_and_reads_its_exit_code(tmp_path):
    log = docker_stub.write_stub(tmp_path / "bin", fail_on=["bad"])
    script = _script(tmp_path, '& docker build -f "x y" .\nWrite-Output "rc=$LASTEXITCODE"\n'
                               '& docker build -f bad .\nWrite-Output "rc=$LASTEXITCODE"\n', suffix=".ps1")

    done = docker_stub.run_script(script, [], tmp_path / "bin")

    assert "rc=0" in done.stdout and "rc=1" in done.stdout, done.stdout + done.stderr
    assert docker_stub.read_log(log)[0]["argv"] == ["build", "-f", "x y", "."]
