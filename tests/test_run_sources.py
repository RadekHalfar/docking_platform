"""``run_sources``: which source Parameters may be set together, and which replaces which."""

import pytest

from services.llm_orchestrator.run_sources import RunSources, SourceError, replace_sources, resolve_sources


@pytest.mark.parametrize("parameters, message, keys", [
    (
        {"protein_id": "6LU7", "protein_file": "/d/r.pdb"},
        "Protein: both a Protein ID (6LU7) and a protein file (/d/r.pdb) are given; use one.",
        ("protein_id", "protein_file"),
    ),
    (
        {"ligand_ids": ["ATP", "HEM"], "ligand_folder": "/d/ligs"},
        "Ligands: both a ligand folder (/d/ligs) and ligand IDs (ATP, HEM) are given; use one.",
        ("ligand_folder", "ligand_ids"),
    ),
    (
        {"ligand_ids": ["ATP"], "ligand_files": ["/d/a.sdf"], "ligand_folder": "/d/ligs"},
        "Ligands: both a ligand folder (/d/ligs) and ligand files (/d/a.sdf) and ligand IDs (ATP) are given; use one.",
        ("ligand_folder", "ligand_files", "ligand_ids"),
    ),
    ({"ligand_ids": ["ATP", "HEM", " atp "]}, "Ligands: ATP is given more than once; switch co-dock on to dock copies together, or give it once.", ("ligand_ids",)),
    (
        {"ligand_ids": ["ATP", "HEM", "hem", "ATP", "atp"]},
        "Ligands: HEM, ATP are given more than once; switch co-dock on to dock copies together, or give each once.",
        ("ligand_ids",),
    ),
])
def test_what_is_refused(parameters, message, keys):
    with pytest.raises(SourceError) as raised:
        resolve_sources(parameters)
    assert str(raised.value) == message
    assert raised.value.field == message.split(":")[0]
    assert raised.value.keys == keys


def test_a_contradiction_comes_before_a_repeat():
    with pytest.raises(SourceError) as raised:
        resolve_sources({"ligand_ids": ["ATP", "ATP"], "ligand_folder": "/d"})
    assert "ligand_folder" in raised.value.keys


def test_unset_values_contradict_nothing():
    assert resolve_sources({"protein_id": "6LU7", "protein_file": " ", "ligand_folder": None, "ligand_ids": []}) == (
        RunSources(protein_id="6LU7", protein_file=None, ligand_folder=None, ligand_ids=[], ligand_files=[])
    )
    assert resolve_sources({}) == RunSources()


def test_ligand_files_and_ids_go_together_and_may_repeat_a_path():
    sources = resolve_sources({"ligand_ids": ["ATP"], "ligand_files": ["/d/ATP.sdf", "/d/ATP.sdf"]})
    assert sources.ligand_files == ["/d/ATP.sdf", "/d/ATP.sdf"] and sources.ligand_ids == ["ATP"]


def test_a_saved_list_that_is_one_string_is_one_source():
    assert resolve_sources({"ligand_ids": "ATPA"}).ligand_ids == ["ATPA"]


@pytest.mark.parametrize("current, updates, merged", [
    ({"protein_file": "/r", "ph": 7}, {"protein_id": "6lu7"}, {"protein_id": "6lu7", "ph": 7}),
    ({"protein_id": "6lu7"}, {"protein_file": "/r"}, {"protein_file": "/r"}),
    ({"ligand_ids": ["A"], "ligand_files": ["/a"]}, {"ligand_folder": "/l"}, {"ligand_folder": "/l"}),
    ({"ligand_folder": "/l"}, {"ligand_files": ["/a"]}, {"ligand_files": ["/a"]}),
    ({"ligand_ids": ["A"]}, {"ligand_files": ["/a"]}, {"ligand_ids": ["A"], "ligand_files": ["/a"]}),
    ({"protein_file": "/r"}, {"protein_id": " "}, {"protein_file": "/r", "protein_id": " "}),
    # Both sides of a contradiction in the updates stay, for resolve_sources to refuse.
    ({}, {"protein_id": "6lu7", "protein_file": "/r"}, {"protein_id": "6lu7", "protein_file": "/r"}),
])
def test_a_later_source_replaces_what_it_contradicts(current, updates, merged):
    before = dict(current)
    assert replace_sources(current, updates) == merged
    assert current == before


def test_blank_entries_are_no_source_and_spacing_makes_no_difference():
    assert resolve_sources({"ligand_ids": [" ", None, "ATP"], "ligand_files": [""]}) == RunSources(ligand_ids=["ATP"])
    with pytest.raises(SourceError, match="^Ligands: vitamin c is given more than once"):
        resolve_sources({"ligand_ids": ["vitamin  c", "Vitamin c"]})


def test_only_a_true_co_dock_lifts_the_repeat_refusal():
    """A co_dock that is not the boolean True (a string, a number) does not ask to co-dock."""
    for value in ("true", 1, "yes"):
        with pytest.raises(SourceError, match="co-dock"):
            resolve_sources({"ligand_ids": ["ATP", "ATP"], "co_dock": value})


def test_the_folder_contradiction_answers_before_the_co_dock_rule():
    """Two sources that exclude each other are the first thing named."""
    with pytest.raises(SourceError) as raised:
        resolve_sources({"ligand_ids": ["ATP"], "ligand_folder": "/l", "co_dock": True})
    assert set(raised.value.keys) == {"ligand_folder", "ligand_ids"}
