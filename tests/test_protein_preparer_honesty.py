"""What a receptor result says about the parameters it could not honour, and what it dropped.

Host tier: the two rules are pure functions over the request and the residue names, so they run
without RDKit or pdb2pqr. That they reach a real result is checked in the chemistry tier
(`tests/test_protein_preparer.py::TestTheResultSaysWhatWasNotHonoured`).

What this seam catches: a parameter the receptor path ignores without a warning, a dropped
cofactor nobody is told about, and the fallback reporting no drops while it removed some.
What it misses: whether pdb2pqr really drops the residues the PQR lacks (the chemistry tier).
"""
from __future__ import annotations

from services.protein_preparer import fallback_dropped_residue_names
from services.protein_preparer.receptor import unhonoured_request_warnings


def _warnings(**overrides):
    request = dict(add_hydrogens=True, remove_heteroatoms=False, keep_residues=None, dropped=[])
    request.update(overrides)
    return unhonoured_request_warnings(**request)


class TestAddHydrogens:
    def test_asking_for_no_hydrogens_is_reported_as_not_honoured(self):
        warnings = _warnings(add_hydrogens=False)
        assert len(warnings) == 1
        assert "add_hydrogens" in warnings[0]
        assert "not honoured" in warnings[0]

    def test_the_default_request_is_honoured_and_says_nothing(self):
        assert _warnings() == []


class TestDroppedResidues:
    def test_a_dropped_cofactor_is_named_when_heteroatoms_were_meant_to_stay(self):
        warnings = _warnings(dropped=["HEM", "ZN"])
        assert len(warnings) == 1
        assert "HEM" in warnings[0] and "ZN" in warnings[0]

    def test_no_warning_when_the_caller_asked_for_heteroatoms_to_go(self):
        assert _warnings(remove_heteroatoms=True, dropped=["HEM"]) == []

    def test_a_keep_residues_request_gets_one_warning_not_two(self):
        warnings = _warnings(keep_residues=["HEM"], dropped=["HEM", "ZN"])
        assert len(warnings) == 1
        assert "keep_residues" in warnings[0]

    def test_nothing_dropped_says_nothing(self):
        assert _warnings(dropped=[]) == []


SOURCE = """\
ATOM      1  N   ALA A   1       0.000   0.000   0.000  1.00  0.00           N
HETATM    2 ZN    ZN A 101       1.000   0.000   0.000  1.00  0.00          ZN
HETATM    3  FE  HEM A 102       2.000   0.000   0.000  1.00  0.00          FE
HETATM    4  O   HOH A 201       3.000   0.000   0.000  1.00  0.00           O
HETATM    5  O   DOD A 202       4.000   0.000   0.000  1.00  0.00           O
END
"""


class TestFallbackDroppedResidues:
    def test_removing_heteroatoms_names_every_non_water_hetero_residue(self):
        assert fallback_dropped_residue_names(SOURCE, True, None) == ["HEM", "ZN"]

    def test_kept_residues_are_not_reported_as_dropped(self):
        assert fallback_dropped_residue_names(SOURCE, True, ["HEM"]) == ["ZN"]

    def test_keeping_heteroatoms_drops_nothing(self):
        assert fallback_dropped_residue_names(SOURCE, False, None) == []
