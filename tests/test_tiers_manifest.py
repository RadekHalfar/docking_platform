"""`tools/tiers.py`: the manifest of the image test tiers, and the `docker run` it composes.

The acceptance checks (tests/acceptance/25) pin the manifest against CI, CLAUDE.md and the
deployment page; these pin how one command is built and what the CLI answers, so a changed mount,
argument or exit code is a failing test.

    python3 -m pytest tests/test_tiers_manifest.py -p no:cacheprovider
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from tools import tiers

REPO = Path(__file__).resolve().parent.parent


def _cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(REPO / "tools" / "tiers.py"), *args], cwd=REPO,
                          capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)


def test_every_tier_is_keyed_by_its_own_name():
    assert [name for name, tier in tiers.TIERS.items() if tier.name != name] == []


def test_the_command_mounts_the_repository_read_only_and_runs_pytest_in_it():
    argv = tiers.command("chemistry", "probe")

    assert argv[:2] == ["docker", "run"]
    assert "--rm" in argv
    assert f"{REPO.as_posix()}:/workspace:ro" in argv
    assert argv[argv.index("-w") + 1] == "/workspace"
    assert "PYTHONPATH=/workspace" in argv
    image = argv.index("mcp-ligand-preparer-test:probe")
    assert argv[image + 1:image + 4] == ["python", "-m", "pytest"]


def test_a_tier_that_needs_an_environment_variable_gets_it_before_the_image():
    argv = tiers.command("real-dock", "probe")

    assert "MOLDINA_PATH=/workspace/Moldina/moldina" in argv
    assert argv.index("MOLDINA_PATH=/workspace/Moldina/moldina") < argv.index("mcp-ligand-preparer-test:probe")


def test_the_gui_tier_runs_its_own_ini_but_still_loads_the_repository_root_conftest():
    """`-c ui_nice/pytest.ini` moves pytest's rootdir into ui_nice/, which cuts the root
    conftest.py — and with it the playbook spec gate — out of the run (issue r12-05)."""
    gui = tiers.TIERS["gui"]

    assert "ui_nice/pytest.ini" in gui.pytest_args
    assert gui.pytest_args[gui.pytest_args.index("--confcutdir") + 1] == "/workspace"


def test_an_unknown_tier_is_refused_by_name_and_names_the_tiers():
    for argv in (("files", "nope"), ("command", "nope", "--tag", "t")):
        done = _cli(*argv)

        assert done.returncode == 2, done.stdout + done.stderr
        assert "nope" in done.stderr and "chemistry" in done.stderr, done.stderr


def test_the_cli_prints_one_file_per_line_and_the_command_as_one_line():
    files = _cli("files", "receptor")
    command = _cli("command", "receptor", "--tag", "probe")

    assert files.stdout.splitlines() == list(tiers.TIERS["receptor"].files)
    assert command.stdout.splitlines() == [" ".join(tiers.command("receptor", "probe"))]


def test_the_cli_prints_the_tiers_image_with_and_without_a_tag():
    assert _cli("image", "gui").stdout.strip() == "mcp-docking-ui-test"
    assert _cli("image", "gui", "--tag", "probe").stdout.strip() == "mcp-docking-ui-test:probe"


@pytest.mark.parametrize("tier", list(tiers.TIERS))
def test_the_command_ends_with_the_tiers_files(tier):
    argv = tiers.command(tier, "probe")

    assert argv[-len(tiers.TIERS[tier].files):] == list(tiers.TIERS[tier].files)


def test_the_image_is_named_with_its_tag_only_when_one_is_given():
    assert tiers.image("gui") == "mcp-docking-ui-test"
    assert tiers.image("gui", "probe") == "mcp-docking-ui-test:probe"


def test_each_environment_variable_is_passed_with_its_own_flag():
    argv = tiers.command("real-dock", "probe")

    assert argv[:2] == ["docker", "run"]
    assert argv[argv.index("MOLDINA_PATH=/workspace/Moldina/moldina") - 1] == "-e"
