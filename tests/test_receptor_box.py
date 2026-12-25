"""The box-against-receptor rule: which receptor atoms a Docking box holds, and where the
runner reads the receptor's atoms from."""

from __future__ import annotations

from pathlib import Path

import pytest

from common.docking_box import box_holds_any
from common.receptor_files import prepared_pdb_path, receptor_atoms


def _atom(x: float, y: float, z: float) -> str:
    return f"ATOM      1  CA  ALA A   1    {x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00           C\n"


@pytest.mark.parametrize("coords, holds", [
    ([(0.0, 0.0, 0.0)], True),
    ([(10.0, 0.0, 0.0)], True),          # on the high face
    ([(10.001, 0.0, 0.0)], False),
    ([(-10.0, 0.0, 0.0)], True),         # on the low face
    ([(-10.001, 0.0, 0.0)], False),
    ([(-20.0, 0.0, 0.0)], False),        # half a box-size beyond the low face
    ([(50.0, 50.0, 50.0), (-9.0, 9.0, -9.0)], True),
    ([], False),
])
def test_a_box_holds_an_atom_inside_it_or_on_its_faces(coords, holds):
    assert box_holds_any((0.0, 0.0, 0.0), (20.0, 20.0, 20.0), coords) is holds


def test_the_prepared_pdb_is_named_beside_the_pdbqt():
    assert prepared_pdb_path("/w/rec.pdbqt") == "/w/rec_prepared.pdb"
    assert prepared_pdb_path("/w/rec") == "/w/rec_prepared.pdb"


def test_the_receptors_atoms_come_from_the_prepared_pdb_when_there_is_one(tmp_path):
    pdbqt = tmp_path / "rec.pdbqt"
    pdbqt.write_text(_atom(1, 2, 3), encoding="utf-8")
    Path(prepared_pdb_path(str(pdbqt))).write_text(_atom(4, 5, 6), encoding="utf-8")

    assert receptor_atoms(str(pdbqt)) == [(4.0, 5.0, 6.0)]


def test_without_a_prepared_pdb_the_pdbqt_is_read(tmp_path):
    pdbqt = tmp_path / "rec.pdbqt"
    pdbqt.write_text(_atom(1, 2, 3) + "HETATM    2  O   HOH A   2       9.000   9.000   9.000\n",
                     encoding="utf-8")

    assert receptor_atoms(str(pdbqt)) == [(1.0, 2.0, 3.0)]


@pytest.mark.parametrize("text", [None, "", "ATOM\n", "X\n"])
def test_a_receptor_that_cannot_be_read_has_no_atoms(tmp_path, text):
    pdbqt = tmp_path / "rec.pdbqt"
    if text is not None:
        pdbqt.write_text(text, encoding="utf-8")

    assert receptor_atoms(str(pdbqt)) == []


def test_a_byte_that_is_not_utf_8_does_not_hide_the_receptors_atoms(tmp_path):
    """A prepared receptor carrying a stray non-UTF-8 byte still yields its atoms: the
    undecodable byte is replaced, not raised over, so the box check still sees the receptor."""
    pdbqt = tmp_path / "rec.pdbqt"
    pdbqt.write_bytes(b"REMARK  \xff\n" + _atom(1, 2, 3).encode("utf-8"))

    assert receptor_atoms(str(pdbqt)) == [(1.0, 2.0, 3.0)]
