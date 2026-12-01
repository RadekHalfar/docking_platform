"""Stage 1 acceptance: contract checker, CI guard, CI jobs, mutation wiring, docs
(EC3 CI part, EC7, EC8, EC9, EC10)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml
from stage1_support import REPO, output_of, run_tool

pytestmark = pytest.mark.acceptance

DRAFT = "https://json-schema.org/draft/2020-12/schema"


def _write(path: Path, body) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = body if isinstance(body, str) else json.dumps(body, indent=2)
    path.write_text(text, encoding="utf-8")


# ---------------------------------------------------------------------------
# EC8 — tools/check_contracts.py
# ---------------------------------------------------------------------------

SCORES_V1 = {
    "$schema": DRAFT,
    "type": "object",
    "required": ["items"],
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["ligand", "score"],
                "properties": {"ligand": {"type": "string"}, "score": {"type": "number"}},
            },
        }
    },
}


def _sample_root(tmp_path: Path, example: dict) -> Path:
    root = tmp_path / "root"
    _write(root / "contracts/sample/sample.v1.schema.json", SCORES_V1)
    _write(root / "contracts/sample/examples/example.json", example)
    return root


def test_contract_checker_passes_a_valid_schema_and_example(tmp_path):
    """EC8: a valid sample schema and example pair passes."""
    root = _sample_root(tmp_path, {"items": [{"ligand": "ATP", "score": -7.1}]})
    proc = run_tool("check_contracts.py", str(root))
    assert proc.returncode == 0, output_of(proc)


def test_contract_checker_names_the_file_and_json_pointer_of_a_mismatch(tmp_path):
    """EC8: a mismatching example exits 1 with `<file>: <json pointer>: <message>`."""
    root = _sample_root(tmp_path, {"items": [{"ligand": "ATP", "score": "strong"}]})
    proc = run_tool("check_contracts.py", str(root))
    assert proc.returncode == 1, output_of(proc)
    assert re.search(r"example\.json: /items/0/score: \S", output_of(proc)), output_of(proc)


def test_contract_checker_rejects_an_invalid_schema(tmp_path):
    """EC8 edge: the schema itself is checked against the Draft 2020-12 metaschema."""
    root = tmp_path / "root"
    _write(root / "contracts/sample/sample.v1.schema.json", {"$schema": DRAFT, "type": 5})
    _write(root / "contracts/sample/examples/example.json", {})
    proc = run_tool("check_contracts.py", str(root))
    assert proc.returncode == 1, output_of(proc)
    assert "sample.v1.schema.json" in output_of(proc)


def test_consumer_copies_are_checked_against_their_pinned_version(tmp_path):
    """EC8 edge: a consumer's pinned copy validates against PINNED_VERSION, producer examples
    against the highest version."""
    root = tmp_path / "root"
    v1 = {"$schema": DRAFT, "type": "object", "required": ["a"], "properties": {"a": {"type": "string"}}}
    v2 = {"$schema": DRAFT, "type": "object", "required": ["b"], "properties": {"b": {"type": "integer"}}}
    _write(root / "contracts/sample/sample.v1.schema.json", v1)
    _write(root / "contracts/sample/sample.v2.schema.json", v2)
    _write(root / "contracts/sample/examples/example.json", {"b": 1})
    _write(root / "tests/fixtures/contracts/sample/copy.json", {"a": "x"})
    _write(root / "tests/fixtures/contracts/sample/PINNED_VERSION", "1\n")

    pinned_v1 = run_tool("check_contracts.py", str(root))
    assert pinned_v1.returncode == 0, output_of(pinned_v1)

    _write(root / "tests/fixtures/contracts/sample/PINNED_VERSION", "2\n")
    pinned_v2 = run_tool("check_contracts.py", str(root))
    assert pinned_v2.returncode == 1, output_of(pinned_v2)
    assert "copy.json" in output_of(pinned_v2)


def test_an_empty_contracts_tree_passes(tmp_path):
    root = tmp_path / "root"
    (root / "contracts").mkdir(parents=True)
    proc = run_tool("check_contracts.py", str(root))
    assert proc.returncode == 0, output_of(proc)


def test_this_repositorys_contracts_pass():
    proc = run_tool("check_contracts.py")
    assert proc.returncode == 0, output_of(proc)


# ---------------------------------------------------------------------------
# EC9 — tools/ci_guard.py
# ---------------------------------------------------------------------------

def _workflow(env_at: str, env: dict) -> dict:
    step = {"name": "Run tests", "run": "python -m pytest"}
    job = {"runs-on": "ubuntu-latest", "steps": [{"uses": "actions/checkout@v4"}, step]}
    workflow = {"name": "probe", "on": ["push"], "jobs": {"test": job}}
    {"workflow": workflow, "job": job, "step": step}[env_at]["env"] = env
    return workflow


@pytest.mark.parametrize(
    "env_at, env",
    [
        ("workflow", {"LLM_PROVIDER": "openai"}),
        ("job", {"LLM_PROVIDER": "anthropic"}),
        ("step", {"LLM_PROVIDER": "gemini"}),
        ("step", {"LLM_API_KEY": "${{ secrets.LLM_API_KEY }}"}),
        ("job", {"KEY": "${{ secrets.OPENAI_KEY }}"}),
        ("workflow", {"TOKEN": "${{ secrets.ANTHROPIC_TOKEN }}"}),
    ],
    ids=["provider-workflow", "provider-job", "provider-step", "api-key-secret", "openai-secret",
         "anthropic-secret"],
)
def test_ci_guard_fails_on_a_paid_provider_or_an_llm_key_secret(tmp_path, env_at, env):
    """EC9 (Q7): a paid LLM provider or an LLM API key secret in any workflow fails the guard."""
    wf_dir = tmp_path / "workflows"
    _write(wf_dir / "probe.yml", yaml.safe_dump(_workflow(env_at, env), sort_keys=False))
    proc = run_tool("ci_guard.py", str(wf_dir))
    assert proc.returncode == 1, output_of(proc)


@pytest.mark.parametrize(
    "env",
    [{"LLM_PROVIDER": "none"}, {"LLM_PROVIDER": "ollama"}, {"GITHUB_TOKEN": "${{ secrets.GITHUB_TOKEN }}"}],
    ids=["provider-none", "provider-ollama", "github-token"],
)
def test_ci_guard_passes_local_or_no_provider_and_unrelated_secrets(tmp_path, env):
    wf_dir = tmp_path / "workflows"
    _write(wf_dir / "probe.yml", yaml.safe_dump(_workflow("job", env), sort_keys=False))
    proc = run_tool("ci_guard.py", str(wf_dir))
    assert proc.returncode == 0, output_of(proc)


def test_ci_guard_passes_this_repositorys_workflows():
    proc = run_tool("ci_guard.py", str(REPO / ".github" / "workflows"))
    assert proc.returncode == 0, output_of(proc)


# ---------------------------------------------------------------------------
# EC3, EC8, EC9 — CI jobs
# ---------------------------------------------------------------------------

def _workflow_jobs() -> dict[str, tuple[dict, dict]]:
    jobs = {}
    for path in sorted((REPO / ".github" / "workflows").glob("*.y*ml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_id, job in (workflow.get("jobs") or {}).items():
            jobs[job_id] = (job, workflow)
    return jobs


def _runs(job: dict) -> str:
    return "\n".join(str(step.get("run", "")) for step in job.get("steps", []))


def _pytest_commands(job: dict) -> list[str]:
    return [run for run in (str(s.get("run", "")) for s in job.get("steps", [])) if "pytest" in run]


def test_host_tier_job_runs_plain_pytest_on_linux_and_windows_from_hashed_locks():
    """EC3: the `test` job runs on ubuntu and windows, installs with --require-hashes and runs
    pytest with no marker expression (the default selection is the host tier)."""
    job = _workflow_jobs()["test"][0]
    oses = job.get("strategy", {}).get("matrix", {}).get("os", [])
    assert any(o.startswith("ubuntu") for o in oses) and any(o.startswith("windows") for o in oses), oses
    assert "matrix.os" in str(job.get("runs-on"))
    runs = _runs(job)
    assert re.search(r"pip install .*--require-hashes.*-r requirements\.txt|pip install .*-r requirements\.txt.*--require-hashes", runs)
    commands = _pytest_commands(job)
    assert commands
    for command in commands:
        assert not re.search(r"\s-m\s+[\"']?(not\s|integration|validation|docker|image)", command), command


@pytest.mark.parametrize("job_id", ["gui-tier", "chemistry"])
def test_image_tier_jobs_fail_on_any_skip(job_id):
    """EC3 (R0-82): the GUI and chemistry tiers run with --fail-on-skip."""
    jobs = _workflow_jobs()
    assert job_id in jobs
    commands = _pytest_commands(jobs[job_id][0])
    assert commands and all("--fail-on-skip" in c for c in commands), commands


def test_chemistry_job_runs_in_a_preparer_image():
    runs = _runs(_workflow_jobs()["chemistry"][0])
    assert "mcp-ligand-preparer" in runs or "mcp-protein-preparer" in runs


def test_real_docking_job_selects_the_image_tier():
    commands = _pytest_commands(_workflow_jobs()["real-docking"][0])
    assert commands and all(re.search(r"-m\s+[\"']?image", c) for c in commands), commands


@pytest.mark.parametrize(
    "job_id, script",
    [("contracts", "tools/check_contracts.py"), ("ci-guard", "tools/ci_guard.py")],
)
def test_contracts_and_ci_guard_jobs_run_their_tool_on_push_and_pull_request(job_id, script):
    """EC8, EC9: CI runs the contract checker and the CI guard."""
    jobs = _workflow_jobs()
    assert job_id in jobs
    job, workflow = jobs[job_id]
    assert script in _runs(job)
    on = workflow.get("on", workflow.get(True))
    triggers = {on} if isinstance(on, str) else set(on or [])
    assert {"push", "pull_request"} <= triggers


def test_existing_ci_jobs_are_kept():
    jobs = _workflow_jobs()
    for job_id in ("architecture", "secrets", "accepted-push"):
        assert job_id in jobs, job_id


# ---------------------------------------------------------------------------
# EC7 — mutation testing
# ---------------------------------------------------------------------------

def test_mutmut_paths_to_mutate_is_configured():
    config = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    assert config["tool"]["mutmut"]["paths_to_mutate"]


def _tree_state() -> str:
    proc = subprocess.run(
        ["git", "status", "--porcelain", "--ignored=matching", "--untracked-files=all"],
        check=False, cwd=REPO, capture_output=True, text=True, timeout=300,
    )
    assert proc.returncode == 0, proc.stderr
    return "\n".join(sorted(line for line in proc.stdout.splitlines() if "__pycache__" not in line))


@pytest.mark.docker
def test_mutate_runs_mutmut_on_http_retry_without_touching_the_working_tree():
    """EC7: `tools/mutate.sh --tag stage1 common/http_retry.py` exits 0, prints mutmut's
    results, and writes nothing to the working tree."""
    bash = shutil.which("bash")
    assert bash, "bash is needed to run tools/mutate.sh"
    before = _tree_state()
    proc = subprocess.run(
        [bash, "tools/mutate.sh", "--tag", "stage1", "common/http_retry.py"],
        check=False, cwd=REPO, capture_output=True, text=True, timeout=3600,
    )
    assert proc.returncode == 0, output_of(proc)
    assert proc.stdout.strip(), "mutate.sh printed no results"
    assert _tree_state() == before


# ---------------------------------------------------------------------------
# EC10 — docs
# ---------------------------------------------------------------------------

INSTALL_TERMS = (
    "Windows", "macOS", "Linux", "docker compose",
    "MCP_SERVER_THREADS", "MCP_HEALTH_RESERVE_THREADS", "MOLDINA_WSL_DISTRO", "MOLDINA_PATH",
    "MCP_RCSB_DOWNLOADER_URL", "MCP_LIGAND_PREPARER_URL", "MCP_PROTEIN_PREPARER_URL",
    "MCP_MOLDINA_RUNNER_URL",
)


def test_install_doc_covers_installers_compose_and_native_env_vars():
    """EC10: docs/install.md covers the three installer platforms, the compose install and the
    native-run env vars; no template placeholder is left."""
    text = (REPO / "docs" / "install.md").read_text(encoding="utf-8")
    missing = [term for term in INSTALL_TERMS if term not in text]
    assert not missing, missing
    assert "<runtime and version>" not in text and "<start command>" not in text


def test_security_doc_lists_every_open_finding_with_its_closing_stage():
    """EC10: docs/security.md names SEC-01..SEC-12, each on a line naming the stage that closes
    it; SEC-02's unconfined path arguments are open until Stage 17."""
    text = (REPO / "docs" / "security.md").read_text(encoding="utf-8")
    assert "<Who uses the system" not in text
    lines = text.splitlines()
    for n in range(1, 13):
        sec = f"SEC-{n:02d}"
        rows = [line for line in lines if re.search(rf"\b{sec}\b", line)]
        assert rows, f"{sec} not listed"
        assert any(re.search(r"Stage \d+[a-z]?\b", row) for row in rows), f"{sec} has no closing stage"
    sec02 = [line for line in lines if re.search(r"\bSEC-02\b", line)]
    assert any("Stage 17" in line for line in sec02), sec02
    assert any(re.search(r"path", line, re.IGNORECASE) for line in sec02), sec02
