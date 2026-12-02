"""Stage 3 acceptance — the ligand preparation travels with the results (EC9-EC11, CF-3).

Host tier: nothing here imports RDKit, pandas or NiceGUI. The rendering half of EC9 lives in
`test_stage3_comparison_warning.py` (GUI tier) and the result fields themselves in
`test_stage3_ligand_chemistry.py` (chemistry tier).

    python3 -m pytest tests/acceptance/3 -p no:cacheprovider
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from stage3_support import PREPARATION_VERSION, REPO, git, read_doc

pytestmark = pytest.mark.acceptance


# ---------------------------------------------------------------------------
# Job folders on disk (the shape `services/llm_orchestrator/job_comparator.py` reads)
# ---------------------------------------------------------------------------

def _receptor_block(version=PREPARATION_VERSION):
    entry = {
        "id": "6LU7",
        "pdbqt_path": "/app/prepared/6LU7.pdbqt",
        "conversion_method": "meeko_polymer" if version else "manual_rigid",
    }
    block = {"status": "ok", "prepared_proteins": [entry], "errors": [],
             "successful": 1, "failed": 0, "total": 1}
    if version is not None:
        entry.update({"preparation_version": version, "charges": "amber",
                      "ph_applied": True, "ph_method": "propka"})
        block["preparation_version"] = version
    return block


def _ligand_block(version=PREPARATION_VERSION):
    """A `prepare_ligands` step result: `version=None` is a run from before this stage."""
    entry = {
        "id": "ATP",
        "pdbqt_path": "/app/prepared/ATP.pdbqt",
        "conversion_method": "meeko",
        "rotatable_bonds": 11,
    }
    block = {"status": "ok", "prepared_ligands": [entry], "errors": [],
             "successful": 1, "failed": 0, "total": 1, "total_ligands": 1}
    if version is not None:
        entry.update({"preparation_version": version, "charges": "gasteiger",
                      "ph_applied": True, "ph_method": "dimorphite-dl", "repairs": []})
        block["preparation_version"] = version
    return block


def write_job(root: Path, name: str, *, affinity=-8.4, receptor="v2", ligand="v2") -> Path:
    """A job directory with a `workflow_results.json` a comparison can read.

    `"v2"` is a run of this stage's pipeline, `"pre"` a run from before it (no
    `preparation_version` key, as `orchestrator_output/job_2026*` holds on the owner's
    disk), `"absent"` a results file with no such step at all.
    """
    job_dir = root / name
    job_dir.mkdir(parents=True, exist_ok=True)
    results = {"dock": {"results": [{"ligand_id": "ATP", "best_affinity": affinity}]}}
    if receptor != "absent":
        results["prepare_protein"] = _receptor_block(
            PREPARATION_VERSION if receptor == "v2" else None
        )
    if ligand != "absent":
        results["prepare_ligands"] = _ligand_block(
            PREPARATION_VERSION if ligand == "v2" else None
        )
    (job_dir / "workflow_results.json").write_text(
        json.dumps({"status": "completed", "results": results}), encoding="utf-8"
    )
    return job_dir


def preparation_of(comparison: dict) -> list:
    entries = comparison["preparation"]
    assert len(entries) == len(comparison["jobs"]), comparison
    return entries


# ---------------------------------------------------------------------------
# EC9 — the comparison can tell a ligand-preparation difference
# ---------------------------------------------------------------------------

def test_compare_jobs_distinguishes_runs_that_differ_only_in_ligand_preparation(tmp_path):
    """EC9: "the Comparison view warns when rows differ in **ligand** preparation as well
    as receptor preparation -- this stage changes ligand protonation, so CF-3 applies to it
    exactly as it applied to Stage 2."

    The two jobs share the receptor side on purpose: before this stage the comparison
    carried no ligand information at all, so these two rows were indistinguishable.
    """
    from services.llm_orchestrator.job_comparator import compare_jobs

    new = write_job(tmp_path, "job_new", receptor="v2", ligand="v2")
    old = write_job(tmp_path, "job_old", affinity=-7.9, receptor="v2", ligand="pre")

    entries = preparation_of(compare_jobs([str(new), str(old)]))

    assert entries[0] != entries[1], (
        "a run whose ligands were prepared by the old pipeline compares as identical: "
        f"{entries}"
    )
    described = json.dumps(entries)
    assert "dimorphite-dl" in described, described
    assert str(PREPARATION_VERSION) in described, described


def test_compare_jobs_still_distinguishes_a_receptor_only_difference(tmp_path):
    """EC9: "as well as receptor preparation" — Stage 2's own case keeps working."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    new = write_job(tmp_path, "job_new", receptor="v2", ligand="v2")
    old = write_job(tmp_path, "job_old", affinity=-7.2, receptor="pre", ligand="v2")

    entries = preparation_of(compare_jobs([str(new), str(old)]))

    assert entries[0] != entries[1], entries
    assert "meeko_polymer" in json.dumps(entries)


def test_compare_jobs_of_two_runs_of_this_pipeline_is_uniform(tmp_path):
    """EC9: no false alarm — two runs of one pipeline must compare as equal, or the warning
    would fire on every comparison."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    first = write_job(tmp_path, "job_a")
    second = write_job(tmp_path, "job_b", affinity=-7.1)

    entries = preparation_of(compare_jobs([str(first), str(second)]))

    assert entries[0] == entries[1], entries


def test_compare_jobs_tolerates_a_job_with_no_prepare_ligands_step(tmp_path):
    """EC9 + the design's backward-compatibility traps: "every lookup stays `.get()`-based"
    — a results file need not hold a `prepare_ligands` step, and the affinity table must be
    unaffected either way."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    present = write_job(tmp_path, "job_with")
    missing = write_job(tmp_path, "job_without", affinity=-6.0, ligand="absent")

    comparison = compare_jobs([str(present), str(missing)])

    assert len(preparation_of(comparison)) == 2
    assert comparison["affinities"] == [[-8.4, -6.0]]
    assert comparison["ligands"] == ["ATP"]


def test_compare_jobs_reads_the_step_result_not_the_runs_timestamp(tmp_path):
    """The design's first backward-compatibility trap: `orchestrator.py:787-806` merges an
    older run's `prepare_ligands` block into a newer `workflow_results.json`, so one file
    can hold steps from two preparation versions. The version must come from the step."""
    from services.llm_orchestrator.job_comparator import compare_jobs

    mixed = write_job(tmp_path, "job_mixed", receptor="v2", ligand="pre")
    fresh = write_job(tmp_path, "job_fresh", affinity=-9.1)

    entries = preparation_of(compare_jobs([str(mixed), str(fresh)]))

    assert entries[0] != entries[1], entries


# ---------------------------------------------------------------------------
# EC10 — the mutable default is gone
# ---------------------------------------------------------------------------

def test_the_mcp_handler_has_no_mutable_default():
    """EC10: "The mutable default `formats: list = None` is gone (`Optional[List[str]] =
    None` with the tuple built inside)" (`services/ligand_preparer/server.py:78`)."""
    source = read_doc("services/ligand_preparer/server.py")

    assert not re.search(r"formats\s*:\s*list\s*=\s*None", source), (
        "server.py still declares `formats: list = None`"
    )
    assert re.search(r"formats\s*:\s*Optional\[\s*List\[\s*str\s*\]\s*\]\s*=\s*None", source), (
        "server.py does not declare `formats: Optional[List[str]] = None`"
    )


def test_the_handler_still_accepts_no_formats_and_a_subset(tmp_path):
    """EC10's behaviour, not just its annotation: the handler builds the tuple inside, so
    `formats=None` and `formats=["pdb"]` both reach the tool unchanged in meaning."""
    from unittest.mock import MagicMock, patch

    from services.ligand_preparer import server as server_module

    with patch.object(server_module, "LigandPreparer") as factory:
        built = MagicMock()
        built.convert_docked_poses.return_value = {"converted": [], "errors": [],
                                                   "status": "failed"}
        factory.return_value = built
        instance = server_module.LigandPreparerServer.__new__(
            server_module.LigandPreparerServer
        )
        registered = {}

        def register(server, name, description, handler, parameters, returns):
            registered[name] = handler

        with patch.object(server_module, "register_mcp_tool", register):
            instance.preparer = built
            server_module.LigandPreparerServer.setup_tools(instance)

        handler = registered["convert_docked_poses"]
        handler(pose_results=[], output_dir=str(tmp_path))
        handler(pose_results=[], output_dir=str(tmp_path), formats=["pdb"])

    calls = built.convert_docked_poses.call_args_list
    assert "formats" not in calls[0].kwargs or calls[0].kwargs["formats"] is None
    assert calls[1].kwargs["formats"] == ("pdb",)


def test_the_mcp_tools_declare_what_they_return():
    """EC9/EC13/CF-6: both tools are registered with a `returns=` map naming the new result
    fields, so a caller reading `tools/list` sees them."""
    source = read_doc("services/ligand_preparer/server.py")

    assert source.count("returns=") == 2, source.count("returns=")
    for field in ("preparation_version", "charges", "ph_applied", "ph_method", "repairs"):
        assert f'"{field}"' in source, field


# ---------------------------------------------------------------------------
# EC9 — the names the results are reported under
# ---------------------------------------------------------------------------

def test_the_glossary_defines_the_stages_two_new_terms():
    """EC9/CF-3: results and the Comparison banner speak GLOSSARY terms. The stage's Files
    table adds **Ligand preparation method** and **Ligand protonation** beside Stage 2's
    **Preparation version**."""
    glossary = read_doc("GLOSSARY.md")

    for term in ("Ligand preparation method", "Ligand protonation", "Preparation version"):
        assert f"**{term}**" in glossary, term
    assert "dimorphite" in glossary.lower(), "the glossary does not name the pH method"


# ---------------------------------------------------------------------------
# EC11 — the characterisation set exists and stays as written
# ---------------------------------------------------------------------------

def test_the_characterisation_set_for_this_stage_exists():
    """EC11: "Characterisation tests over the rest of `ligand_preparer` stay green." (That
    they pass is the manual run in `acceptance.md`; this check is that they exist and were
    not deleted to make the build easier.)"""
    folder = REPO / "tests" / "characterization" / "3"
    modules = sorted(path.name for path in folder.glob("test_*.py"))

    assert modules, "tests/characterization/3 holds no test module"
    bodies = "\n".join((folder / name).read_text(encoding="utf-8") for name in modules)
    assert "ligand_preparer" in bodies
    assert "convert_docked_poses" in bodies


#: The three paths that hold this stage's spec tests — the owner's contract.
SPEC_TEST_PATHS = (
    "tests/acceptance/3",
    "tests/characterization/3",
    "docs/stages/3/acceptance.md",
)
#: The only commit subject allowed to touch them once the stage is building: the commit an
#: `/amend-acceptance 3` produces. A builder's `fix:`, `feat:` or `refactor:` is not one.
AMENDMENT_SUBJECT = re.compile(r"^test\(acceptance\)!?:")


def test_only_an_amendment_may_change_the_spec_tests_while_the_stage_builds():
    """The spec tests are the owner's contract: written before the build and changed only
    after the owner types `/amend-acceptance 3`. A sanctioned amendment *is* a change, so
    the question is not whether they changed but **who** changed them.

    Every commit in the range is checked, not just the newest: a `fix:` that quietly edited
    a check must not be able to hide under a later amendment stacked on top of it.
    """
    if git("rev-parse", "--verify", "--quiet", "stage-3-start").returncode != 0:
        pytest.skip("stage-3-start not tagged yet (the stage is not approved)")

    log = git("log", "--format=%H%x1f%s", "stage-3-start..HEAD", "--", *SPEC_TEST_PATHS)
    assert log.returncode == 0, log.stderr
    unsanctioned = [
        f"{sha[:9]} {subject}"
        for sha, _, subject in (line.partition("\x1f") for line in log.stdout.splitlines())
        if not AMENDMENT_SUBJECT.match(subject)
    ]
    assert not unsanctioned, (
        "the spec tests were changed by commits that are not `/amend-acceptance 3` "
        "commits:\n  " + "\n  ".join(unsanctioned)
    )

    pending = git("status", "--porcelain", "--", *SPEC_TEST_PATHS)
    assert pending.returncode == 0, pending.stderr
    assert pending.stdout.strip() == "", (
        f"the spec tests hold an uncommitted change:\n{pending.stdout}"
    )


def test_the_pinned_versions_are_the_ones_these_checks_assume():
    """EC1/EC2/EC7 call their measured targets "pinned versions" (CF-12): the chemistry
    stack the checks were measured against is the one Stage 1 pins, in the `.in` files and
    in the hashed lock the image installs from. A pin that moves invalidates the measured
    atom types, so it must fail here rather than surprise the builder."""
    from stage3_support import PINNED_VERSIONS, lock_pins, normalise_version

    pins = {}
    for name in ("chemistry.in", "ligand-preparer.in", "ligand-preparer.txt"):
        path = REPO / "requirements" / name
        assert path.exists(), path
        pins.setdefault(name, lock_pins(path))

    installed_lock = pins["ligand-preparer.txt"]
    for package, expected in PINNED_VERSIONS.items():
        assert package in installed_lock, package
        assert normalise_version(installed_lock[package]) == normalise_version(expected), (
            f"{package}: the lock pins {installed_lock[package]}, these checks were "
            f"measured against {expected}"
        )
    assert normalise_version(pins["ligand-preparer.in"]["dimorphite-dl"]) == normalise_version(
        PINNED_VERSIONS["dimorphite-dl"]
    )


def test_the_real_input_of_the_metal_check_is_committed():
    """EC7 is checked against "today's RCSB `HEM_ideal.sdf`", and `cache/` is git-ignored —
    so the input lives in `tests/golden/3/` or CI could never run the check at all."""
    tracked = git("ls-files", "--error-unmatch", "tests/golden/3/HEM_ideal.sdf",
                  "tests/fixtures/sodium_acetate.sdf")

    assert tracked.returncode == 0, tracked.stderr or tracked.stdout
