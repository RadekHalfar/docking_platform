"""Stage 12b, the one source rule: EC2 (repeats are allowed only for co-docking) and EC3's
"`co_dock` true beside `ligand_folder` is refused by the one source rule".

    python3 -m pytest tests/acceptance/12b/test_stage12b_sources.py -p no:cacheprovider

The four callers Stage 12 named -- `resolve_sources`, `WorkflowParser`, the Session and
Step 1 -- are each checked here with and without `co_dock`, so the refusal moves with the
Parameter rather than being lifted in one place and left in another.
"""

from __future__ import annotations

import copy
from unittest.mock import Mock

import pytest
from stage12b_support import BOX, STEPS, job_folders

from services.llm_orchestrator import (
    InteractiveSession,
    WorkflowOrchestrator,
    WorkflowParser,
    WorkflowStateManager,
)

pytestmark = pytest.mark.acceptance

PROTEIN = {"protein_id": "6LU7"}
TWICE = {**PROTEIN, "ligand_ids": ["ATP", "ATP"]}
# Co-docking is asked for in every shape a Parameter can carry it.
CO_DOCK_ON = [{"co_dock": True}]
CO_DOCK_OFF = [{}, {"co_dock": False}, {"co_dock": None}]


def _rules():
    from services.llm_orchestrator import run_sources

    return run_sources


def _refusal(parameters):
    with pytest.raises(_rules().SourceError) as raised:
        _rules().resolve_sources(parameters)
    return raised.value


# ---------------------------------------------------------------------------
# resolve_sources
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("off", CO_DOCK_OFF)
def test_a_repeat_without_co_dock_is_refused_and_names_co_docking_as_the_way(off):
    """EC2: "the message names co-docking as the way to dock copies"; the design's text."""
    error = _refusal({**TWICE, **off})

    assert error.field == "Ligands" and error.keys == ("ligand_ids",)
    assert str(error) == (
        "Ligands: ATP is given more than once; switch co-dock on to dock copies together, "
        "or give it once."
    )
    assert "\n" not in str(error)


def test_several_repeats_without_co_dock_are_refused_together():
    """EC2 with more than one repeated ligand: each is named once."""
    error = _refusal({**PROTEIN, "ligand_ids": ["ATP", "HEM", "atp", " Hem "]})

    assert error.keys == ("ligand_ids",) and "ATP" in str(error) and "HEM" in str(error)
    assert "co-dock" in str(error)


@pytest.mark.parametrize("on", CO_DOCK_ON)
@pytest.mark.parametrize("ligand_ids", [
    ["ATP", "ATP"], ["ATP", "atp"], ["ATP", "HEM", " Atp "], ["ATP", "ATP", "ATP"],
])
def test_repeats_pass_when_co_docking_is_asked_for(ligand_ids, on):
    """EC2: "With `co_dock` true they pass all four" -- the resolver keeps the copies, in
    order, so the multiplicity reaches the runner."""
    sources = _rules().resolve_sources({**PROTEIN, "ligand_ids": list(ligand_ids), **on})

    assert sources.ligand_ids == ligand_ids
    assert sources.protein_id == "6LU7"


@pytest.mark.parametrize("on", CO_DOCK_ON)
def test_co_dock_beside_a_ligand_folder_is_refused(on):
    """EC3: "`co_dock` true beside `ligand_folder` is refused by the one source rule"; the
    design's message and keys."""
    error = _refusal({**PROTEIN, "ligand_folder": "/data/ligs", **on})

    assert error.field == "Ligands"
    assert set(error.keys) == {"ligand_folder", "co_dock"}
    assert str(error) == (
        "Ligands: a ligand folder cannot be co-docked; co-dock ligand IDs or files, "
        "or switch co-dock off."
    )


@pytest.mark.parametrize("off", CO_DOCK_OFF)
def test_a_ligand_folder_without_co_dock_is_resolved(off):
    """EC3: screening from a folder is untouched."""
    sources = _rules().resolve_sources({**PROTEIN, "ligand_folder": "/data/ligs", **off})

    assert sources.ligand_folder == "/data/ligs" and sources.ligand_ids == []


def test_co_dock_is_not_a_source_of_its_own():
    """`co_dock` is a Parameter, not a source: it never appears in `RunSources`, and
    `SOURCE_KEYS` keeps its five entries (Stage 12's `test_the_gui_shares_the_source_keys`)."""
    import dataclasses

    sources = _rules().resolve_sources({**PROTEIN, "ligand_ids": ["ATP"], "co_dock": True})

    assert "co_dock" not in {f.name for f in dataclasses.fields(sources)}
    assert len(_rules().SOURCE_KEYS) == 5 and "co_dock" not in _rules().SOURCE_KEYS


def test_co_dock_true_with_ligand_files_is_allowed():
    """Design: "co-dock ligand IDs or files" -- files are co-dockable, a folder is not."""
    sources = _rules().resolve_sources(
        {**PROTEIN, "ligand_files": ["/data/a.sdf", "/data/b.sdf"], "co_dock": True}
    )

    assert sources.ligand_files == ["/data/a.sdf", "/data/b.sdf"]


# ---------------------------------------------------------------------------
# WorkflowParser
# ---------------------------------------------------------------------------

def _loaded():
    parser = WorkflowParser()
    parser.validate_workflow({"services": ["dock"], "parameters": {"protein_id": "1ABC", "ligand_ids": ["NAD"]}})
    return parser


@pytest.mark.parametrize("off", CO_DOCK_OFF)
def test_the_parser_refuses_a_repeat_without_co_dock(off):
    """EC2: the parser is one of the four places the refusal lives."""
    parser = _loaded()
    before = copy.deepcopy(parser.parsed_workflow)

    with pytest.raises(_rules().SourceError) as raised:
        parser.validate_workflow({"services": list(STEPS), "parameters": {**TWICE, **off}})

    assert "co-dock" in str(raised.value) and parser.parsed_workflow == before


def test_the_parser_accepts_a_repeat_with_co_dock():
    """EC2: "With `co_dock` true they pass all four"; `co_dock` survives validation as a
    Parameter."""
    parser = WorkflowParser()

    workflow = parser.validate_workflow(
        {"services": list(STEPS), "parameters": {**TWICE, **BOX, "co_dock": True}}
    )

    assert workflow["parameters"]["ligand_ids"] == ["ATP", "ATP"]
    assert workflow["parameters"]["co_dock"] is True


def test_the_parsers_default_for_co_dock_is_false():
    """EC3: "`co_dock` defaults to false" -- a Workflow that never mentions it docks as
    before."""
    parser = WorkflowParser()

    workflow = parser.validate_workflow(
        {"services": list(STEPS), "parameters": {**PROTEIN, "ligand_ids": ["ATP"], **BOX}}
    )

    assert workflow["parameters"].get("co_dock", False) is False


@pytest.mark.parametrize("off", CO_DOCK_OFF)
def test_update_parameters_refuses_a_repeat_without_co_dock(off):
    """EC2: a follow-up that introduces a repeat is refused, persisting nothing."""
    parser = _loaded()
    parser.set_state_manager(Mock())
    before = copy.deepcopy(parser.parsed_workflow)

    with pytest.raises(_rules().SourceError):
        parser.update_parameters({"ligand_ids": ["ATP", "ATP"], **off})

    assert parser.parsed_workflow == before and parser.state_manager.mock_calls == []


def test_update_parameters_accepts_a_repeat_once_co_dock_is_on():
    """EC2: switching co-dock on and naming the copies in one update is accepted."""
    parser = _loaded()

    parser.update_parameters({"ligand_ids": ["ATP", "ATP"], "co_dock": True})

    assert parser.parsed_workflow["parameters"]["ligand_ids"] == ["ATP", "ATP"]
    assert parser.parsed_workflow["parameters"]["co_dock"] is True


def test_a_repeat_stays_refused_when_co_dock_is_switched_off_again():
    """EC2: the rule follows the Parameter in both directions."""
    parser = _loaded()
    parser.update_parameters({"ligand_ids": ["ATP", "ATP"], "co_dock": True})

    with pytest.raises(_rules().SourceError) as raised:
        parser.update_parameters({"co_dock": False})

    assert "co-dock" in str(raised.value)
    assert parser.parsed_workflow["parameters"]["co_dock"] is True


# ---------------------------------------------------------------------------
# The Session
# ---------------------------------------------------------------------------

def _session(tmp_path, **parameters):
    sm = WorkflowStateManager(tmp_path / "job_x")
    sm.save_parameters_checkpoint(parameters, source="initial_parse")
    session = InteractiveSession()
    session.activate("job_x", sm, last_results={"status": "completed", "services_executed": list(STEPS)})
    return session


@pytest.mark.parametrize("off", CO_DOCK_OFF)
def test_the_session_refuses_a_repeat_without_co_dock_and_writes_no_revision(off, tmp_path):
    """EC2: "no Revision is written by a refusal" -- Stage 12's check, with `co_dock` off."""
    session = _session(tmp_path, protein_id="1ABC", ligand_ids=["NAD"], **BOX)
    sm = session.state_manager
    before = (sm.list_revisions(), sm.load_latest_parameters(), sm.load_draft_parameters())

    with pytest.raises(_rules().SourceError):
        session.change_parameters({"ligand_ids": ["ATP", "ATP"], **off})

    assert (sm.list_revisions(), sm.load_latest_parameters(), sm.load_draft_parameters()) == before
    assert session.pending_changed_params == set()


def test_the_session_accepts_copies_with_co_dock_and_records_the_parameter(tmp_path):
    """EC2: "With `co_dock` true they pass all four"; the Session records `co_dock` like
    `parallel`, so a Revision shows it."""
    session = _session(tmp_path, protein_id="1ABC", ligand_ids=["NAD"], **BOX)

    changed = session.change_parameters({"ligand_ids": ["ATP", "ATP"], "co_dock": True})

    latest = session.state_manager.load_latest_parameters()
    assert latest["ligand_ids"] == ["ATP", "ATP"] and latest["co_dock"] is True
    assert {"ligand_ids", "co_dock"} <= set(changed)


def test_the_session_refuses_co_dock_beside_a_folder_and_writes_no_revision(tmp_path):
    """EC3 in the Session: the folder refusal is the same one rule."""
    session = _session(tmp_path, protein_id="1ABC", ligand_folder="/data/ligs", **BOX)
    sm = session.state_manager
    before = sm.list_revisions()

    with pytest.raises(_rules().SourceError) as raised:
        session.change_parameters({"co_dock": True})

    assert "folder" in str(raised.value) and sm.list_revisions() == before


# ---------------------------------------------------------------------------
# Step 1
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("held_by", ["workflow", "job"])
@pytest.mark.parametrize("off", CO_DOCK_OFF)
def test_step_1_refuses_a_repeat_without_co_dock_and_calls_no_tool(off, held_by, tmp_path):
    """EC2: Step 1 is the fourth place; "no tool is called", nothing is downloaded."""
    parameters = {**TWICE, **BOX, **off}
    orchestrator = WorkflowOrchestrator(output_base=str(tmp_path), on_message=lambda _m: None)
    orchestrator.call_mcp_tool = Mock(side_effect=AssertionError("no tool may be called"))
    sm, given = None, parameters
    if held_by == "job":
        sm = WorkflowStateManager(tmp_path / "job_x")
        sm.save_parameters_checkpoint(parameters, source="initial_parse")
        given = {"protein_id": "1ABC", "ligand_ids": ["NAD"], **BOX}

    results = orchestrator.execute_workflow(
        {"services": list(STEPS), "parameters": given}, job_id="job_x", state_manager=sm
    )

    assert results["status"] == "failed" and results["services_executed"] == []
    assert len(results["errors"]) == 1 and "co-dock" in results["errors"][0]
    assert orchestrator.call_mcp_tool.call_count == 0
    [job] = job_folders(tmp_path)
    assert [p for p in (job / "local").rglob("*") if p.is_file()] == []


def test_step_1_refuses_co_dock_beside_a_folder_and_calls_no_tool(tmp_path):
    """EC3: the folder refusal reaches Step 1 too."""
    orchestrator = WorkflowOrchestrator(output_base=str(tmp_path), on_message=lambda _m: None)
    orchestrator.call_mcp_tool = Mock(side_effect=AssertionError("no tool may be called"))

    results = orchestrator.execute_workflow(
        {"services": list(STEPS),
         "parameters": {**PROTEIN, "ligand_folder": "/data/ligs", "co_dock": True, **BOX}},
        job_id="job_x",
    )

    assert results["status"] == "failed" and results["services_executed"] == []
    assert len(results["errors"]) == 1 and "folder" in results["errors"][0]
    assert orchestrator.call_mcp_tool.call_count == 0
