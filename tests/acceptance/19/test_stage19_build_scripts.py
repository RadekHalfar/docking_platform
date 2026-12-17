"""Stage 19, EC8 and EC9: `docker_build.sh` and `docker_build.ps1` with a stubbed `docker`.

Host tier: the host refuses a real `docker` process, so each script runs (from the repository
root, as documented) with `PATH` limited to a logging stub (`harness.stub_docker`,
`harness.run_build_script`); every `docker` call is read back from the stub's log, with the folder
it ran in. Nothing is built.

`.ps1` checks run where PowerShell exists: Windows PowerShell 5.1 on Windows (where `Start-Job`
starts in the user's Documents folder, the case EC9 is about), `pwsh` elsewhere.

    python3 -m pytest tests/acceptance/19/test_stage19_build_scripts.py -p no:cacheprovider
"""

from __future__ import annotations

import shutil

import pytest
from stage19_support import ALL_SERVICES, REPO, builds, same_dir

from tests import harness

pytestmark = pytest.mark.acceptance

needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
needs_powershell = pytest.mark.skipif(shutil.which("powershell") is None and shutil.which("pwsh") is None,
                                      reason="needs PowerShell (Windows PowerShell or pwsh)")


def _run(tmp_path, script, args, fail_on=()):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = harness.stub_docker(bin_dir, fail_on=fail_on)
    done = harness.run_build_script(script, args, bin_dir)
    return done, builds(log), (done.stdout or "") + (done.stderr or "")


# ---------------------------------------------------------------------------
# EC8: docker_build.sh
# ---------------------------------------------------------------------------

@needs_bash
def test_building_ui_alone_builds_base_first(tmp_path):
    """EC8: "`docker_build.sh --service ui` builds `docker/base.Dockerfile` then `Dockerfile.ui`"."""
    done, built, output = _run(tmp_path, "docker_build.sh", ["--service", "ui"])

    assert [b["service"] for b in built] == ["base", "ui"], output
    assert done.returncode == 0, output
    assert "BUILD SUMMARY" in output and "Successful: 2" in output and "Failed: 0" in output, output


@needs_bash
def test_naming_base_and_ui_builds_base_once(tmp_path):
    """EC8: "(base once, also when named)"."""
    done, built, output = _run(tmp_path, "docker_build.sh", ["--service", "base", "--service", "ui"])

    assert [b["service"] for b in built] == ["base", "ui"], output
    assert done.returncode == 0, output


@needs_bash
def test_a_failing_build_prints_the_summary_and_exits_1(tmp_path):
    """EC8: "a failing build prints "BUILD SUMMARY" and "Failed: 1" and exits 1"."""
    done, built, output = _run(tmp_path, "docker_build.sh", ["--service", "ui"], fail_on=["Dockerfile.ui"])

    assert [b["service"] for b in built] == ["base", "ui"], output
    assert done.returncode == 1, output
    assert "BUILD SUMMARY" in output and "Failed: 1" in output, output


@needs_bash
def test_the_tag_reaches_the_image_names_and_the_base_tag(tmp_path):
    """The public interface: "flags unchanged" — `--tag` names the images and the base they
    build FROM."""
    done, built, output = _run(tmp_path, "docker_build.sh", ["--tag", "s19", "--service", "ui"])

    assert done.returncode == 0, output
    base, ui = built
    assert "mcp-docking-base:s19" in base["argv"], base["argv"]
    assert "mcp-docking-ui:s19" in ui["argv"] and "BASE_TAG=s19" in ui["argv"], ui["argv"]


# ---------------------------------------------------------------------------
# EC9: docker_build.ps1 -Parallel
# ---------------------------------------------------------------------------

@needs_powershell
def test_a_parallel_build_that_succeeds_builds_base_first_then_every_service_once(tmp_path):
    """EC9's success side: exit 0, "Failed: 0", base before any service, each image once."""
    done, built, output = _run(tmp_path, "docker_build.ps1", ["-Parallel"])

    assert done.returncode == 0, output
    assert "BUILD SUMMARY" in output and "Failed: 0" in output, output
    assert built and built[0]["service"] == "base", [b["service"] for b in built]
    assert sorted(b["service"] for b in built) == sorted(ALL_SERVICES), [b["service"] for b in built]


@needs_powershell
def test_a_parallel_build_with_one_failed_service_exits_1_and_counts_it(tmp_path):
    """EC9: "`docker_build.ps1 -Parallel` exits 1 and reports "Failed: 1" when one service build
    fails"."""
    done, built, output = _run(tmp_path, "docker_build.ps1", ["-Parallel"], fail_on=["Dockerfile.ui"])

    assert "ui" in [b["service"] for b in built], output
    assert done.returncode == 1, output
    assert "BUILD SUMMARY" in output and "Failed: 1" in output, output


@needs_powershell
def test_a_parallel_build_whose_base_fails_starts_no_service_build(tmp_path):
    """EC9: "starts no service build when base fails"."""
    done, built, output = _run(tmp_path, "docker_build.ps1", ["-Parallel"], fail_on=["docker/base.Dockerfile"])

    assert [b["service"] for b in built] == ["base"], output
    assert done.returncode == 1, output
    assert "BUILD SUMMARY" in output, output


@needs_powershell
def test_parallel_jobs_build_from_the_scripts_folder(tmp_path):
    """EC9: "… and builds from the script's folder" (Windows PowerShell's `Start-Job` would start in
    the user's Documents folder)."""
    done, built, output = _run(tmp_path, "docker_build.ps1", ["-Parallel"])

    assert len(built) == len(ALL_SERVICES), output
    wrong = [(b["service"], b["cwd"]) for b in built if not same_dir(b["cwd"], REPO)]
    assert wrong == [], wrong


@needs_powershell
def test_the_sequential_ps1_build_of_ui_alone_builds_base_first(tmp_path):
    """Kept behaviour ("`docker_build.ps1` puts `base` first when it is missing")."""
    done, built, output = _run(tmp_path, "docker_build.ps1", ["-Services", "ui"])

    assert [b["service"] for b in built] == ["base", "ui"], output
    assert done.returncode == 0, output
