"""Folders a fresh checkout must already contain."""

import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("folder", ["orchestrator_output", "demo_output"])
def test_compose_output_folders_exist_in_a_fresh_checkout(folder):
    """docker-compose.yml bind-mounts these; a missing source is created root-owned by Docker,
    and the repo-write guard counts a folder that appears during a run as a leftover."""
    tracked = subprocess.run(
        ["git", "ls-files", "--", f"{folder}/.gitkeep"],
        cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout.split()
    assert tracked == [f"{folder}/.gitkeep"]


def test_shell_scripts_are_committed_executable():
    """CI and the docs run them as `./script.sh`; a 100644 script fails with exit 126."""
    staged = subprocess.run(
        ["git", "ls-files", "-s", "--", "*.sh"],
        cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert staged, "the repo has shell scripts"
    not_executable = [line.split("\t")[1] for line in staged if not line.startswith("100755")]
    assert not_executable == []
