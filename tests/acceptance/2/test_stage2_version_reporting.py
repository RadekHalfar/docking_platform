"""Stage 2 acceptance — the preparation version travels with the results (EC5, EC6, CF-3).

Host tier: nothing here imports RDKit, pandas or NiceGUI. The rendering half of EC5 lives
in `test_stage2_comparison_warning.py` (GUI tier).

    python3 -m pytest tests/acceptance/2 -p no:cacheprovider
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from stage2_support import PREPARATION_VERSION, REPO, git, read_doc

pytestmark = pytest.mark.acceptance


# ---------------------------------------------------------------------------
# Job folders on disk (the shape `services/llm_orchestrator/job_comparator.py` reads)
# ---------------------------------------------------------------------------

def _prepare_protein_block(version, method, charges):
    entry = {
        "id": "6LU7",
        "pdbqt_path": "/app/prepared/6LU7.pdbqt",
        "conversion_method": method,
    }
    block = {"status": "ok", "prepared_proteins": [entry], "errors": [],
             "successful": 1, "failed": 0, "total": 1}
    if version is not None:
        entry["preparation_version"] = version
        entry["charges"] = charges
        entry["ph_applied"] = True
        entry["ph_method"] = "propka"
        block["preparation_version"] = version
    return block


def write_job(root: Path, name: str, *, affinity=-8.4, preparation="v2") -> Path:
    """A job directory with a `workflow_results.json` a comparison can read.

    `preparation="v2"` is a post-stage run, `"pre"` a real pre-fix run (manual_rigid, no
    version key — `orchestrator_output/job_2026*` on the owner's disk), `"absent"` a run
    whose `prepare_protein` step is missing altogether (`tests/test_ui_comparison.py`
    builds comparisons like that).
    """
    job_dir = root / name
    job_dir.mkdir(parents=True, exist_ok=True)
    results = {"dock": {"results": [{"ligand_id": "ATP", "best_affinity": affinity}]}}
    if preparation == "v2":
        results["prepare_protein"] = _prepare_protein_block(
            PREPARATION_VERSION, "meeko_polymer", "amber"
        )
    elif preparation == "pre":
        results["prepare_protein"] = _prepare_protein_block(None, "manual_rigid", None)
    (job_dir / "workflow_results.json").write_text(
        json.dumps({"status": "completed", "results": results}), encoding="utf-8"
    )
    return job_dir


# ---------------------------------------------------------------------------
# EC5 — compare_jobs reports each job's preparation
# ---------------------------------------------------------------------------

def test_compare_jobs_names_each_jobs_preparation(tmp_path):
    """EC5/CF-3: a comparison carries one preparation entry per job, aligned with
    `jobs`, so a cross-version comparison is detectable rather than silent."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    new = write_job(tmp_path, "job_new", preparation="v2")
    old = write_job(tmp_path, "job_old", affinity=-7.9, preparation="pre")

    comparison = compare_jobs([str(new), str(old)])
    preparation = comparison["preparation"]

    assert len(preparation) == len(comparison["jobs"])
    assert preparation[0]["version"] == PREPARATION_VERSION
    assert preparation[0]["method"] == "meeko_polymer"
    assert preparation[0]["charges"] == "amber"
    # A pre-stage run reads as the pipeline it was: no version 2 claimed for it.
    assert preparation[1]["version"] in (None, 1)
    assert preparation[1]["method"] == "manual_rigid"
    assert preparation[0] != preparation[1], "a mixed comparison must be distinguishable"


def test_compare_jobs_of_two_version_two_runs_is_uniform(tmp_path):
    """EC5: two runs of the same pipeline give equal preparation entries, so the warning
    has a false-positive-free case."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    first = write_job(tmp_path, "job_a", preparation="v2")
    second = write_job(tmp_path, "job_b", affinity=-7.1, preparation="v2")

    preparation = compare_jobs([str(first), str(second)])["preparation"]

    assert preparation[0] == preparation[1]


def test_compare_jobs_tolerates_a_job_with_no_prepare_protein_step(tmp_path):
    """EC5: the version lookup is `.get()`-based — a results file with no
    `prepare_protein` key still compares (backward-compatibility trap in the design)."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    present = write_job(tmp_path, "job_with", preparation="v2")
    missing = write_job(tmp_path, "job_without", affinity=-6.0, preparation="absent")

    comparison = compare_jobs([str(present), str(missing)])

    assert len(comparison["preparation"]) == 2
    assert comparison["preparation"][1] in (None, {}) or comparison["preparation"][1][
        "version"
    ] in (None, 1)
    assert comparison["affinities"] == [[-8.4, -6.0]]


# ---------------------------------------------------------------------------
# EC5 — a saved bundle records the version
# ---------------------------------------------------------------------------

def _bundle_metadata(job_dir: Path, name: str) -> dict:
    from services.llm_orchestrator.interactive_session import save_results_bundle

    (job_dir / "docking_results").mkdir(exist_ok=True)
    (job_dir / "docking_results" / "ATP_docked.pdbqt").write_text("ATOM 1\n", encoding="utf-8")
    result = save_results_bundle(job_dir, name, "all", 1, {"protein_id": "6lu7"})
    assert result["success"] is True, result
    return json.loads(
        (Path(result["bundle_path"]) / "metadata.json").read_text(encoding="utf-8")
    )


def test_a_saved_bundle_records_the_preparation_version(tmp_path):
    """EC5: "Every `prepare_proteins` result and every saved bundle records
    `preparation_version`"."""
    job_dir = write_job(tmp_path, "job_new", preparation="v2")

    metadata = _bundle_metadata(job_dir, "after_the_fix")

    assert metadata["preparation_version"] == PREPARATION_VERSION


def test_a_bundle_from_a_pre_stage_job_never_claims_the_new_version(tmp_path):
    """EC5/CF-3: a bundle saved from a run made before this stage must not be labelled
    with the new pipeline's version — that is the silent comparison CF-3 forbids."""
    job_dir = write_job(tmp_path, "job_old", preparation="pre")

    metadata = _bundle_metadata(job_dir, "before_the_fix")

    assert metadata.get("preparation_version") in (None, 1)


# ---------------------------------------------------------------------------
# EC5 — the names the results are reported under
# ---------------------------------------------------------------------------

def test_the_glossary_defines_the_stages_two_new_terms():
    """EC5/CF-3: results and the Comparison banner speak GLOSSARY terms."""
    glossary = read_doc("GLOSSARY.md")

    for term in ("Preparation version", "Receptor preparation method"):
        assert f"**{term}**" in glossary, term


def test_the_mcp_tool_declares_what_prepare_proteins_returns():
    """EC9/CF-6: `prepare_proteins` is registered with the `returns=` map the other
    preparer already has, naming the new result fields."""
    source = read_doc("services/protein_preparer/server.py")

    assert "returns=" in source, "the tool still declares no returns map"
    for field in ("preparation_version", "charges", "ph_applied", "status"):
        assert f'"{field}"' in source, field


# ---------------------------------------------------------------------------
# EC6 — the characterisation set exists and stays as written
# ---------------------------------------------------------------------------

def test_the_characterisation_set_for_this_stage_exists():
    """EC6: "Characterisation tests written before the stage cover the rest of
    `protein_preparer` and stay green." (That they pass is the manual run in
    acceptance.md; this check is that they exist and were not deleted.)"""
    folder = REPO / "tests" / "characterization" / "2"
    modules = sorted(path.name for path in folder.glob("test_*.py"))

    assert modules, "tests/characterization/2 holds no test module"
    bodies = "\n".join(
        (folder / name).read_text(encoding="utf-8") for name in modules
    )
    assert "protein_preparer" in bodies and "pdb_geometry" in bodies


#: The three paths that hold this stage's spec tests — the owner's contract.
SPEC_TEST_PATHS = (
    "tests/acceptance/2",
    "tests/characterization/2",
    "docs/stages/2/acceptance.md",
)
#: The only commit subject allowed to touch them once the stage is building: the commit an
#: `/amend-acceptance 2` produces. A builder's `fix:`, `feat:` or `refactor:` is not one.
AMENDMENT_SUBJECT = re.compile(r"^test\(acceptance\)!?:")


def test_only_an_amendment_may_change_the_spec_tests_while_the_stage_builds():
    """The spec tests are the owner's contract: written before the build and changed only
    after the owner types `/amend-acceptance 2`. A sanctioned amendment *is* a change, so
    the question this check asks is not whether they changed but **who** changed them —
    since `stage-2-start`, every commit touching them must be an amendment commit, and the
    working tree must hold no further edit of its own.

    Every commit in the range is checked, not just the newest: a `fix:` that quietly edited
    a check must not be able to hide under a later amendment stacked on top of it.
    """
    if git("rev-parse", "--verify", "--quiet", "stage-2-start").returncode != 0:
        pytest.skip("stage-2-start not tagged yet (the stage is not approved)")

    log = git("log", "--format=%H%x1f%s", "stage-2-start..HEAD", "--", *SPEC_TEST_PATHS)
    assert log.returncode == 0, log.stderr
    unsanctioned = [
        f"{sha[:9]} {subject}"
        for sha, _, subject in (line.partition("\x1f") for line in log.stdout.splitlines())
        if not AMENDMENT_SUBJECT.match(subject)
    ]
    assert not unsanctioned, (
        "the spec tests were changed by commits that are not `/amend-acceptance 2` "
        "commits:\n  " + "\n  ".join(unsanctioned)
    )

    pending = git("status", "--porcelain", "--", *SPEC_TEST_PATHS)
    assert pending.returncode == 0, pending.stderr
    assert pending.stdout.strip() == "", (
        f"the spec tests hold an uncommitted change:\n{pending.stdout}"
    )
