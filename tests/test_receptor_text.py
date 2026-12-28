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
    dropped_residue_ids,
    dropped_residue_names,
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
        assert after[22:27] == "    2"
        assert after[21] == "A", "the chain letter keeps the space that separates it"

    def test_a_four_digit_number_still_leaves_a_space_after_the_chain(self):
        """Meeko splits a PQR row on whitespace, so a number filling columns 23-26 would run
        into the chain letter (`LYS A4661`) and shift every field after it."""
        text = _pqr([("N", "LYS", "A", "999"), ("N", "GLY", "A", "999A")])

        renumbered, mapping = renumber_insertion_codes(text)

        assert mapping == {"A/999A": 1000}
        row = [line for line in renumbered.splitlines() if line[22:27].strip() == "1000"][0]
        assert row[21:27] == "A 1000"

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



def _pdb(rows):
    """Deposited-structure text in the same columns, for the source side of a drop."""
    lines = []
    for serial, row in enumerate(rows, start=1):
        atom, res_name, chain, field = row[:4]
        record = row[4] if len(row) > 4 else "ATOM"
        body = _pqr_row(serial, atom, res_name, chain, field)[:54]
        lines.append(record.ljust(6) + body[6:])
    return "\n".join(lines + ["TER", "END", ""])


class TestWhatTheDroppedResidueFieldsReport:
    """Both fields answer one question — which residues pdb2pqr left behind — the old one by
    name, the new one by the (chain, number, name) identity the deposited file gives."""

    SOURCE = _pdb([
        ("N", "LYS", "A", "100"),
        ("FE", "HEM", "A", "400", "HETATM"),
        ("FE", "HEM", "B", "400", "HETATM"),
        ("ZN", "ZN", "B", "500", "HETATM"),
        ("O", "HOH", "B", "900", "HETATM"),
    ])
    KEPT = _pqr([("N", "LYS", "A", "100"), ("FE", "HEM", "A", "400")])

    def test_each_dropped_residue_is_one_entry_of_chain_number_and_name(self):
        assert dropped_residue_ids(self.SOURCE, self.KEPT) == [
            {"chain": "B", "number": "400", "name": "HEM"},
            {"chain": "B", "number": "500", "name": "ZN"},
        ]

    def test_the_entries_are_ordered_by_chain_then_number(self):
        """A stable order, so a reader and a test see the same list twice."""
        source = _pdb([("N", "LYS", "B", "20"), ("N", "GLY", "A", "9"), ("N", "SER", "A", "100")])

        reported = dropped_residue_ids(source, _pqr([("N", "VAL", "C", "1")]))

        assert [(item["chain"], item["number"]) for item in reported] == [
            ("A", "9"), ("A", "100"), ("B", "20")]

    def test_a_deposited_insertion_code_is_reported_as_deposited(self):
        """The identity is the deposited one, so a dropped `100A` is not forced through int()."""
        source = _pdb([("FE", "HEM", "A", "100A", "HETATM")])

        assert dropped_residue_ids(source, _pqr([])) == [
            {"chain": "A", "number": "100A", "name": "HEM"}]

    def test_water_is_not_a_drop_in_either_field(self):
        """Dropping water is what `remove_waters` asks for, so neither field reports it."""
        source = _pdb([("N", "LYS", "A", "1"), ("O", "HOH", "A", "900", "HETATM")])
        kept = _pqr([("N", "LYS", "A", "1")])

        assert dropped_residue_ids(source, kept) == []
        assert dropped_residue_names(source, kept) == []

    def test_the_name_only_field_still_answers_sorted_names(self):
        """EC5: `dropped_residues` keeps its meaning and its readers."""
        assert dropped_residue_names(self.SOURCE, self.KEPT) == ["ZN"]
