"""The receptor path's text steps, which need no chemistry package: the renumbering of a
deposited insertion code into a free residue number, and what each dropped-residue field reports.

    python3 -m pytest tests/test_receptor_text.py -p no:cacheprovider

`tests/test_protein_preparer.py` skips without RDKit, and these steps are plain text, so they
live here and run in the host tier.
"""

from __future__ import annotations

import pytest

from services.protein_preparer.receptor import (
    ReceptorPreparationError,
    renumber_insertion_codes,
)


def _pqr_row(serial, atom, res_name, chain, field, charge=-0.1, radius=1.8):
    """One PQR atom row in the columns pdb2pqr writes: digits in 23-26, insertion code in 27."""
    digits = field.rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    code = field[len(digits):]
    return (f"ATOM  {serial:5d} {atom:^4s} {res_name:>3s} {chain}{digits:>4s}{code:<1s}"
            f"      1.000   2.000   3.000 {charge:7.4f} {radius:6.4f}")


def _pqr(rows):
    lines = ["REMARK   1 PQR file"]
    lines += [_pqr_row(serial, *row) for serial, row in enumerate(rows, start=1)]
    return "\n".join(lines + ["TER", "END", ""])


class TestRenumberingInsertionCodes:
    """The step between pdb2pqr and Meeko: Meeko 0.8 reads the residue field with `int()`, so a
    deposited insertion code has to become a free number first, and the map back is the result."""

    def test_a_coded_residue_is_given_the_next_number_free_in_its_own_chain(self):
        """The policy the stage measured: one above the chain's largest integer field, counting
        up. Chain B's own maximum is what its coded residue is numbered from, not chain A's."""
        text = _pqr([("N", "LYS", "A", "100"), ("N", "GLY", "A", "306"),
                     ("N", "LYS", "A", "100A"), ("N", "SER", "B", "50"),
                     ("N", "SER", "B", "50A")])

        _renumbered, mapping = renumber_insertion_codes(text)

        assert mapping == {"A/100A": 307, "B/50A": 51}

    def test_two_coded_residues_of_one_chain_count_up(self):
        text = _pqr([("N", "LYS", "A", "10"), ("N", "LYS", "A", "10A"), ("N", "GLY", "A", "10B")])

        _renumbered, mapping = renumber_insertion_codes(text)

        assert mapping == {"A/10A": 11, "A/10B": 12}

    def test_a_chain_of_coded_residues_only_is_numbered_from_one(self):
        """No integer field to count from: the chain starts at 1, which collides with nothing."""
        _renumbered, mapping = renumber_insertion_codes(_pqr([("N", "LYS", "A", "5A")]))

        assert mapping == {"A/5A": 1}

    def test_text_without_an_atom_line_is_returned_unchanged(self):
        """`tests/test_protein_preparer.py` and real failures both feed header-only text through
        this path, so it must not reach for a residue field that is not there."""
        text = "REMARK   1 PQR file\nEND\n"

        assert renumber_insertion_codes(text) == (text, {})

    def test_a_renumbered_row_keeps_every_other_column(self):
        text = _pqr([("N", "LYS", "A", "1"), ("CA", "LYS", "A", "1A")])

        renumbered, _mapping = renumber_insertion_codes(text)

        before, after = text.splitlines()[2], renumbered.splitlines()[2]
        assert (before[:22], before[27:]) == (after[:22], after[27:])
        assert after[22:27] == "   2 "

    def test_windows_line_endings_survive(self):
        text = _pqr([("N", "LYS", "A", "1"), ("CA", "LYS", "A", "1A")]).replace("\n", "\r\n")

        renumbered, mapping = renumber_insertion_codes(text)

        assert mapping == {"A/1A": 2}
        assert renumbered.count("\r\n") == text.count("\r\n")

    def test_a_number_that_would_not_fit_the_field_is_refused(self):
        """Columns 23-26 hold four digits. Rather than write a corrupt field, the step says so;
        no deposited structure comes near it."""
        text = _pqr([("N", "LYS", "A", "9999"), ("N", "GLY", "A", "9999A")])

        with pytest.raises(ReceptorPreparationError, match="10000"):
            renumber_insertion_codes(text)

