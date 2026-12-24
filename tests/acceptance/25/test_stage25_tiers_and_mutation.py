"""Stage 25, EC6 (the tier manifest), EC7's command line (mutation over the tiers) and EC8's host
part (one import style for `tools/`, `build_status_page.py --help`).

Host tier. `tools/tiers.py` is read through `tools.tiers` (its public interface: `TIERS`, `Tier`,
`command(tier, tag)`, and the CLI `files <tier>` / `command <tier> --tag T`). `tools/mutate.sh`
runs for real with a logging `docker` stub as the only `docker` on PATH (`harness.stub_docker`,
`harness.run_build_script`); its one `docker run` is read back from the stub's log. File sets are
compared with globs expanded against the repository, so `tests/test_nicegui_*.py` and the files it
matches are the same set.

    python3 -m pytest tests/acceptance/25/test_stage25_tiers_and_mutation.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest
from stage25_support import (
    BASE_TEST_IMAGE,
    MUTATION_TIERS,
    REPO,
    TIER_BULLETS,
    TIER_IMAGES,
    TIER_JOBS,
    docker_calls,
    expanded,
    job_runs,
    output_of,
    path_tokens,
    read,
    string_constants,
    tool,
    without_excludes,
    workflow_jobs,
)

pytestmark = pytest.mark.acceptance

PROBE_TAG = "t25probe"


def _tiers():
    return tool("tiers")


def _files(tier: str) -> set[str]:
    return expanded(_tiers().TIERS[tier].files)


# ---------------------------------------------------------------------------
# EC6: the manifest
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("tier", list(TIER_IMAGES))
def test_the_manifest_holds_each_image_tier_with_its_image_arguments_and_files(tier):
    """EC6: "`tools/tiers.py` holds, for each image tier (`gui`, `chemistry`, `receptor`,
    `real-dock`), its test image, its pytest arguments and its file list" — the image named
    without a tag, as CLAUDE.md's tier bullets name it."""
    entry = _tiers().TIERS[tier]

    assert entry.name == tier
    assert entry.image == TIER_IMAGES[tier], entry.image
    assert ":" not in entry.image
    assert isinstance(entry.pytest_args, tuple) and all(isinstance(a, str) for a in entry.pytest_args)
    assert isinstance(entry.files, tuple) and entry.files, entry.files
    missing = sorted(f for f in _files(tier) if not (REPO / f).exists())
    assert missing == [], f"{tier} lists files that do not exist: {missing}"


def _ci_pytest_run(job_id: str) -> str:
    runs = [run for run in job_runs(workflow_jobs("tests.yml")[job_id]) if "docker run" in run and "pytest" in run]
    assert len(runs) == 1, f"{job_id}: expected one `docker run ... pytest` step, found {len(runs)}"
    return runs[0]


@pytest.mark.parametrize("tier", list(TIER_JOBS))
def test_the_ci_job_runs_the_manifests_file_set_in_the_manifests_image(tier):
    """EC6: "A host-tier check fails when CI `tests.yml`'s job ... lists a different file set for
    a tier"; CI keeps literal paths (the run step names the files itself)."""
    run = _ci_pytest_run(TIER_JOBS[tier])

    assert expanded(path_tokens(run)) == _files(tier), (TIER_JOBS[tier], sorted(path_tokens(run)))
    assert re.search(rf"\b{re.escape(TIER_IMAGES[tier])}:", run), run


def _claude_bullet(tier: str) -> str:
    lines = [line for line in read("CLAUDE.md").splitlines() if line.startswith(f"- {TIER_BULLETS[tier]}")]
    assert len(lines) == 1, f"CLAUDE.md has {len(lines)} `- {TIER_BULLETS[tier]}` bullets"
    return lines[0]


@pytest.mark.parametrize("tier", list(TIER_BULLETS))
def test_claude_mds_tier_bullet_lists_the_manifests_file_set(tier):
    """EC6: "... CLAUDE.md's tier bullet ... lists a different file set" fails."""
    bullet = _claude_bullet(tier)

    assert expanded(path_tokens(bullet)) == _files(tier), (tier, sorted(path_tokens(bullet)))


def _deployment_commands() -> list[str]:
    """Every `docker run ... mcp-*-test ... pytest` command in docs/DOCKER_DEPLOYMENT.md (code
    blocks with `\\` continuations joined, and inline commands)."""
    text = re.sub(r"\\\r?\n", " ", read("docs/DOCKER_DEPLOYMENT.md"))
    commands = []
    for line in text.splitlines():
        for match in re.finditer(r"docker run\b[^`]*", line):
            command = match.group(0)
            if "pytest" in command and re.search(r"mcp-[a-z-]+-test", command):
                commands.append(command)
    return commands


def test_docker_deployment_lists_only_manifest_file_sets():
    """EC6: "... or `docs/DOCKER_DEPLOYMENT.md` lists a different file set for a tier" fails: each
    image-tier command there runs exactly the file set of a tier whose image it names."""
    commands = _deployment_commands()
    assert commands, "docs/DOCKER_DEPLOYMENT.md shows no image-tier command"
    tiers = _tiers().TIERS
    for command in commands:
        image = re.search(r"(mcp-[a-z-]+-test)", command).group(1)
        candidates = {name: expanded(t.files) for name, t in tiers.items() if t.image == image}
        assert candidates, f"no tier runs in {image}: {command}"
        assert expanded(path_tokens(command)) in candidates.values(), (
            f"{command}\nlists {sorted(expanded(path_tokens(command)))}, which is no tier's file set in {image}")


@pytest.mark.parametrize("tier", list(TIER_IMAGES))
def test_command_is_the_docker_run_of_the_tiers_image_arguments_and_files(tier):
    """Public interface: "`command(tier, tag) -> list[str]`, the `docker run` argv" (*tier* is the
    tier's name, a key of `TIERS`)."""
    tiers = _tiers()
    entry = tiers.TIERS[tier]

    argv = tiers.command(tier, PROBE_TAG)

    assert isinstance(argv, list) and all(isinstance(a, str) for a in argv), argv
    assert argv[:2] == ["docker", "run"], argv
    assert f"{entry.image}:{PROBE_TAG}" in argv, argv
    after_image = argv[argv.index(f"{entry.image}:{PROBE_TAG}") + 1:]
    assert any("pytest" in a for a in after_image), argv
    for arg in (*entry.pytest_args, *entry.files):
        assert arg in after_image, f"{arg!r} is not passed to pytest: {argv}"


def _tiers_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(REPO / "tools" / "tiers.py"), *args], cwd=REPO,
                          capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)


@pytest.mark.parametrize("tier", list(TIER_IMAGES))
def test_the_cli_prints_the_tiers_files_and_command(tier):
    """Public interface: `python3 tools/tiers.py files <tier>` and `python3 tools/tiers.py
    command <tier> --tag T`."""
    files = _tiers_cli("files", tier)
    command = _tiers_cli("command", tier, "--tag", PROBE_TAG)

    assert files.returncode == 0, output_of(files)
    assert expanded(files.stdout.split()) == _files(tier), files.stdout
    assert command.returncode == 0, output_of(command)
    assert f"{TIER_IMAGES[tier]}:{PROBE_TAG}" in command.stdout, command.stdout


# ---------------------------------------------------------------------------
# EC7: tools/mutate.sh --tier / --acceptance (command line, stubbed docker)
# ---------------------------------------------------------------------------

def _mutate(tmp_path, *args: str):
    from tests import harness

    bin_dir = tmp_path / "bin"
    log = harness.stub_docker(bin_dir)
    done = harness.run_build_script("tools/mutate.sh", ["--tag", PROBE_TAG, *args], bin_dir)
    runs = [call["argv"] for call in docker_calls(log) if call["argv"][:1] == ["run"]]
    return done, runs


def _the_one_run(done, runs) -> list[str]:
    assert done.returncode == 0, output_of(done)
    assert len(runs) == 1, f"expected exactly one `docker run`, got {len(runs)}: {runs}"
    return runs[0]


def _images(argv: list[str]) -> set[str]:
    return set(re.findall(r"\b(mcp-[a-z-]+-test):", " ".join(argv)))


@pytest.mark.parametrize("tier", MUTATION_TIERS)
def test_mutate_with_a_tier_runs_once_in_that_tiers_image_with_its_test_files(tmp_path, tier):
    """EC7: "`tools/mutate.sh --tag T --tier chemistry <file>` runs mutmut in
    `mcp-ligand-preparer-test:T` with that tier's test files. `--tier receptor` and `--tier gui`
    work the same way, each in its own image"; public interface: exactly one `docker run`, the
    `.env` and `ui_settings` excludes kept."""
    done, runs = _mutate(tmp_path, "--tier", tier, "services/ligand_preparer/chemistry.py")

    argv = _the_one_run(done, runs)
    assert f"{TIER_IMAGES[tier]}:{PROBE_TAG}" in argv, argv
    assert _images(argv) == {TIER_IMAGES[tier]}, _images(argv)
    named = without_excludes(argv)
    missing = [f for f in _tiers().TIERS[tier].files
               if f.rstrip("/") not in named and not all(e in named for e in expanded([f]))]
    assert missing == [], f"the run does not name the tier's test files {missing}"
    joined = " ".join(argv)
    assert re.search(r"--exclude[= ]\S*\.env\b", joined) and re.search(r"--exclude[= ]\S*ui_settings", joined), joined


def test_mutate_with_acceptance_adds_that_stages_spec_folders(tmp_path):
    """EC7: "`--acceptance <id>` adds that stage's spec folders (acceptance, characterization,
    contract)" — stage 3 has an acceptance and a characterization folder, stage 14 an acceptance
    and a contract folder; repeated, both stages' folders are named (not as excludes)."""
    done, runs = _mutate(tmp_path, "--acceptance", "3", "--acceptance", "14", "common/http_retry.py")

    argv = _the_one_run(done, runs)
    named = without_excludes(argv)
    for folder in ("tests/acceptance/3", "tests/characterization/3", "tests/acceptance/14", "tests/contract/14"):
        assert (REPO / folder).is_dir(), folder
        assert re.search(rf"{re.escape(folder)}(?![\w])", named), f"{folder} is not named: {named}"
    assert _images(argv) == {BASE_TEST_IMAGE}, _images(argv)


def test_mutate_with_no_option_keeps_the_base_test_image(tmp_path):
    """EC7: "With neither option, the command and image stay what Stage 18's frozen check pins:
    `mcp-docking-base-test:T`"."""
    done, runs = _mutate(tmp_path, "common/http_retry.py")

    argv = _the_one_run(done, runs)
    assert f"{BASE_TEST_IMAGE}:{PROBE_TAG}" in argv, argv
    assert _images(argv) == {BASE_TEST_IMAGE}, _images(argv)


# ---------------------------------------------------------------------------
# EC8: one import style for tools/
# ---------------------------------------------------------------------------

PACKAGE_MODULES = ("ratchet", "ci_guard", "build_status_page", "stack_harness", "redocking", "tiers")


def test_tools_is_a_regular_package():
    """EC8: "`tools/` is a regular package" (not a namespace package: it has its own module file)."""
    import tools

    assert getattr(tools, "__file__", None), "tools is a namespace package"
    assert [Path(p).resolve() for p in tools.__path__] == [(REPO / "tools").resolve()], tools.__path__


@pytest.mark.parametrize("name", PACKAGE_MODULES)
def test_each_tool_imports_as_tools_dot_name(name):
    """Public interface: "`import tools.ratchet`, `tools.ci_guard`, `tools.build_status_page`,
    `tools.stack_harness`, `tools.redocking`, `tools.tiers`" — each in a fresh interpreter started
    in the repository."""
    done = subprocess.run([sys.executable, "-c", f"import tools.{name} as m; print(m.__name__)"], cwd=REPO,
                          capture_output=True, text=True, timeout=120, check=False)

    assert done.returncode == 0, output_of(done)
    assert done.stdout.strip() == f"tools.{name}", done.stdout


def _loads_a_tool_by_path(tree: ast.AST) -> bool:
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and (
        (isinstance(n.func, ast.Attribute) and n.func.attr in ("spec_from_file_location", "SourceFileLoader"))
        or (isinstance(n.func, ast.Name) and n.func.id in ("spec_from_file_location", "SourceFileLoader")))]
    if not calls:
        return False
    return any(s == "tools" or re.search(r"(^|[/\\])tools[/\\]\w+\.py$", s) for s in string_constants(tree))


def test_no_test_loads_a_tool_by_file_path():
    """EC8: "every test imports its modules as `tools.<name>`" and "Frozen spec helpers that load a
    tool by path are rewired": no module under `tests/` builds a module spec from a file and names
    a `tools/` file (`spec_from_file_location(..., REPO / "tools" / ...)`)."""
    offenders = []
    for path in sorted((REPO / "tests").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if _loads_a_tool_by_path(tree):
            offenders.append(path.relative_to(REPO).as_posix())

    assert offenders == [], "load a tools/ module by path:\n" + "\n".join(offenders)


def _status_state() -> dict[str, tuple[int, int]]:
    folder = REPO / "docs" / "status"
    return {p.relative_to(folder).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in folder.rglob("*") if p.is_file()}


def test_build_status_page_help_prints_usage_and_writes_nothing():
    """EC8: "`tools/build_status_page.py --help` prints usage and writes nothing" (issue
    stage19b-02: today `--help` is ignored and the page is rebuilt)."""
    before = _status_state()

    done = subprocess.run([sys.executable, str(REPO / "tools" / "build_status_page.py"), "--help"], cwd=REPO,
                          capture_output=True, text=True, timeout=120, check=False)

    assert done.returncode == 0, output_of(done)
    assert re.search(r"usage", done.stdout, re.IGNORECASE), done.stdout
    assert _status_state() == before, "docs/status/ changed"
