"""Stage 25, the Docker checks (`-m docker`): EC6's GUI-tier spec gate in the UI test image, EC7's
and EC8's real `tools/mutate.sh` runs, and EC9's installs in the images.

Images from `DOCKING_IMAGE_TAG` (default `latest`): the `mcp-*-test` images
`./docker_build.sh --tag <tag> --test` builds. The mutation runs are long (the chemistry
comparison runs mutmut twice over `services/ligand_preparer/chemistry.py`).

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/25/test_stage25_docker.py -m docker -p no:cacheprovider
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess

import pytest
from stage25_support import REPO, output_of, read, tool

pytestmark = [pytest.mark.acceptance, pytest.mark.docker]

TAG = os.environ.get("DOCKING_IMAGE_TAG", "latest")
#: Long enough for mutmut over one module in an image tier (Stage 18's runs took up to an hour).
MUTATION_TIMEOUT = 4 * 3600


def _docker(*args: str, timeout: float = 1800) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], cwd=REPO, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, check=False,
                          env={**os.environ, "MSYS_NO_PATHCONV": "1"})


def _mutate(*args: str) -> subprocess.CompletedProcess:
    bash = shutil.which("bash")
    assert bash, "bash is needed to run tools/mutate.sh"
    return subprocess.run([bash, "tools/mutate.sh", "--tag", TAG, *args], cwd=REPO, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=MUTATION_TIMEOUT, check=False)


def _count(out: str, status: str) -> int:
    """mutate.sh's summary: one `  <n> <status>` line per status (0 when the status is absent)."""
    match = re.search(rf"^\s*(\d+)\s+{re.escape(status)}\s*$", out, re.MULTILINE)
    return int(match.group(1)) if match else 0


# ---------------------------------------------------------------------------
# EC6: the GUI tier loads the root conftest, and so the spec gate
# ---------------------------------------------------------------------------

def test_the_gui_tier_loads_the_spec_gate():
    """EC6: "The GUI tier's command loads the root `conftest.py`, and so the spec gate (issue
    r12-05)": the manifest's GUI command, run in `mcp-docking-ui-test:<tag>` with
    `--collect-only --trace-config`, registers the playbook spec gate (`.playbook/spec_gate.py`)."""
    argv = tool("tiers").command("gui", TAG)

    done = subprocess.run([*argv, "--collect-only", "-q", "--trace-config"], cwd=REPO, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=1800, check=False,
                          env={**os.environ, "MSYS_NO_PATHCONV": "1"})

    out = output_of(done)
    assert done.returncode == 0, out
    assert "spec_gate" in out, f"the spec gate is not registered in the GUI tier:\n{out[-4000:]}"


# ---------------------------------------------------------------------------
# EC7: mutation over the chemistry tier reaches mutants the host tier cannot
# ---------------------------------------------------------------------------

def test_the_chemistry_tier_reaches_mutants_the_host_tier_reports_as_no_tests():
    """EC7: "Real run: `--tier chemistry` over `services/ligand_preparer/chemistry.py` reports
    fewer "no tests" mutants than the host-tier run over the same file" (both numbers go in the
    close report: they are printed, and shown in the failure message)."""
    host = _mutate("services/ligand_preparer/chemistry.py")
    chemistry = _mutate("--tier", "chemistry", "services/ligand_preparer/chemistry.py")

    assert host.returncode == 0, output_of(host)
    assert chemistry.returncode == 0, output_of(chemistry)
    host_none, tier_none = _count(host.stdout, "no tests"), _count(chemistry.stdout, "no tests")
    print(f"no tests: host tier {host_none}, chemistry tier {tier_none}")
    assert host_none > 0 and tier_none < host_none, (host_none, tier_none, host.stdout, chemistry.stdout)
    assert _count(chemistry.stdout, "killed") > 0, chemistry.stdout


# ---------------------------------------------------------------------------
# EC8: mutation attributes tools/*.py
# ---------------------------------------------------------------------------

def test_mutation_over_the_ratchet_is_attributed_to_tests():
    """EC8: "`tools/mutate.sh --tag T tools/ratchet.py` finishes with mutants attributed to tests:
    no "trampoline hits but none match" stop, and no mutant of `cmd_check` reported as "no
    tests"" (and some mutants are killed)."""
    done = _mutate("tools/ratchet.py")

    out = output_of(done)
    assert done.returncode == 0, out
    assert "trampoline" not in out.lower(), out
    assert [line for line in out.splitlines() if "cmd_check" in line and "no tests" in line] == [], out
    assert _count(done.stdout, "killed") > 0, out


# ---------------------------------------------------------------------------
# EC9: the locks install in their images
# ---------------------------------------------------------------------------

def _workspace_run(image: str, *command: str) -> subprocess.CompletedProcess:
    return _docker("run", "--rm", "-v", f"{REPO}:/workspace:ro", "-w", "/workspace", "-e", "PYTHONPATH=/workspace",
                   image, *command)


def test_the_base_test_image_runs_the_contract_suite_and_the_contract_checker():
    """EC9: "The base test image has `jsonschema`, so `tests/contract/14` and
    `tools/check_contracts.py` run in it" (issue r9-01)."""
    image = f"mcp-docking-base-test:{TAG}"

    suite = _workspace_run(image, "python", "-m", "pytest", "tests/contract/14", "-p", "no:cacheprovider",
                           "--fail-on-skip")
    checker = _workspace_run(image, "python", "tools/check_contracts.py")

    assert suite.returncode == 0, output_of(suite)
    assert checker.returncode == 0, output_of(checker)


def test_the_tools_lock_installs_with_hashes_in_the_pinned_image():
    """EC9: the hashed `requirements/tools.txt` installs with `--require-hashes` in the
    `python:3.12-slim@sha256:...` image `lock_requirements.sh` names, and gives import-linter,
    mutmut and uv."""
    image = re.search(r"python:3\.12-slim@sha256:[0-9a-f]{64}", read("tools/lock_requirements.sh"))
    assert image, "tools/lock_requirements.sh names no python:3.12-slim by digest"
    script = ("pip install -q --root-user-action=ignore --require-hashes -r /workspace/requirements/tools.txt"
              " && lint-imports --help >/dev/null && python -c 'import mutmut' && uv --version")

    done = _workspace_run(image.group(0), "sh", "-c", script)

    assert done.returncode == 0, output_of(done)
    assert re.search(r"\buv \d", done.stdout), done.stdout
