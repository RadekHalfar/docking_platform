"""Stage 1 acceptance: ruff and mypy configuration, the ratchet, lint-imports count (EC6, EC11).

The ratchet checks run tools/ratchet.py inside a temporary git repository (its working
directory), with hand-built ruff.toml and .importlinter files whose counts are known.
"""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml
from stage1_support import REPO, output_of, run_tool

pytestmark = pytest.mark.acceptance

RUFF_TOML = """\
[lint]
select = ["E4", "E7", "E9", "F", "B", "I"]

[lint.per-file-ignores]
"pkg/a.py" = ["F401", "E711"]
"pkg/b.py" = ["B006"]
"""  # 3 (file, rule) pairs

IMPORTLINTER = """\
[importlinter]
root_packages =
    pkg

[importlinter:contract:layers]
name = Layers
type = layers
layers =
    pkg.top
    pkg.bottom
ignore_imports =
    # baseline finding X-1
    pkg.bottom.a -> pkg.top.b
    # baseline finding X-2
    pkg.bottom.c -> pkg.top.d
"""  # 2 ignore_imports entries (comment lines are not entries)


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-c", "user.name=acceptance", "-c", "user.email=acceptance@example.invalid",
         "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
        check=False, cwd=repo, capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout.strip()


def _commit(repo: Path, files: dict[str, str], message: str) -> str:
    for name, body in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def temp_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    base = _commit(repo, {"ruff.toml": RUFF_TOML, ".importlinter": IMPORTLINTER}, "base")
    return repo, base


def _counts(proc) -> dict[str, int]:
    m = re.search(r"ruff_baseline=(\d+)\s+importlinter_ignores=(\d+)", proc.stdout)
    assert m, output_of(proc)
    return {"ruff_baseline": int(m.group(1)), "importlinter_ignores": int(m.group(2))}


# ---------------------------------------------------------------------------
# EC6 — ratchet
# ---------------------------------------------------------------------------

def test_ratchet_count_reports_both_counts(temp_repo):
    repo, _ = temp_repo
    proc = run_tool("ratchet.py", "count", cwd=repo)
    assert proc.returncode == 0, output_of(proc)
    assert _counts(proc) == {"ruff_baseline": 3, "importlinter_ignores": 2}


def test_ratchet_check_passes_when_nothing_grew(temp_repo):
    repo, base = temp_repo
    _commit(repo, {"README.md": "unrelated change\n"}, "unrelated")
    proc = run_tool("ratchet.py", "check", "--base", base, cwd=repo)
    assert proc.returncode == 0, output_of(proc)


def test_ratchet_check_fails_when_the_ruff_baseline_grows(temp_repo):
    """EC6: a deliberate increase of the ruff baseline against the base commit fails."""
    repo, base = temp_repo
    _commit(repo, {"ruff.toml": RUFF_TOML.replace('["B006"]', '["B006", "F841"]')}, "grow ruff")
    proc = run_tool("ratchet.py", "check", "--base", base, cwd=repo)
    assert proc.returncode == 1, output_of(proc)
    assert "ruff_baseline" in output_of(proc)


def test_ratchet_check_fails_when_importlinter_ignores_grow(temp_repo):
    """EC6: a deliberate increase of `.importlinter`'s ignore_imports against the base fails."""
    repo, base = temp_repo
    grown = IMPORTLINTER + "    pkg.bottom.e -> pkg.top.f\n"
    _commit(repo, {".importlinter": grown}, "grow importlinter")
    proc = run_tool("ratchet.py", "check", "--base", base, cwd=repo)
    assert proc.returncode == 1, output_of(proc)
    assert "importlinter_ignores" in output_of(proc)


def test_ratchet_check_passes_when_both_shrink(temp_repo):
    repo, base = temp_repo
    _commit(
        repo,
        {
            "ruff.toml": RUFF_TOML.replace('"pkg/b.py" = ["B006"]\n', ""),
            ".importlinter": IMPORTLINTER.replace("    pkg.bottom.c -> pkg.top.d\n", ""),
        },
        "shrink",
    )
    proc = run_tool("ratchet.py", "check", "--base", base, cwd=repo)
    assert proc.returncode == 0, output_of(proc)


def test_ratchet_check_fails_on_a_missing_base_ref(temp_repo):
    repo, _ = temp_repo
    proc = run_tool("ratchet.py", "check", "--base", "no-such-ref-stage1", cwd=repo)
    assert proc.returncode != 0, output_of(proc)


def _ruff_report(repo: Path, pairs: list[tuple[str, str]]) -> str:
    return json.dumps([
        {
            "code": code,
            "filename": str(repo / filename),
            "message": "acceptance probe",
            "location": {"row": 1, "column": 1},
            "end_location": {"row": 1, "column": 2},
            "fix": None,
            "noqa_row": 1,
            "url": "",
        }
        for filename, code in pairs
    ])


def test_ratchet_baseline_refuses_to_add_a_pair_without_initial(temp_repo):
    """EC6 edge: regenerating the baseline cannot grow it unless --initial is given."""
    repo, _ = temp_repo
    before = (repo / "ruff.toml").read_bytes()
    report = _ruff_report(repo, [("pkg/a.py", "F401"), ("pkg/a.py", "E711"), ("pkg/b.py", "B006"),
                                 ("pkg/c.py", "E711")])
    proc = run_tool("ratchet.py", "baseline", cwd=repo, stdin=report)
    assert proc.returncode != 0, output_of(proc)
    assert (repo / "ruff.toml").read_bytes() == before


def test_ratchet_baseline_shrinks_the_table(temp_repo):
    repo, _ = temp_repo
    proc = run_tool("ratchet.py", "baseline", cwd=repo, stdin=_ruff_report(repo, [("pkg/a.py", "F401")]))
    assert proc.returncode == 0, output_of(proc)
    assert _counts(run_tool("ratchet.py", "count", cwd=repo))["ruff_baseline"] == 1


def test_ratchet_baseline_initial_may_add_pairs(temp_repo):
    repo, _ = temp_repo
    report = _ruff_report(repo, [("pkg/a.py", "F401"), ("pkg/a.py", "E711"), ("pkg/b.py", "B006"),
                                 ("pkg/c.py", "E711")])
    proc = run_tool("ratchet.py", "baseline", "--initial", cwd=repo, stdin=report)
    assert proc.returncode == 0, output_of(proc)
    assert _counts(run_tool("ratchet.py", "count", cwd=repo))["ruff_baseline"] == 4


def test_ratchet_on_this_repository_counts_at_most_seven_importlinter_ignores():
    """EC11 (hermetic proxy), with Q6 "can only shrink": `.importlinter` carries no more than
    the 7 R0 exceptions; later stages delete some of them."""
    proc = run_tool("ratchet.py", "count")
    assert proc.returncode == 0, output_of(proc)
    assert _counts(proc)["importlinter_ignores"] <= 7


# ---------------------------------------------------------------------------
# EC6 — ruff through pre-commit's own repo, mypy scope, CI wiring
# ---------------------------------------------------------------------------

def test_pre_commit_installs_ruff_itself_pinned_at_0_17_6():
    """EC6: ruff comes from astral-sh/ruff-pre-commit at v0.17.6, not a `language: system` hook."""
    config = yaml.safe_load((REPO / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    ruff_repos = [r for r in config["repos"] if "astral-sh/ruff-pre-commit" in str(r.get("repo", ""))]
    assert len(ruff_repos) == 1
    assert ruff_repos[0]["rev"] == "v0.17.6"
    assert {h["id"] for h in ruff_repos[0]["hooks"]} & {"ruff", "ruff-check"}
    for repo in config["repos"]:
        for hook in repo.get("hooks", []):
            if hook.get("language") == "system":
                assert "ruff" not in str(hook.get("entry", "")), hook


def test_ruff_baseline_lives_in_ruff_toml_per_file_ignores():
    config = tomllib.loads((REPO / "ruff.toml").read_text(encoding="utf-8"))
    assert isinstance(config.get("lint", {}).get("per-file-ignores"), dict)


def test_mypy_is_scoped_to_common_and_the_llm_orchestrator():
    """EC6: mypy reports on exactly the two named packages."""
    config = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    files = config["tool"]["mypy"]["files"]
    if isinstance(files, str):
        files = [f.strip() for f in files.split(",")]
    assert {f.strip().rstrip("/") for f in files} == {"common", "services/llm_orchestrator"}


def test_mypy_baseline_count_is_recorded_in_pyproject():
    """EC6: `[tool.stage-baselines] mypy_errors = <n>` holds the reporting baseline."""
    config = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    count = config["tool"]["stage-baselines"]["mypy_errors"]
    assert isinstance(count, int) and not isinstance(count, bool) and count >= 0


def _workflow_jobs() -> dict[str, tuple[dict, dict]]:
    """{job id: (job, workflow)} across every workflow file."""
    jobs = {}
    for path in sorted((REPO / ".github" / "workflows").glob("*.y*ml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_id, job in (workflow.get("jobs") or {}).items():
            jobs[job_id] = (job, workflow)
    return jobs


def _runs(job: dict) -> str:
    return "\n".join(str(step.get("run", "")) for step in job.get("steps", []))


def _triggers(workflow: dict) -> set[str]:
    on = workflow.get("on", workflow.get(True))  # PyYAML reads the bare key `on` as True
    if isinstance(on, str):
        return {on}
    return set(on or [])


def test_ci_runs_lint_types_and_the_ratchet_on_every_push_and_pull_request():
    """EC6: `lint` runs pre-commit on all files, `types` runs mypy without failing the run, and
    `ratchet` runs `tools/ratchet.py check` — each on push and pull_request."""
    jobs = _workflow_jobs()
    for job_id in ("lint", "types", "ratchet"):
        assert job_id in jobs, f"no `{job_id}` CI job"
        assert {"push", "pull_request"} <= _triggers(jobs[job_id][1]), job_id
    assert "pre-commit run --all-files" in _runs(jobs["lint"][0])
    assert "tools/ratchet.py check" in _runs(jobs["ratchet"][0])

    types_job = jobs["types"][0]
    assert "mypy" in _runs(types_job)
    mypy_steps = [s for s in types_job.get("steps", []) if "mypy" in str(s.get("run", ""))]
    never_fails = types_job.get("continue-on-error") is True or all(
        s.get("continue-on-error") is True or re.search(r"\|\|\s*(true|exit 0)", str(s.get("run", "")))
        for s in mypy_steps
    )
    assert never_fails, "the mypy job must report without failing the run until Stage 15"
