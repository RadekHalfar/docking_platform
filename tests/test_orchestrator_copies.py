"""The orchestrator's handling of copies of a ligand: each distinct input is fetched and
prepared once, and the dock call gets one prepared path per copy."""

from services.llm_orchestrator.orchestrator import distinct_ligand_ids, prepared_per_copy


def test_distinct_ids_keep_the_first_spelling_in_first_appearance_order():
    assert distinct_ligand_ids(["HEM", "ATP", " atp ", "hem", "NAD"]) == ["HEM", "ATP", "NAD"]


def test_distinct_ids_of_a_list_without_repeats_is_the_list():
    assert distinct_ligand_ids(["ATP", "HEM"]) == ["ATP", "HEM"]


def test_each_copy_gets_the_prepared_path_of_its_input():
    entries = [
        {"input_path": "/d/ATP.sdf", "pdbqt_path": "/p/ATP.pdbqt"},
        {"input_path": "/d/HEM.sdf", "pdbqt_path": "/p/HEM.pdbqt"},
    ]

    paths = prepared_per_copy(["/d/ATP.sdf", "/d/ATP.sdf", "/d/HEM.sdf"], entries)

    assert paths == ["/p/ATP.pdbqt", "/p/ATP.pdbqt", "/p/HEM.pdbqt"]


def test_an_input_that_failed_to_prepare_has_no_copy():
    entries = [{"input_path": "/d/HEM.sdf", "pdbqt_path": "/p/HEM.pdbqt"}]

    assert prepared_per_copy(["/d/ATP.sdf", "/d/ATP.sdf", "/d/HEM.sdf"], entries) == ["/p/HEM.pdbqt"]


def test_a_multi_molecule_input_keeps_every_molecule_it_expanded_into():
    """One SDF of several molecules prepares into several entries: each is one ligand."""
    entries = [
        {"input_path": "/d/set.sdf", "pdbqt_path": "/p/a.pdbqt"},
        {"input_path": "/d/set.sdf", "pdbqt_path": "/p/b.pdbqt"},
    ]

    assert prepared_per_copy(["/d/set.sdf"], entries) == ["/p/a.pdbqt", "/p/b.pdbqt"]


def test_entries_without_an_input_path_are_kept_in_order():
    """A preparer that does not report its inputs is docked as it answered."""
    entries = [{"pdbqt_path": "/p/a.pdbqt"}, {"pdbqt_path": "/p/b.pdbqt"}, {"pdbqt_path": None}]

    assert prepared_per_copy(["/d/a.sdf", "/d/b.sdf"], entries) == ["/p/a.pdbqt", "/p/b.pdbqt"]
