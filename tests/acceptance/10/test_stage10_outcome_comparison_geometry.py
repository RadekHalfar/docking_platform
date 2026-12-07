"""Stage 10, the pure functions: `run_outcome` (EC5), the Comparison's preparation warning (EC7) and
the receptor geometry (EC8).

    python3 -m pytest tests/acceptance/10/test_stage10_outcome_comparison_geometry.py -p no:cacheprovider
"""

from __future__ import annotations

import json
from enum import StrEnum

import pytest
from stage10_support import ligand, protein, read, write_results

import nlp_orchestrator as cli
import ui.results
from common import pdb_geometry
from services.llm_orchestrator import job_comparator, step_outcome
from services.llm_orchestrator.interactive_session import save_results_bundle
from services.llm_orchestrator.job_comparator import compare_jobs

pytestmark = pytest.mark.acceptance

# ---------------------------------------------------------------------------
# EC5: run_outcome's table
# ---------------------------------------------------------------------------

DOCK_FAILED = {"dock": {"status": "partial", "failed_ligands": [{"ligand_id": "HEM", "error": "no atoms"}]}}

OUTCOMES = {
    "completed": ({"status": "completed", "results": {}}, None, "completed", ()),
    "completed with an error": ({"status": "completed", "results": {}}, "late", "completed", ()),
    "completed with notes": ({"status": "completed", "results": DOCK_FAILED}, None, "completed_with_warnings", ()),
    "an error": (None, "service down", "failed", ("service down",)),
    "an error over failed": ({"status": "failed", "errors": ["a"]}, "boom", "failed", ("boom",)),
    "an error over cancelled": ({"status": "cancelled"}, "boom", "failed", ("boom",)),
    "an empty error": ({"status": "cancelled"}, "", "cancelled", ()),
    "cancelled": ({"status": "cancelled", "errors": ["by request"]}, None, "cancelled", ("by request",)),
    "cancelled, none listed": ({"status": "cancelled", "errors": []}, None, "cancelled", ()),
    "failed": ({"status": "failed", "errors": ["a", "b"]}, None, "failed", ("a", "b")),
    "failed, empty": ({"status": "failed", "errors": []}, None, "failed", ("unknown error",)),
    "failed, no key": ({"status": "failed"}, None, "failed", ("unknown error",)),
    "no result": (None, None, "failed", ("the run ended without a result.",)),
    "unknown status": ({"status": "lost", "errors": ["a"]}, None, "failed", ("the run ended with status 'lost'.",)),
    "no status": ({"results": {}}, None, "failed", ("the run ended with status None.",)),
    "empty result": ({}, None, "failed", ("the run ended with status None.",)),
}


@pytest.mark.parametrize("row", list(OUTCOMES))
def test_run_outcome(row):
    """EC5: "`run_outcome` gives the table in "Public interface""."""
    results, error, verdict, errors = OUTCOMES[row]

    outcome = step_outcome.run_outcome(results, error)

    assert isinstance(outcome, step_outcome.RunOutcome) and isinstance(outcome.verdict, step_outcome.RunVerdict)
    assert (outcome.verdict, outcome.errors) == (verdict, errors)
    assert outcome.notes == tuple(step_outcome.outcome_notes(results))


@pytest.mark.parametrize("status, error", [
    ("completed", None), ("cancelled", None), ("failed", None), ("lost", None), (None, None), ("failed", "boom")])
def test_the_notes_are_the_runs_outcome_notes_however_it_ended(status, error):
    """Public interface: "`notes` is always `outcome_notes(results)`, however the run ended"."""
    results = {"status": status, "results": DOCK_FAILED}

    notes = step_outcome.run_outcome(results, error).notes
    assert notes == tuple(step_outcome.outcome_notes(results)) and len(notes) == 1 and "no atoms" in notes[0]


def test_the_verdicts_are_one_enum():
    assert issubclass(step_outcome.RunVerdict, StrEnum)
    assert {v.value for v in step_outcome.RunVerdict} == {"completed", "completed_with_warnings", "failed", "cancelled"}


# ---------------------------------------------------------------------------
# EC7: the Comparison
# ---------------------------------------------------------------------------

def _jobs(tmp_path, *preparations):
    """One Job per ``(ligands, proteins)``."""
    return [str(write_results(tmp_path, f"job_{chr(97 + i)}", ligands, proteins))
            for i, (ligands, proteins) in enumerate(preparations)]


def _compare(capsys, dirs):
    """``(the warning the GUI shows, what the CLI's `compare` printed)``."""
    assert cli._run_compare_command(dirs) == 0
    return ui.results.comparison_preparation_warning(compare_jobs(dirs)), capsys.readouterr().out


P, L = [protein()], [ligand()]
#: A ligand supplied as a PDBQT file: prepared by nobody here, at no pH.
SUPPLIED = [ligand(conversion_method="provided", charges="unknown", ph_applied=False, ph_method=None,
                   preparation_params={})]
OLD_P, OLD_L = {"id": "6LU7", "conversion_method": "manual_rigid"}, {"id": "ATP", "conversion_method": "meeko"}

DIFFERENT = {
    "another receptor method": ([(L, P), (L, [protein(conversion_method="manual_rigid", charges="none")])], "receptor"),
    "another ligand method": ([(L, P), ([ligand(conversion_method="openbabel")], P)], "ligand"),
    "an older job": ([(L, P), ([OLD_L], [OLD_P])], "receptor"),
    "another ligand pH": ([([ligand(6.5)], P), (L, P)], "ligand"),
    "pH applied or not": ([(L, P), ([ligand(ph_applied=False)], P)], "ligand"),
    "only the second ligand's method": (
        [([ligand(), ligand()], P), ([ligand(), ligand(conversion_method="openbabel")], P)], "ligand"),
    "only the third ligand's charges": (
        [([ligand()] * 3, P), ([ligand(), ligand(), ligand(charges=None)], P)], "ligand"),
    "only the second ligand's pH": ([([ligand(), ligand()], P), ([ligand(), ligand(6.5)], P)], "ligand"),
    "only the second receptor's method": (
        [(L, [protein(), protein()]), (L, [protein(), protein(conversion_method="manual_rigid")])], "receptor"),
    "another receptor pH, ligands supplied": ([(SUPPLIED, [protein(6.5)]), (SUPPLIED, P)], "receptor"),
    "receptor pH applied or not": ([(SUPPLIED, P), (SUPPLIED, [protein(ph_applied=False)])], "receptor"),
    "only the second receptor's pH": ([(L, [protein(), protein()]), (L, [protein(), protein(6.5)])], "receptor"),
    "another pH for both": ([([ligand(6.5)], [protein(6.5)]), (L, P)], "receptor and ligand"),
    "only the third job": ([(L, P), (L, P), ([ligand(6.5)], P)], "ligand"),
}

ALIKE = {
    "the same": [(L, P), (L, P)],
    "one job": [(L, P)],
    "more ligands prepared alike": [(L, P), ([ligand(), ligand(id="HEM")], P)],
    "another pH that was not applied": [([ligand(6.5, ph_applied=False)], P), ([ligand(7.4, ph_applied=False)], P)],
    "the same mix in another order": [
        ([ligand(), ligand(conversion_method="openbabel")], P), ([ligand(conversion_method="openbabel"), ligand()], P)],
    "another receptor pH that was not applied": [
        (SUPPLIED, [protein(6.5, ph_applied=False)]), (SUPPLIED, [protein(7.4, ph_applied=False)])],
    "older jobs": [([OLD_L], [OLD_P]), ([OLD_L], [OLD_P])],
    "nothing prepared": [([], []), ([], [])],
}


@pytest.mark.parametrize("case", list(DIFFERENT))
def test_jobs_prepared_differently_are_warned_about_alike_in_both_front_ends(tmp_path, capsys, case):
    """EC7: "prints the warning text the GUI shows for the same folders"; "on its own line"."""
    preparations, side = DIFFERENT[case]

    warning, out = _compare(capsys, _jobs(tmp_path, *preparations))

    assert warning and f"different {side}" in warning
    assert len([line for line in out.splitlines() if warning in line]) == 1, out
    assert "-8.0" in out


@pytest.mark.parametrize("case", list(ALIKE))
def test_jobs_prepared_alike_are_not_warned_about(tmp_path, capsys, case):
    """EC7: "for alike Jobs neither warns"."""
    warning, out = _compare(capsys, _jobs(tmp_path, *ALIKE[case]))

    assert warning is None and "not comparable" not in out and "⚠" not in out


def test_two_ligand_ph_values_are_both_named(tmp_path, capsys):
    """EC7: "protonated at pH 6.5 and 7.4 are warned about, naming both"."""
    warning, _out = _compare(capsys, _jobs(tmp_path, ([ligand(6.5)], P), (L, P)))

    assert "pH 6.5" in warning and "pH 7.4" in warning


def test_two_receptor_ph_values_are_both_named_and_the_ligands_are_not(tmp_path, capsys):
    """EC7: "So are two Jobs whose receptors were, with ligands supplied already prepared; that
    warning names the receptor side only"."""
    warning, _out = _compare(capsys, _jobs(tmp_path, (SUPPLIED, [protein(6.5)]), (SUPPLIED, P)))

    assert "pH 6.5" in warning and "pH 7.4" in warning
    assert "receptor" in warning and "ligand" not in warning


def test_both_sides_gain_their_ph_and_keep_their_keys(tmp_path):
    """Public interface: the receptor's `ph` at the top level, the ligand's under `ligand`; "the key
    is absent when no entry of that side had a pH applied"."""
    dirs = _jobs(tmp_path, ([ligand(6.5)], P), ([ligand(ph_applied=False)], [protein(ph_applied=False)]),
                 ([OLD_L], [OLD_P]), (SUPPLIED, P))

    entries = compare_jobs(dirs)["preparation"]

    assert entries[0] == {
        "version": 2, "method": "meeko_polymer", "charges": "amber", "ph": 7.4,
        "ligand": {"version": 2, "method": "meeko", "charges": "gasteiger", "ph_method": "dimorphite-dl", "ph": 6.5}}
    assert [("ph" in entry, "ph" in entry["ligand"]) for entry in entries[1:]] == [
        (False, False), (False, False), (True, False)]


def test_values_the_entries_of_one_job_disagree_on_are_joined(tmp_path):
    """Public interface: "their distinct values as text, sorted and joined with ` + `"."""
    mixed = [ligand(7.4, conversion_method="openbabel"), ligand(6.5), ligand(7.4)]

    entry = compare_jobs(_jobs(tmp_path, (mixed, [protein(7.4), protein(6.5)])))["preparation"][0]

    side = entry["ligand"]
    assert (side["method"], side["ph"], side["charges"]) == ("meeko + openbabel", "6.5 + 7.4", "gasteiger")
    assert (entry["method"], entry["ph"]) == ("meeko_polymer", "6.5 + 7.4")


def test_no_value_among_values_that_disagree_reads_none(tmp_path):
    """Public interface: "(no value reads `none`)"."""
    ligands = [ligand(charges=None, ph_method=None, ph_applied=False), ligand()]

    entry = compare_jobs(_jobs(tmp_path, (ligands, [protein(ph_applied=False), protein()])))["preparation"][0]

    side = entry["ligand"]
    assert (side["charges"], side["ph_method"], side["ph"]) == ("gasteiger + none", "dimorphite-dl + none", "7.4 + none")
    assert entry["ph"] == "7.4 + none"


@pytest.mark.parametrize("step, key", [("prepare_ligands", "prepared_ligands"), ("prepare_protein", "prepared_proteins")])
@pytest.mark.parametrize("entries", ["x", [None, "x", 3], [ligand(preparation_params=None)], [ligand(preparation_params=[])]])
def test_a_damaged_preparation_is_still_compared(tmp_path, entries, step, key):
    """Q2, as Stage 6b's tolerant readers: a malformed entry never fails the Comparison."""
    job = write_results(tmp_path, "job_a", ["placeholder"], P)
    path = job / "workflow_results.json"
    data = read(path)
    data["results"][step][key] = entries
    path.write_text(json.dumps(data))

    comparison = compare_jobs([str(job), *_jobs(tmp_path / "other", (L, P))])
    assert comparison["ligands"] == ["ATP"] and len(comparison["preparation"]) == 2
    job_comparator.preparation_warning(comparison)


def test_the_warning_is_decided_once_in_the_job_comparator():
    """EC7: "The warning is decided in `job_comparator`"."""
    assert ui.results.comparison_preparation_warning is job_comparator.preparation_warning
    assert job_comparator.preparation_warning.__module__ == "services.llm_orchestrator.job_comparator"


def test_a_saved_bundles_preparation_is_the_comparisons_entry(tmp_path):
    """EC7: "a saved bundle's `preparation` equals the Comparison's entry for that Job"; it gains
    `preparation.ph` and `preparation.ligand.ph`."""
    job = write_results(tmp_path, "job_a", [ligand(), ligand(6.5, conversion_method="openbabel")], P)

    result = save_results_bundle(job, "trial", "all", 1, {})

    metadata = read(tmp_path / "job_a" / "saved_results" / "trial" / "metadata.json")
    assert result["success"] and metadata["preparation"] == compare_jobs([str(job)])["preparation"][0]
    assert metadata["preparation"]["ligand"]["ph"] == "6.5 + 7.4" and metadata["preparation"]["ph"] == 7.4
    assert metadata["preparation_version"] == 2


# ---------------------------------------------------------------------------
# EC8: geometry
# ---------------------------------------------------------------------------

ATOMS = (
    b"REMARK caf\xe9, not UTF-8\n"
    b"ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00  0.00           C\n"
    b"ATOM      2  CA  ALA A   2      10.000  20.000  30.000  1.00  0.00           C\n"
    b"HETATM    3  O   HOH A   3      90.000  90.000  90.000  1.00  0.00           O\n"
)


def test_read_protein_geometry(tmp_path):
    """By hand: the midpoint of the two ATOMs, and their extent plus 10 %."""
    path = tmp_path / "r.pdb"
    path.write_bytes(ATOMS)

    center, box_size = pdb_geometry.read_protein_geometry(path)

    assert center == [5.0, 10.0, 15.0] and box_size == [11.0, 22.0, 33.0]


def test_read_protein_geometry_raises_oserror_or_valueerror(tmp_path):
    with pytest.raises(OSError):
        pdb_geometry.read_protein_geometry(tmp_path / "absent.pdb")
    (tmp_path / "empty.pdb").write_text("REMARK nothing\n")
    with pytest.raises(ValueError):
        pdb_geometry.read_protein_geometry(tmp_path / "empty.pdb")


def test_the_box_picker_still_offers_the_same_reader():
    from ui.core import box_picker

    assert box_picker.read_protein_geometry is pdb_geometry.read_protein_geometry
