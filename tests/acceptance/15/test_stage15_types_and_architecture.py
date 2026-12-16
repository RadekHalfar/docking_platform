"""Stage 15: types are blocking (EC6) and the architecture contracts hold (EC7).

Host tier: the configuration files EC6 names (`pyproject.toml`, `.pre-commit-config.yaml`,
`.github/workflows/ci.yml`), `.importlinter`, and `call_tool`'s annotation. Docker tier (opt-in):
mypy and `lint-imports` themselves, each in a throwaway `python:3.12-slim` container over a
read-only mount of the repository (neither tool is installed on the host; the container installs
them from PyPI):

    python3 -m pytest tests/acceptance/15/test_stage15_types_and_architecture.py -m docker -p no:cacheprovider
"""

from __future__ import annotations

import configparser
import re
import subprocess
import tomllib
import typing
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[3]
PACKAGES = ("common", "services/llm_orchestrator")
#: `.importlinter`'s `ignore_imports` lines when the stage was planned (2026-12-16); may only shrink.
IMPORTLINTER_EXCEPTIONS_AT_PLANNING = 3


def _ci_jobs() -> dict:
    workflow = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    return workflow.get("jobs") or {}


# ---------------------------------------------------------------------------
# EC6: types
# ---------------------------------------------------------------------------

def test_the_mypy_baseline_is_zero():
    """EC6: "`[tool.stage-baselines] mypy_errors` is 0"."""
    config = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))

    assert config["tool"]["stage-baselines"]["mypy_errors"] == 0


def test_pre_commit_runs_mypy_over_the_two_packages():
    """EC6: "`.pre-commit-config.yaml` runs mypy over those two packages" — a mypy hook that either
    names both packages, or matches files in both, or runs once over `[tool.mypy] files` (which
    Stage 1 pins to the two packages)."""
    config = yaml.safe_load((REPO / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    hooks = [hook for repo in config["repos"] for hook in repo.get("hooks", [])
             if "mypy" in str(hook.get("id", "")) or "mypy" in str(hook.get("entry", ""))]
    assert hooks, "no mypy hook in .pre-commit-config.yaml"

    def covers(hook) -> bool:
        command = " ".join([str(hook.get("entry", "")), *map(str, hook.get("args", []))])
        assert not re.search(r"\|\|\s*(true|exit 0)", command), command
        named = all(package in command for package in PACKAGES)
        files = hook.get("files")
        matched = files is not None and all(
            re.search(files, f"{package}/module.py") for package in PACKAGES)
        whole = hook.get("pass_filenames") is False and files is None
        return named or matched or whole

    assert any(covers(hook) for hook in hooks), hooks
    config_mypy = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["mypy"]["files"]
    assert {f.rstrip("/") for f in config_mypy} == set(PACKAGES)


def test_the_ci_types_job_fails_on_a_mypy_error():
    """EC6: "the CI `types` job has no `continue-on-error` and no `|| true`, so an error fails it" —
    nor does a pipe swallow mypy's exit status (GitHub's default `bash -e` has no `pipefail`)."""
    job = _ci_jobs()["types"]
    assert not job.get("continue-on-error"), job

    steps = [step for step in job.get("steps", []) if "mypy" in str(step.get("run", ""))]
    assert steps, "the types job runs no mypy"
    for step in steps:
        assert not step.get("continue-on-error"), step
        command = str(step["run"])
        assert not re.search(r"\|\|\s*(true|exit 0|:)", command), command
        for line in command.splitlines():
            if re.search(r"\bmypy\b", line) and "|" in line.replace("||", ""):
                assert "pipefail" in command or "pipefail" in str(step.get("shell", "")), line


def test_call_tool_types_its_timeout_as_a_float():
    """EC6: "`WorkflowOrchestrator.call_tool` types `timeout` as `float`" (as the port does)."""
    from common.tool_port import ToolServices
    from services.llm_orchestrator.orchestrator import WorkflowOrchestrator

    assert typing.get_type_hints(WorkflowOrchestrator.call_tool)["timeout"] is float
    assert typing.get_type_hints(ToolServices.call)["timeout"] is float


def _docker(command: str, timeout: float = 1800) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", "run", "--rm", "-v", f"{REPO}:/w:ro", "-w", "/w", "python:3.12-slim", "sh", "-c", command],
        check=False, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


@pytest.mark.docker
def test_mypy_reports_no_error_on_the_two_packages():
    """EC6: "mypy over `common/` and `services/llm_orchestrator/` reports 0 errors" — counted as the
    CI `types` job counts them, with the host's `requirements.txt` (stubs included) installed."""
    done = _docker("pip install -q --require-hashes -r requirements.txt"
                   " && mypy --cache-dir /tmp/mypy_cache")

    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-4000:]
    assert "Success: no issues found" in done.stdout, done.stdout[-4000:]


# ---------------------------------------------------------------------------
# EC7: architecture
# ---------------------------------------------------------------------------

def test_the_import_linter_exceptions_did_not_grow():
    """EC7: "the `.importlinter` exception count unchanged or smaller"."""
    config = configparser.ConfigParser()
    assert config.read(REPO / ".importlinter", encoding="utf-8")
    exceptions = [line.strip() for section in config.sections()
                  for line in config.get(section, "ignore_imports", fallback="").splitlines()
                  if "->" in line and not line.strip().startswith("#")]

    assert len(exceptions) <= IMPORTLINTER_EXCEPTIONS_AT_PLANNING, exceptions


@pytest.mark.docker
def test_lint_imports_passes():
    """EC7: "`lint-imports` passes" (import-linter 2.15, as pre-commit and the CI `architecture`
    job run it)."""
    done = _docker("pip install -q import-linter==2.15 && lint-imports --no-cache", timeout=900)

    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-4000:]
    assert re.search(r"\b0 broken\b", done.stdout), done.stdout[-4000:]
