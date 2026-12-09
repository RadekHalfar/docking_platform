"""Tests for services/llm_orchestrator/step_outcome.py: the exact line each problem becomes."""
import pytest

from services.llm_orchestrator.step_outcome import RunVerdict, StepOutcome, interpret_step, outcome_notes, run_outcome


def notes(step, result):
    return list(interpret_step(step, result).notes)


@pytest.mark.parametrize("entry, expected", [
    ({"ligand_id": "ATP", "error": "bad"}, "ATP: bad"),
    ({"id": "6LU7", "error": "bad"}, "6LU7: bad"),
    ({"ligand": "/in/ATP.sdf", "error": "bad"}, "ATP: bad"),
    ({"protein": "/in/6lu7.pdb", "error": "bad"}, "6lu7: bad"),
    ({"input_path": "/in/HEM.sdf", "error": "bad"}, "HEM: bad"),
    ({"ligand_path": "/in/NAG.pdbqt", "error": "bad"}, "NAG: bad"),
    ({"ligand": "", "protein": "/in/1abc.pdb", "error": "bad"}, "1abc: bad"),
    ({"error": "bad"}, "?: bad"),
    ({"ligand_id": "ATP"}, "ATP: unknown error"),
    ("a plain message", "a plain message"),
])
def test_a_preparation_error_names_its_subject_and_reason(entry, expected):
    assert notes("prepare_ligands", {"status": "partial", "errors": [entry]}) == [expected]


def test_a_receptor_fallback_names_the_method_the_charges_and_the_reason():
    result = {"status": "ok", "prepared_proteins": [{
        "id": "6lu7", "conversion_method": "manual_rigid", "charges": "gasteiger",
        "fallback_reason": "pdb2pqr failed",
    }]}

    assert notes("prepare_protein", result) == [
        "6lu7: prepared by the fallback (manual_rigid, charges: gasteiger) because pdb2pqr failed"
    ]


def test_download_notes_name_failures_resolutions_and_renames_exactly():
    result = {
        "status": "partial",
        "failed_ligands": [{"ligand_id": "XYZ"}],
        "name_resolutions": [{"query": "heme", "component_id": "HEM"}],
        "input_renames": [{"source": "/in/ATP.sdf", "ligand_id": "ATP__2", "renamed_from": "ATP"}],
    }

    assert notes("get_input_files", result) == [
        "XYZ: unknown error -- not docked",
        "'heme' was resolved to the component HEM",
        "/in/ATP.sdf is docked as ATP__2: another input already uses the name ATP",
    ]


def test_a_dock_names_its_failed_ligands_not_the_errors_list():
    result = {
        "status": "partial",
        "failed_ligands": [{"ligand": "/p/ATP.pdbqt", "error": "timeout"}],
        "errors": ["Docking ATP: timed out after 3600 s"],
    }

    assert notes("dock", result) == ["ATP: timeout -- not docked"]


def test_a_dock_without_failed_ligands_names_its_errors():
    assert notes("dock", {"status": "partial", "errors": ["receptor unreadable"]}) == ["receptor unreadable"]


def test_the_pose_conversion_names_each_error_entry():
    result = {"status": "partial", "errors": [{"ligand": "/d/ATP_out.pdbqt", "error": "no poses"}]}

    assert notes("visualize", result) == ["ATP_out: no poses"]


@pytest.mark.parametrize("result", [None, "completed", ["ok"]])
def test_a_missing_or_unreadable_result_reads_as_ok(result):
    assert interpret_step("dock", result) == StepOutcome(step="dock", status="ok", notes=())


def test_a_status_that_is_not_a_string_reads_as_ok():
    assert interpret_step("dock", {"status": 5}) == StepOutcome(step="dock", status="ok", notes=())


@pytest.mark.parametrize("results", [None, ["results"], "workflow_results"])
def test_outcome_notes_of_something_that_is_not_a_results_dict_is_empty(results):
    assert outcome_notes(results) == []


def test_a_runs_errors_are_text_whatever_the_result_holds():
    outcome = run_outcome({"status": "failed", "errors": [ValueError("a"), 5]})

    assert outcome.verdict is RunVerdict.FAILED and outcome.errors == ("a", "5")


@pytest.mark.parametrize("errors", [None, "boom", {"a": 1}])
def test_an_errors_field_that_is_not_a_list_reads_as_none_listed(errors):
    assert run_outcome({"status": "failed", "errors": errors}).errors == ("unknown error",)
    assert run_outcome({"status": "cancelled", "errors": errors}).errors == ()


def test_only_the_two_completed_verdicts_count_as_completed():
    assert [v for v in RunVerdict if v.completed] == [RunVerdict.COMPLETED, RunVerdict.COMPLETED_WITH_WARNINGS]


DOCK_FAILURE = {"dock": {"status": "partial", "errors": ["HEM: no atoms"]}}


@pytest.mark.parametrize("status, error, verdict, errors", [
    ("completed", None, RunVerdict.COMPLETED_WITH_WARNINGS, ()),
    ("cancelled", None, RunVerdict.CANCELLED, ()),
    ("cancelled", "thread died", RunVerdict.FAILED, ("thread died",)),
    ("failed", None, RunVerdict.FAILED, ("unknown error",)),
    ("lost", None, RunVerdict.FAILED, ("the run ended with status 'lost'.",)),
])
def test_a_run_keeps_its_notes_however_it_ended(status, error, verdict, errors):
    outcome = run_outcome({"status": status, "results": DOCK_FAILURE}, error)

    assert (outcome.verdict, outcome.errors) == (verdict, errors)
    assert outcome.notes == ("Run docking: HEM: no atoms",)


def test_a_run_without_a_result_has_failed():
    outcome = run_outcome(None)

    assert (outcome.verdict, outcome.notes) == (RunVerdict.FAILED, ())
    assert outcome.errors == ("the run ended without a result.",)


@pytest.mark.parametrize("status", ["partial", "failed"])
def test_a_step_that_names_no_problem_still_gets_one_line(status):
    assert interpret_step("dock", {"status": status}) == StepOutcome(
        step="dock", status=status, notes=(f"the tool reported {status} without naming why",))


def test_an_assembly_label_lists_each_ligand_once_in_first_appearance_order():
    from services.llm_orchestrator.step_outcome import dock_entry_label

    entry = {"ligand_id": "complex_HEM_2xATP", "affinity_scope": "assembly",
             "ligand_ids": ["HEM", "ATP", "ATP"]}

    assert dock_entry_label(entry) == "HEM, ATP ×2, co-docked"


def test_an_assembly_without_its_ligand_ids_falls_back_to_its_id():
    from services.llm_orchestrator.step_outcome import dock_entry_label

    assert dock_entry_label({"ligand_id": "complex_2xATP", "affinity_scope": "assembly"}) == "complex_2xATP"


def test_a_label_never_fails_on_a_malformed_entry():
    from services.llm_orchestrator.step_outcome import dock_entry_label

    assert dock_entry_label({}) == ""
    assert dock_entry_label({"ligand_id": 7, "affinity_scope": "assembly", "ligand_ids": "ATP"}) == "7"
