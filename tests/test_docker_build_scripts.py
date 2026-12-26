"""docker_build.sh and docker_build.ps1 agree: the base is built first whatever order the services
are named in, an unknown service is refused before anything is built, and every build runs in the
repository root wherever the script is started from. Driven through the docker stub (no Docker)."""
import os
import shutil
from pathlib import Path

import pytest

from tests import docker_stub

_HAS_POWERSHELL = os.name == "nt" or shutil.which("pwsh") is not None
needs_powershell = pytest.mark.skipif(not _HAS_POWERSHELL, reason="needs PowerShell")


def _images(log):
    """The image each `docker build` call tagged, in call order."""
    images = []
    for entry in docker_stub.read_log(log):
        argv = entry["argv"]
        if argv and argv[0] == "build":
            images.append(argv[argv.index("-t") + 1])
    return images


def _same_dir(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def test_sh_builds_from_the_repository_root_when_started_elsewhere(tmp_path):
    log = docker_stub.write_stub(tmp_path / "bin")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    done = docker_stub.run_script("docker_build.sh", ["--service", "base"], tmp_path / "bin",
                                  timeout=120, cwd=elsewhere)

    assert done.returncode == 0, done.stdout + done.stderr
    entries = docker_stub.read_log(log)
    assert entries, done.stdout
    assert all(_same_dir(e["cwd"], docker_stub.REPO) for e in entries), [e["cwd"] for e in entries]


def test_sh_refuses_an_unknown_service_before_building_anything(tmp_path):
    log = docker_stub.write_stub(tmp_path / "bin")

    done = docker_stub.run_script("docker_build.sh", ["--service", "uii"], tmp_path / "bin", timeout=120)

    assert done.returncode == 1, done.stdout + done.stderr
    assert "Unknown service: uii" in done.stdout
    assert docker_stub.read_log(log) == []


@needs_powershell
def test_ps1_builds_the_base_first_when_it_is_named_after_a_service(tmp_path):
    log = docker_stub.write_stub(tmp_path / "bin")

    done = docker_stub.run_script("docker_build.ps1", ["-Services", "ui,base", "-Tag", "t1"], tmp_path / "bin",
                                  timeout=180)

    assert done.returncode == 0, done.stdout + done.stderr
    assert _images(log) == ["mcp-docking-base:t1", "mcp-docking-ui:t1"]


@needs_powershell
def test_ps1_takes_a_comma_separated_list_through_file(tmp_path):
    """`powershell -File docker_build.ps1 -Services a,b` hands the script one string "a,b"."""
    log = docker_stub.write_stub(tmp_path / "bin")

    done = docker_stub.run_script("docker_build.ps1", ["-Services", "base,rcsb-downloader", "-Tag", "t1"],
                                  tmp_path / "bin", timeout=180)

    assert done.returncode == 0, done.stdout + done.stderr
    assert _images(log) == ["mcp-docking-base:t1", "mcp-rcsb-downloader:t1"]


@needs_powershell
def test_ps1_refuses_an_unknown_service_before_building_anything(tmp_path):
    log = docker_stub.write_stub(tmp_path / "bin")

    done = docker_stub.run_script("docker_build.ps1", ["-Services", "uii"], tmp_path / "bin", timeout=180)

    assert done.returncode == 1, done.stdout + done.stderr
    assert docker_stub.read_log(log) == []


def test_the_stub_runs_a_script_from_the_folder_it_is_given(tmp_path):
    folder = tmp_path / "here"
    folder.mkdir()
    script = tmp_path / "pwd.sh"
    script.write_text('pwd -P\n', encoding="utf-8", newline="\n")

    done = docker_stub.run_script(str(script), [], tmp_path / "bin", timeout=60, cwd=folder)

    assert done.returncode == 0, done.stderr
    assert Path(done.stdout.strip()).name == "here"


def test_mutate_sh_leaves_every_secret_file_out_of_its_copy(tmp_path):
    """The mutation container has a network and runs the whole suite: the secret, the LLM key and
    the GUI's remembered key must not be in the tree it copies."""
    log = docker_stub.write_stub(tmp_path / "bin")

    docker_stub.run_script("tools/mutate.sh", ["--tag", "probe", "common/http_retry.py"], tmp_path / "bin",
                           timeout=120)

    [entry] = [e for e in docker_stub.read_log(log) if e["argv"][:1] == ["run"]]
    script = next(a for a in entry["argv"] if "tar -C /src" in a)
    for excluded in ("--exclude='./.env*'", "--exclude=./ui_settings ", "--exclude='*.pem'",
                     "--exclude='*.key'", "--exclude=./.claude/settings.local.json"):
        assert excluded in script, script
    assert "cp /src/.env.example" in script, "the tracked example is the one .env file copied"
    for scrub in ("--unset-all http.extraheader", "--remove-section credential", "git remote remove"):
        assert scrub in script, f"a credential in the copied .git/config is not removed: {scrub}"
