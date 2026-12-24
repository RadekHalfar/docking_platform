"""Stage 25, EC9's host part: the tool installs outside the hashed locks get one
(`requirements/tools.in` -> `requirements/tools.txt`), the lock script's image is pinned by digest,
and the CI `secrets` job pins the gitleaks version pre-commit uses.

Host tier, files and `tools/lock_requirements.sh` run with a logging `docker` stub
(`harness.stub_docker`, `harness.run_build_script`). The installs themselves run in
`test_stage25_docker.py` (`-m docker`).

    python3 -m pytest tests/acceptance/25/test_stage25_locks.py -p no:cacheprovider
"""

from __future__ import annotations

import re

import pytest
import yaml
from stage25_support import (
    docker_calls,
    job_runs,
    logical_lines,
    output_of,
    pip_install_commands,
    read,
    workflow_jobs,
)

pytestmark = pytest.mark.acceptance

TOOLS_LOCK = "requirements/tools.txt"
LOCKED_TOOLS = ("import-linter", "mutmut", "uv")
_ENTRY = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==(?P<version>[^\s;\\]+)")
SLIM_BY_DIGEST = re.compile(r"python:3\.12-slim@sha256:[0-9a-f]{64}")


def _normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _entries(relative: str) -> dict[str, tuple[str, bool]]:
    """`{package: (version, hashed)}` of a requirements file."""
    found = {}
    for line in logical_lines(read(relative)):
        match = _ENTRY.match(line)
        if match:
            found[_normalise(match.group("name"))] = (match.group("version"), "--hash=sha256:" in line)
    return found


def test_the_tools_lock_pins_import_linter_mutmut_and_uv_with_hashes():
    """EC9: "`requirements/tools.in` is compiled into a hashed `requirements/tools.txt`
    (import-linter, mutmut, uv)"; every entry of the lock carries a hash."""
    source = _entries("requirements/tools.in")
    lock = _entries(TOOLS_LOCK)

    for package in LOCKED_TOOLS:
        assert package in source, f"requirements/tools.in does not name {package}"
        assert package in lock, f"{TOOLS_LOCK} does not lock {package}"
    assert lock, TOOLS_LOCK
    unhashed = sorted(name for name, (_version, hashed) in lock.items() if not hashed)
    assert unhashed == [], f"entries without a hash in {TOOLS_LOCK}: {unhashed}"


def _ci_text() -> str:
    return "\n".join(run for job in workflow_jobs("ci.yml").values() for run in job_runs(job))


@pytest.mark.parametrize("where, text", [
    ("ci.yml", None),
    ("tools/mutate.sh", "tools/mutate.sh"),
    ("tools/lock_requirements.sh", "tools/lock_requirements.sh"),
])
def test_every_pip_install_requires_hashes_and_the_tools_come_from_the_tools_lock(where, text):
    """EC9: "CI's import-linter install, `mutate.sh`'s mutmut install and `lock_requirements.sh`'s
    uv install all use `--require-hashes`": every `pip install` there requires hashes, none names
    one of the three tools by version, and one installs `requirements/tools.txt`."""
    source = _ci_text() if text is None else read(text)
    commands = pip_install_commands(source)

    assert commands, f"{where} has no pip install"
    unhashed = [c for c in commands if "--require-hashes" not in c]
    assert unhashed == [], f"{where}: {unhashed}"
    by_version = [c for c in commands for tool in LOCKED_TOOLS if re.search(rf"(?<![\w-]){tool}==", c)]
    assert by_version == [], f"{where} installs a tool by version outside the lock: {by_version}"
    assert any("tools.txt" in c for c in commands), f"{where} does not install {TOOLS_LOCK}: {commands}"


def test_lock_requirements_runs_in_python_312_slim_by_digest():
    """EC9: "`lock_requirements.sh` runs in `python:3.12-slim` by digest": no tag-only reference
    is left in the script."""
    text = read("tools/lock_requirements.sh")

    assert SLIM_BY_DIGEST.search(text), "no python:3.12-slim@sha256:<digest> in tools/lock_requirements.sh"
    assert not re.search(r"python:3\.12-slim(?!@sha256:)", text), "a tag-only python:3.12-slim is left"


def test_lock_requirements_tools_compiles_the_tools_lock_in_the_pinned_image(tmp_path):
    """Public interface: "compiled by `tools/lock_requirements.sh tools`" — one `docker run`, in
    `python:3.12-slim` by digest, compiling `tools.in` after a hash-checked uv install."""
    from tests import harness

    bin_dir = tmp_path / "bin"
    log = harness.stub_docker(bin_dir)

    done = harness.run_build_script("tools/lock_requirements.sh", ["tools"], bin_dir)

    assert done.returncode == 0, output_of(done)
    runs = [call["argv"] for call in docker_calls(log) if call["argv"][:1] == ["run"]]
    assert len(runs) == 1, runs
    joined = " ".join(runs[0])
    assert SLIM_BY_DIGEST.search(joined), joined
    assert re.search(r"\btools\.in\b", joined) and "--require-hashes" in joined, joined


def _gitleaks_rev() -> str:
    config = yaml.safe_load(read(".pre-commit-config.yaml"))
    revs = [repo["rev"] for repo in config["repos"] if "gitleaks/gitleaks" in str(repo.get("repo", ""))]
    assert len(revs) == 1, revs
    return str(revs[0])


def test_the_secrets_job_pins_the_gitleaks_version_pre_commit_uses():
    """EC9: "The CI `secrets` job sets `GITLEAKS_VERSION` to the version pre-commit pins"
    (the job's own `env` or its gitleaks step's)."""
    job = workflow_jobs("ci.yml")["secrets"]
    values = [str(job.get("env", {}).get("GITLEAKS_VERSION", ""))]
    values += [str((step.get("env") or {}).get("GITLEAKS_VERSION", "")) for step in job.get("steps", [])]
    values = [v for v in values if v]

    assert values, "the secrets job sets no GITLEAKS_VERSION"
    assert {v.lstrip("v") for v in values} == {_gitleaks_rev().lstrip("v")}, (values, _gitleaks_rev())

