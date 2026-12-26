"""`tools/mutation.py`: which image a mutation run uses, and which tests it runs there.

`tools/mutate.sh` asks for the plan on the host (one call), then applies it to `pyproject.toml`
inside the container. Both halves are pure here: no docker, no mutmut.

    python3 -m pytest tests/test_mutation_plan.py -p no:cacheprovider
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tools import mutation, tiers

REPO = Path(__file__).resolve().parent.parent

PYPROJECT = """\
[tool.mutmut]
paths_to_mutate = ["common/http_retry.py"]
tests_dir = ["tests/"]
also_copy = ["common", "services"]
pytest_add_cli_args = ["-p", "no:cacheprovider", "--ignore=tests/acceptance",
                       "--ignore=tests/test_repo_layout.py"]

[tool.ruff]
line-length = 110
"""


PYPROJECT_WITH_COPY = PYPROJECT.replace('also_copy = ["common", "services"]',
                                       'also_copy = ["common",\n             "services"]')


def _applied(plan: dict, *paths: str) -> dict:
    """The `[tool.mutmut]` keys of PYPROJECT after *plan* is applied, as Python values."""
    import tomllib

    text = mutation.apply(plan, list(paths), PYPROJECT)
    return tomllib.loads(text)["tool"]["mutmut"]


# --- the plan ---------------------------------------------------------------

def test_with_no_option_the_plan_is_the_base_test_image_and_changes_no_test_selection():
    plan = mutation.plan(tag="probe")

    assert plan["image"] == "mcp-docking-base-test:probe"
    assert plan["tests_dir"] is None and plan["pytest_add_cli_args"] is None


@pytest.mark.parametrize("tier", ["gui", "chemistry", "receptor"])
def test_a_tier_runs_that_tiers_tests_in_that_tiers_image(tier):
    plan = mutation.plan(tag="probe", tier=tier)

    assert plan["image"] == f"{tiers.TIERS[tier].image}:probe"
    assert plan["tests_dir"] == list(tiers.TIERS[tier].files)


def test_a_tier_drops_the_arguments_that_belong_to_a_run_of_the_working_tree():
    """`--fail-on-skip` would fail mutmut's baseline on a test the image skips, and
    `--confcutdir /workspace` points at the mount, not at the copy the mutants are built in."""
    plan = mutation.plan(tag="probe", tier="gui")

    args = plan["pytest_add_cli_args"]
    assert "--fail-on-skip" not in args
    assert "--confcutdir" not in args and "/workspace" not in args
    assert args[args.index("-c") + 1] == "ui_nice/pytest.ini"
    assert "-p" in args and "no:cacheprovider" in args


@pytest.fixture
def repo(tmp_path):
    """A repository of its own: the plan reads `pyproject.toml` and the spec folders, and the
    real ones change under a mutation run, which rewrites its copy's `pyproject.toml`."""
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    for folder in ("tests/acceptance/1", "tests/acceptance/3", "tests/acceptance/14",
                   "tests/characterization/3", "tests/contract/14"):
        (tmp_path / folder).mkdir(parents=True)
    return tmp_path


def test_acceptance_ids_add_their_spec_folders_and_leave_the_other_stages_out(repo):
    plan = mutation.plan(tag="probe", acceptance=["3", "14"], repo=repo)

    assert plan["image"] == "mcp-docking-base-test:probe"
    assert "tests/acceptance/3" in plan["tests_dir"] and "tests/characterization/3" in plan["tests_dir"]
    assert "tests/acceptance/14" in plan["tests_dir"] and "tests/contract/14" in plan["tests_dir"]
    assert "tests/" in plan["tests_dir"]
    ignored = {a.split("=", 1)[1] for a in plan["pytest_add_cli_args"] if a.startswith("--ignore=")}
    assert "tests/acceptance" not in ignored, "the blanket ignore would hide the folders just asked for"
    assert "tests/acceptance/1" in ignored and "tests/acceptance/3" not in ignored


def test_a_stage_without_that_spec_folder_contributes_only_the_folders_it_has(repo):
    plan = mutation.plan(tag="probe", acceptance=["3"], repo=repo)

    assert "tests/contract/3" not in plan["tests_dir"]


def test_an_unknown_stage_id_is_refused_by_name(repo):
    with pytest.raises(KeyError, match="nope"):
        mutation.plan(tag="probe", acceptance=["nope"], repo=repo)


def test_a_tier_and_an_acceptance_id_run_both_sets_in_the_tiers_image(repo):
    plan = mutation.plan(tag="probe", tier="chemistry", acceptance=["3"], repo=repo)

    assert plan["image"] == f"{tiers.TIERS['chemistry'].image}:probe"
    assert "tests/acceptance/3" in plan["tests_dir"]
    assert tiers.TIERS["chemistry"].files[0] in plan["tests_dir"]


def test_a_run_over_spec_tests_copies_the_whole_repository_and_a_plain_run_does_not(repo):
    """Spec tests read the docs, GLOSSARY and the playbook's files, which mutmut copies only
    when `also_copy` names them."""
    assert mutation.plan(tag="probe", acceptance=["3"], repo=repo)["also_copy_all"] is True
    assert mutation.plan(tag="probe", tier="chemistry", acceptance=["3"], repo=repo)["also_copy_all"] is True
    assert mutation.plan(tag="probe", repo=repo)["also_copy_all"] is False
    assert mutation.plan(tag="probe", tier="chemistry", repo=repo)["also_copy_all"] is False


# --- applying it -------------------------------------------------------------

def test_applying_a_plan_writes_the_files_to_mutate():
    mutmut = _applied(mutation.plan(tag="probe"), "common/http_retry.py", "tools/ratchet.py")

    assert mutmut["paths_to_mutate"] == ["common/http_retry.py", "tools/ratchet.py"]
    assert mutmut["tests_dir"] == ["tests/"]
    assert "--ignore=tests/acceptance" in mutmut["pytest_add_cli_args"]
    assert mutmut["also_copy"] == ["common", "services"]


def test_applying_a_tier_plan_replaces_the_test_selection():
    plan = mutation.plan(tag="probe", tier="receptor")

    mutmut = _applied(plan, "services/protein_preparer/__init__.py")

    assert mutmut["tests_dir"] == list(tiers.TIERS["receptor"].files)
    assert mutmut["pytest_add_cli_args"] == plan["pytest_add_cli_args"]
    assert mutmut["paths_to_mutate"] == ["services/protein_preparer/__init__.py"]


def test_a_plan_that_copies_everything_names_every_top_level_entry_but_the_tests_and_mutmuts_folder():
    plan = {"tests_dir": None, "pytest_add_cli_args": None, "also_copy_all": True}
    listing = ["GLOSSARY.md", "tests", "mutants", ".git", ".playbook", "conftest.py", "common"]

    text = mutation.apply(plan, ["common/http_retry.py"], PYPROJECT_WITH_COPY, listing)

    import tomllib
    assert tomllib.loads(text)["tool"]["mutmut"]["also_copy"] == [
        ".git", ".playbook", "GLOSSARY.md", "common", "conftest.py"]


def test_a_plan_that_does_not_copy_everything_keeps_the_files_also_copy():
    plan = {"tests_dir": None, "pytest_add_cli_args": None, "also_copy_all": False}

    text = mutation.apply(plan, ["common/http_retry.py"], PYPROJECT_WITH_COPY, ["GLOSSARY.md"])

    import tomllib
    assert tomllib.loads(text)["tool"]["mutmut"]["also_copy"] == ["common",
                                                                 "services"]


def test_applying_a_plan_leaves_the_rest_of_the_file_alone():
    text = mutation.apply(mutation.plan(tag="probe", tier="gui"), ["ui_nice/app.py"], PYPROJECT)

    assert "[tool.ruff]\nline-length = 110" in text


# --- the CLI -----------------------------------------------------------------

def _cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(REPO / "tools" / "mutation.py"), *args], cwd=REPO,
                          capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)


def test_the_plan_verb_prints_the_image_first_and_the_plan_as_json():
    done = _cli("plan", "--tag", "probe", "--tier", "chemistry", "--acceptance", "3")

    assert done.returncode == 0, done.stdout + done.stderr
    image, plan = done.stdout.splitlines()
    assert image == f"{tiers.TIERS['chemistry'].image}:probe"
    assert json.loads(plan) == mutation.plan(tag="probe", tier="chemistry", acceptance=["3"])


def test_the_apply_verb_rewrites_the_pyproject_in_the_current_folder(tmp_path):
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    plan = json.dumps(mutation.plan(tag="probe", tier="receptor"))

    done = subprocess.run([sys.executable, str(REPO / "tools" / "mutation.py"), "apply", plan,
                           "services/protein_preparer/__init__.py"],
                          cwd=tmp_path, capture_output=True, text=True, timeout=120, check=False)

    assert done.returncode == 0, done.stdout + done.stderr
    written = (tmp_path / "pyproject.toml").read_text(encoding="utf-8")
    assert '"services/protein_preparer/__init__.py"' in written
    assert "tests/characterization/2" in written


def test_an_unknown_tier_is_refused_by_the_cli():
    done = _cli("plan", "--tag", "probe", "--tier", "nope")

    assert done.returncode == 2, done.stdout + done.stderr
    assert "nope" in done.stderr and "chemistry" in done.stderr


# --- defaults, refusals and the arguments a tier keeps -------------------------------------------

def test_the_tag_defaults_to_latest():
    assert mutation.plan()["image"] == "mcp-docking-base-test:latest"


def test_an_unknown_tier_is_refused_with_the_tiers_there_are():
    with pytest.raises(KeyError, match="unknown tier 'nope'; the tiers are: gui, chemistry"):
        mutation.plan(tier="nope")


def test_an_unknown_stage_names_where_it_was_looked_for():
    with pytest.raises(KeyError, match="looked in tests/acceptance, tests/characterization, tests/contract"):
        mutation.plan(acceptance=["nope"])


def test_a_pyproject_without_the_list_is_refused_by_its_name():
    with pytest.raises(KeyError, match="no \\[tool.mutmut\\] tests_dir list"):
        mutation.apply({"tests_dir": ["tests/"]}, ["a.py"], "[tool.mutmut]\npaths_to_mutate = []\n")


def test_a_setting_left_out_does_not_stop_the_ones_after_it():
    mutmut = _applied({"tests_dir": None, "pytest_add_cli_args": ["-x"]}, "a.py")

    assert mutmut["pytest_add_cli_args"] == ["-x"]
    assert mutmut["tests_dir"] == ["tests/"]


@pytest.mark.parametrize("given, kept", [
    (("--confcutdir", "/workspace", "-x", "--fail-on-skip"), ["-x", "-p", "no:cacheprovider"]),
    (("-m", "image"), ["-m", "image", "-p", "no:cacheprovider"]),
    (("-p", "no:cacheprovider", "-c", "a.ini"), ["-p", "no:cacheprovider", "-c", "a.ini"]),
])
def test_a_tier_keeps_its_own_arguments_and_always_skips_the_cache(given, kept):
    assert mutation._tier_args(given) == kept

# --- a real run (-m docker) -------------------------------------------------

@pytest.mark.docker
def test_a_run_over_a_stages_spec_tests_gives_them_the_repositorys_git_history():
    """Stage 3's spec tests ask git about the repository (`git ls-files --eol`). The copy
    mutmut works in has to be one git can read, or the run stops before any mutant does."""
    bash = shutil.which("bash")
    assert bash, "bash is needed to run tools/mutate.sh"
    tag = os.environ.get("DOCKING_IMAGE_TAG", "latest")
    run = subprocess.run([bash, "tools/mutate.sh", "--tag", tag, "--acceptance", "3", "common/http_retry.py"],
                         cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace",
                         timeout=3600, check=False)
    assert run.returncode == 0, run.stdout[-4000:] + run.stderr[-2000:]
    assert "not a git repository" not in run.stdout + run.stderr
    assert re.search(r"^\s*\d+ killed\s*$", run.stdout, re.MULTILINE), run.stdout[-4000:]
