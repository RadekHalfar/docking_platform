"""Output-path allocation for a batch of receptors (`services.protein_preparer.naming`).

Pure fixed-column-free bookkeeping: no RDKit, no chemistry, so it runs on the host tier.
The seam exists because `Path(path).stem` alone let `a/1abc.pdb` and `b/1abc.pdb` write the
same `1abc.pdbqt`, the second silently overwriting the first (R0-3).
"""
from __future__ import annotations

import pytest

from services.protein_preparer.naming import allocate_output_paths


def _paths(allocations):
    return [allocation.pdbqt_path for allocation in allocations]


class TestDistinctStems:
    def test_each_distinct_stem_keeps_its_plain_name(self):
        allocations = allocate_output_paths(["/in/6LU7.pdb", "/in/1HSG.cif"], "/out")

        assert _paths(allocations) == ["/out/6LU7.pdbqt", "/out/1HSG.pdbqt"]
        assert [allocation.collided_with for allocation in allocations] == [None, None]

    def test_the_input_path_is_carried_through_unchanged(self):
        allocations = allocate_output_paths(["/in/a/6LU7.pdb"], "/out")

        assert allocations[0].input_path == "/in/a/6LU7.pdb"
        assert allocations[0].stem == "6LU7"


class TestCollisions:
    def test_the_same_stem_in_two_directories_gets_two_output_paths(self):
        allocations = allocate_output_paths(["/in/a/1abc.pdb", "/in/b/1abc.pdb"], "/out")

        assert _paths(allocations) == ["/out/1abc.pdbqt", "/out/1abc__2.pdbqt"]
        assert allocations[0].collided_with is None
        assert allocations[1].collided_with == "/in/a/1abc.pdb"

    def test_pdb_and_cif_of_the_same_stem_collide(self):
        allocations = allocate_output_paths(["/in/1abc.pdb", "/in/1abc.cif"], "/out")

        assert _paths(allocations) == ["/out/1abc.pdbqt", "/out/1abc__2.pdbqt"]
        assert allocations[1].collided_with == "/in/1abc.pdb"

    def test_a_third_copy_keeps_counting(self):
        allocations = allocate_output_paths(
            ["/a/1abc.pdb", "/b/1abc.pdb", "/c/1abc.mmcif"], "/out"
        )

        assert _paths(allocations) == [
            "/out/1abc.pdbqt",
            "/out/1abc__2.pdbqt",
            "/out/1abc__3.pdbqt",
        ]

    def test_allocation_is_deterministic_in_input_order(self):
        forward = _paths(allocate_output_paths(["/a/x.pdb", "/b/x.pdb"], "/out"))
        again = _paths(allocate_output_paths(["/a/x.pdb", "/b/x.pdb"], "/out"))

        assert forward == again

    def test_a_disambiguated_name_never_steals_a_later_plain_stem(self):
        """`1abc` twice plus a real `1abc__2` input: the explicit stem keeps its own name."""
        allocations = allocate_output_paths(
            ["/a/1abc.pdb", "/b/1abc.pdb", "/c/1abc__2.pdb"], "/out"
        )

        assert len(set(_paths(allocations))) == 3
        assert "/out/1abc__2.pdbqt" in _paths(allocations)


class TestEmptyAndOddInputs:
    def test_an_empty_batch_allocates_nothing(self):
        assert allocate_output_paths([], "/out") == []

    def test_a_stem_is_taken_from_the_filename_not_the_directory(self):
        allocations = allocate_output_paths(["/in/1abc/6LU7.pdb"], "/out")

        assert allocations[0].stem == "6LU7"

    @pytest.mark.parametrize("suffix", [".pdb", ".cif", ".mmcif", ".PDB", ".CIF"])
    def test_every_accepted_extension_yields_a_pdbqt(self, suffix):
        allocations = allocate_output_paths([f"/in/6LU7{suffix}"], "/out")

        assert allocations[0].pdbqt_path == "/out/6LU7.pdbqt"
