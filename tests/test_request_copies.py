"""Copies and co-docking read from the request's own words, after the LLM's reply."""

from __future__ import annotations

import json

import pytest

from common.config import MAX_CO_DOCK_LIGANDS_BOUNDS
from services.llm_orchestrator.request_copies import read_copies


@pytest.mark.parametrize("request_text, reply_ids, ligand_ids", [
    ("Dock 6lu7 with two ATP", ["ATP"], ["ATP", "ATP"]),
    ("dock two copies of ATP into 6LU7", ["ATP"], ["ATP", "ATP"]),
    ("dock 1hsg with 2 HEM molecules together", ["HEM"], ["HEM", "HEM"]),
    ("put three ATP in one box with 6lu7", ["atp"], ["atp", "atp", "atp"]),
    ("co-dock a pair of ATP into 6LU7", ["ATP"], ["ATP", "ATP"]),
    ("dock 6lu7 with two ATP and one HEM", ["ATP", "HEM"], ["ATP", "ATP", "HEM"]),
])
def test_a_counted_ligand_the_reply_undercounted_gets_its_copies(request_text, reply_ids, ligand_ids):
    parameters = read_copies(request_text, {"ligand_ids": reply_ids})

    assert parameters["ligand_ids"] == ligand_ids
    assert parameters["co_dock"] is True


def test_a_count_written_with_wide_spacing_still_counts():
    """The count word is read whatever spacing the request used."""
    assert read_copies("dock a  pair  of ATP", {"ligand_ids": ["ATP"]})["ligand_ids"] == ["ATP", "ATP"]


def test_copies_are_inserted_beside_their_own_ligand():
    """The copies follow the ligand they belong to; the ligands after it keep their places."""
    parameters = read_copies("dock 6lu7 with two ATP, HEM and NAD", {"ligand_ids": ["ATP", "HEM", "NAD"]})

    assert parameters["ligand_ids"] == ["ATP", "ATP", "HEM", "NAD"]


def test_an_empty_ligand_list_is_left_alone():
    parameters = {"ligand_ids": [], "co_dock": False}

    assert read_copies("dock them all together", parameters) == parameters


def test_a_ligand_the_reply_dropped_stays_dropped():
    assert read_copies("dock two ATP and HEM", {"ligand_ids": ["HEM"]})["ligand_ids"] == ["HEM"]


def test_numbers_that_count_nothing_change_nothing():
    parameters = {"ligand_ids": ["HEM"], "exhaustiveness": 16}

    assert read_copies("dock HEM into 1hsg with exhaustiveness 16 at pH 6.5", parameters) == parameters


@pytest.mark.parametrize("value", [True, False])
def test_a_reply_that_already_has_the_copies_keeps_its_co_dock(value):
    parameters = {"ligand_ids": ["ATP", "ATP"], "co_dock": value}

    assert read_copies("dock 6lu7 with two ATP", parameters)["co_dock"] is value


def test_copies_the_reply_gave_without_co_dock_are_left_for_the_source_rule():
    assert "co_dock" not in read_copies("dock two ATP", {"ligand_ids": ["ATP", "ATP"]})


def test_together_co_docks_different_ligands():
    parameters = read_copies("dock ATP and HEM together in one box into 6lu7", {"ligand_ids": ["ATP", "HEM"]})

    assert parameters["co_dock"] is True


@pytest.mark.parametrize("request_text", [
    "dock 6lu7 with ATP and with HEM, each on its own",
    "screen ATP, HEM and NAD against 6LU7",
    "dock ATP and HEM separately",
])
def test_asking_for_separate_docks_turns_co_dock_off(request_text):
    assert read_copies(request_text, {"ligand_ids": ["ATP", "HEM"], "co_dock": True})["co_dock"] is False


def test_co_dock_without_copies_or_a_together_word_is_dropped_to_false():
    assert read_copies("dock ATP and HEM into 6lu7", {"ligand_ids": ["ATP", "HEM"], "co_dock": True})["co_dock"] is False


def test_a_reply_without_ligand_ids_is_left_alone():
    parameters = {"ligand_folder": "/data/ligs", "co_dock": False}

    assert read_copies("dock two of everything in /data/ligs together", parameters) == parameters


def test_the_reply_is_not_changed_in_place():
    parameters = {"ligand_ids": ["ATP"]}

    read_copies("dock two ATP", parameters)

    assert parameters == {"ligand_ids": ["ATP"]}


def test_the_parser_reads_copies_the_model_collapsed():
    from services.llm_orchestrator.llm_fake import FakeLLMClient
    from services.llm_orchestrator.workflow_llm_parser import parse_workflow_with_llm

    reply = json.dumps({"services": ["get_input_files", "dock"],
                        "parameters": {"protein_id": "6LU7", "ligand_ids": ["ATP"]}})

    parsed = parse_workflow_with_llm(FakeLLMClient([reply]), "Dock 6lu7 with two ATP")

    assert parsed["parameters"]["ligand_ids"] == ["ATP", "ATP"]
    assert parsed["parameters"]["co_dock"] is True


def test_a_count_no_configuration_could_allow_is_not_built_into_a_list():
    """A request for more copies than the largest co-dock cap any configuration allows is
    topped up to one past that largest cap, so the Tool service still refuses it naming its own
    cap, and no process allocates the list the request asked for."""
    parameters = read_copies("dock 6lu7 with 20000000 ATP", {"ligand_ids": ["ATP"]})

    assert len(parameters["ligand_ids"]) == MAX_CO_DOCK_LIGANDS_BOUNDS[1] + 1
    assert set(parameters["ligand_ids"]) == {"ATP"}
    assert parameters["co_dock"] is True


def test_a_count_inside_the_largest_cap_is_kept_whole():
    """The guard is a memory bound only: every count a configuration could allow is unchanged."""
    highest = MAX_CO_DOCK_LIGANDS_BOUNDS[1]

    parameters = read_copies(f"dock 6lu7 with {highest} ATP", {"ligand_ids": ["ATP"]})

    assert parameters["ligand_ids"] == ["ATP"] * highest
