"""Protein bounding-box geometry computation from raw PDB text."""
from pathlib import Path

import pytest

from common.pdb_geometry import (
    compute_protein_center_and_box,
    element_from_atom_name,
    parse_atom_coordinates,
    parse_pdb_atom_line,
)


@pytest.fixture
def fixtures_dir():
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def mini_protein_pdb(fixtures_dir):
    pdb_file = fixtures_dir / "mini_protein.pdb"
    if not pdb_file.exists():
        pytest.skip("Fixture file not available")
    return pdb_file.read_text()


# tests/fixtures/mini_protein.pdb has 4 ATOM records at
# (1,2,3), (11,2,3), (1,22,3), (1,2,33) -> min=(1,2,3), max=(11,22,33),
# plus one HETATM at (100,100,100) that must NOT affect the result.


def test_parse_atom_coordinates_excludes_hetatm(mini_protein_pdb):
    coords = parse_atom_coordinates(mini_protein_pdb)
    assert coords == [
        (1.000, 2.000, 3.000),
        (11.000, 2.000, 3.000),
        (1.000, 22.000, 3.000),
        (1.000, 2.000, 33.000),
    ]


def test_parse_atom_coordinates_skips_unparseable_lines():
    text = "ATOM  garbage line too short\nATOM  " + " " * 100 + "\n"
    assert parse_atom_coordinates(text) == []


def test_compute_protein_center_and_box_default_padding(mini_protein_pdb):
    center, box_size = compute_protein_center_and_box(mini_protein_pdb)
    assert center == [6.0, 12.0, 18.0]
    assert box_size == [11.0, 22.0, 33.0]


def test_compute_protein_center_and_box_custom_padding(mini_protein_pdb):
    center, box_size = compute_protein_center_and_box(mini_protein_pdb, padding_fraction=0.20)
    assert center == [6.0, 12.0, 18.0]
    assert box_size == [12.0, 24.0, 36.0]


def test_compute_protein_center_and_box_zero_padding(mini_protein_pdb):
    _, box_size = compute_protein_center_and_box(mini_protein_pdb, padding_fraction=0.0)
    assert box_size == [10.0, 20.0, 30.0]


def test_compute_protein_center_is_rounded_to_three_decimals():
    """Coordinates carry three decimals, so a midpoint carries four. The centre is
    rounded to three, the same width the box values are shown at."""
    pdb_text = (
        "ATOM      1  CA  ALA A   1       1.001   1.001   1.001  1.00  0.00           C\n"
        "ATOM      2  CA  ALA A   2       2.002   2.002   2.002  1.00  0.00           C\n"
    )

    center, _ = compute_protein_center_and_box(pdb_text)

    assert center == [1.501, 1.501, 1.501]


def test_compute_protein_center_and_box_empty_raises():
    with pytest.raises(ValueError, match="No ATOM records"):
        compute_protein_center_and_box("HEADER    ONLY A HETATM RECORD\nEND\n")


def test_compute_protein_center_and_box_hetatm_only_raises():
    hetatm_line = (
        "HETATM    1  O   HOH A   1       5.000   5.000   5.000  1.00  0.00           O"
    )
    with pytest.raises(ValueError, match="No ATOM records"):
        compute_protein_center_and_box(hetatm_line + "\nEND\n")


# ---------------------------------------------------------------------------
# parse_pdb_atom_line -- the shared primitive both parse_atom_coordinates()
# and protein_preparer's manual-rigid PDBQT fallback are built on.
# ---------------------------------------------------------------------------

def test_parse_pdb_atom_line_atom_record():
    line = "ATOM      1  N   ALA A   1       1.000   2.000   3.000  1.00  0.00           N"
    record = parse_pdb_atom_line(line)
    assert record.record_type == "ATOM"
    assert record.atom_name == "N"
    assert record.res_name == "ALA"
    assert record.chain == "A"
    assert record.res_num == "1"
    assert (record.x, record.y, record.z) == (1.000, 2.000, 3.000)
    assert record.element == "N"


def test_parse_pdb_atom_line_hetatm_record():
    line = "HETATM    2  O   HOH A   2     100.000 100.000 100.000  1.00  0.00           O"
    record = parse_pdb_atom_line(line)
    assert record.record_type == "HETATM"
    assert record.res_name == "HOH"


def test_parse_pdb_atom_line_non_atom_line_returns_none():
    assert parse_pdb_atom_line("REMARK   Test protein structure") is None
    assert parse_pdb_atom_line("END") is None


def test_parse_pdb_atom_line_malformed_atom_line_returns_none():
    assert parse_pdb_atom_line("ATOM  garbage line too short") is None
    assert parse_pdb_atom_line("ATOM  " + " " * 100) is None


def test_parse_pdb_atom_line_short_line_falls_back_to_atom_name_first_char():
    # No element column (line too short) -> falls back to atom_name[0].
    line = "ATOM      1  N   ALA A   1       1.000   2.000   3.000"
    record = parse_pdb_atom_line(line)
    assert record is not None
    assert record.element == "N"


class TestElementFallback:
    """R0-9: the element of an atom line when columns 77-78 do not give one.

    Two defects: a line long enough to *have* columns 77-78 but with them blank fell
    through to the empty string instead of the fallback (so the receptor writer typed every
    such atom as carbon), and the fallback itself was `atom_name[0]`, which is wrong for a
    two-letter element and for a name that starts with a digit.
    """

    @staticmethod
    def _line(atom_name: str, tail: str = "") -> str:
        body = (
            f"ATOM      1 {atom_name.ljust(4)[:4]} ALA A   1       1.000   2.000   3.000"
            "  1.00  0.00"
        )
        return body.ljust(76) + tail if tail else body

    def test_a_blank_element_column_falls_back_to_the_atom_name(self):
        """The line is long enough to have columns 77-78, but they are spaces."""
        record = parse_pdb_atom_line(self._line(" CA ", "  "))

        assert record is not None
        assert record.element == "C"

    def test_a_blank_element_column_does_not_yield_the_empty_string(self):
        record = parse_pdb_atom_line(self._line(" CB ", "  "))

        assert record.element != ""

    @pytest.mark.parametrize(
        "atom_name,expected",
        [
            ("FE  ", "FE"),
            ("ZN  ", "ZN"),
            ("CL  ", "CL"),
            ("MG  ", "MG"),
            ("CA  ", "CA"),
        ],
        ids=["iron", "zinc", "chlorine", "magnesium", "calcium"],
    )
    def test_a_two_letter_element_starting_in_column_13_keeps_both_letters(
        self, atom_name, expected
    ):
        """PDB convention: a two-letter element's name starts in column 13, so `FE` is
        iron -- not fluorine, which `atom_name[0]` returned."""
        assert parse_pdb_atom_line(self._line(atom_name)).element == expected

    @pytest.mark.parametrize(
        "atom_name,expected",
        [(" CA ", "C"), (" N  ", "N"), (" OG1", "O"), (" SD ", "S")],
        ids=["alpha-carbon", "backbone-nitrogen", "hydroxyl-oxygen", "thioether-sulfur"],
    )
    def test_a_one_letter_element_starting_in_column_14_takes_one_letter(
        self, atom_name, expected
    ):
        """`CA` in columns 14-15 is the alpha carbon, not calcium."""
        assert parse_pdb_atom_line(self._line(atom_name)).element == expected

    @pytest.mark.parametrize(
        "atom_name,expected",
        [("1HB ", "H"), ("2HB ", "H"), ("1HD1", "H"), ("3HG2", "H")],
        ids=["1HB", "2HB", "1HD1", "3HG2"],
    )
    def test_a_name_starting_with_a_digit_is_not_typed_as_that_digit(
        self, atom_name, expected
    ):
        """Hydrogen names are numbered in column 13; `atom_name[0]` returned the digit."""
        assert parse_pdb_atom_line(self._line(atom_name)).element == expected

    def test_a_filled_element_column_still_wins_over_the_atom_name(self):
        """The fallback never overrides an element the file actually states."""
        line = self._line("CA  ").ljust(76) + "CA"

        assert parse_pdb_atom_line(line).element == "CA"

    def test_a_filled_column_disagreeing_with_the_name_is_trusted(self):
        line = self._line(" CA ").ljust(76) + " C"

        assert parse_pdb_atom_line(line).element == "C"


class TestElementFromAtomNameDirectly:
    """`element_from_atom_name` on its own, including inputs the fixed-column callers
    cannot produce. Added after mutation testing showed the padding and the digit strip
    were unpinned."""

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("FE  ", "FE"),
            (" CA ", "C"),
            ("1HB ", "H"),
            ("N   ", "N"),
            ("XE  ", "XE"),
            (" SE ", "S"),
        ],
        ids=["iron", "alpha-carbon", "numbered-hydrogen", "nitrogen", "xenon", "selenium-indented"],
    )
    def test_a_full_four_column_field(self, raw, expected):
        assert element_from_atom_name(raw) == expected

    @pytest.mark.parametrize(
        "raw,expected",
        [("CA", "CA"), ("FE", "FE"), ("N", "N"), ("C", "C")],
        ids=["calcium", "iron", "nitrogen", "carbon"],
    )
    def test_a_short_field_is_padded_on_the_right_not_the_left(self, raw, expected):
        """Padding side decides the answer: left-padding `CA` would indent it into the
        one-letter-element column and read calcium as the alpha carbon."""
        assert element_from_atom_name(raw) == expected

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("HD21", "H"),
            ("HE22", "H"),
            ("HH11", "H"),
            ("HG11", "H"),
            ("2HD2", "H"),
            ("CD11", "C"),
            ("HD2 ", "H"),
            ("HG  ", "HG"),
        ],
        ids=["asn-hd21", "gln-he22", "arg-hh11", "val-hg11", "numbered-four-column",
             "four-column-carbon", "not-an-element-pair", "mercury"],
    )
    def test_a_name_filling_column_13_is_a_one_letter_element_unless_it_is_a_real_pair(
        self, raw, expected
    ):
        """A four-character name fills columns 13-16 with a one-letter element (`HD21` is
        a hydrogen, not "HD"); a two-letter reading is kept only when it is a real element."""
        assert element_from_atom_name(raw) == expected

    def test_an_all_digit_name_falls_back_to_its_first_character(self):
        assert element_from_atom_name("12  ") == "1"

    def test_an_empty_field_yields_the_empty_string(self):
        assert element_from_atom_name("    ") == ""
        assert element_from_atom_name("") == ""


class TestAtomNameColumns:
    """`atom_name` spans columns 13-16, so a name starting in column 13 keeps its first
    character -- mutation testing found no test pinned this."""

    def test_a_name_starting_in_column_13_is_not_truncated(self):
        line = (
            "ATOM      1 1HB  ALA A   1       1.000   2.000   3.000  1.00  0.00           H"
        )

        assert parse_pdb_atom_line(line).atom_name == "1HB"

    def test_a_four_character_name_is_kept_whole(self):
        line = (
            "ATOM      1 1HD1 ILE A   1       1.000   2.000   3.000  1.00  0.00           H"
        )

        assert parse_pdb_atom_line(line).atom_name == "1HD1"


class TestFixedColumnBoundaries:
    """The residue-number and coordinate columns, pinned where a neighbouring column is
    filled: with blanks on both sides a slice one column too wide or too narrow reads the
    same value, so only a packed line tells the boundaries apart."""

    def test_a_four_digit_residue_number_keeps_its_first_digit(self):
        """Residue numbers reach 9999, filling columns 23-26 with no leading blank."""
        line = (
            "ATOM      1  CA  ALA A1234       1.000   2.000   3.000  1.00  0.00           C"
        )

        assert parse_pdb_atom_line(line).res_num == "1234"

    def test_an_insertion_code_is_not_read_as_part_of_the_residue_number(self):
        """Column 27 is the insertion code: trypsin's 184A is residue 184, not "184A"."""
        line = (
            "ATOM      1  CA  GLY A 184A      1.000   2.000   3.000  1.00  0.00           C"
        )

        assert parse_pdb_atom_line(line).res_num == "184"

    def test_an_alternate_location_is_not_read_as_part_of_the_atom_name(self):
        """Column 17 is the alternate-location indicator, not the name's fifth column."""
        line = (
            "ATOM      1  CA ALA  A   1       1.000   2.000   3.000  1.00  0.00           C"
        )

        assert parse_pdb_atom_line(line).atom_name == "CA"

    def test_a_negative_coordinate_keeps_the_sign_in_column_31(self):
        line = (
            "ATOM      1  CA  ALA A   1    -123.456   2.000   3.000  1.00  0.00           C"
        )

        assert parse_pdb_atom_line(line).x == pytest.approx(-123.456)

    def test_coordinates_written_without_a_separating_blank_stay_apart(self):
        """Wide values fill all eight columns, so x, y and z touch. A slice that reaches
        into the next field cannot parse as a number, and the record would be dropped."""
        line = (
            "ATOM      1  CA  ALA A   1    -123.456-123.456-123.456  1.00  0.00           C"
        )
        record = parse_pdb_atom_line(line)

        assert record is not None
        assert (record.x, record.y, record.z) == pytest.approx((-123.456, -123.456, -123.456))


class TestElementColumnBoundaries:
    """Columns 77-78 only. Columns 79-80 are the formal charge, and a line can end
    anywhere. Both pinned after mutation testing found the slice width and the length
    guard unexercised."""

    def test_a_formal_charge_in_columns_79_80_is_not_read_as_the_element(self):
        """A metal ion is written `FE` in 77-78 and `2+` in 79-80."""
        line = (
            "HETATM    1 FE    FE A 101       1.000   2.000   3.000  1.00  0.00          FE2+"
        )

        assert parse_pdb_atom_line(line).element == "FE"

    @pytest.mark.parametrize("length", [55, 66, 76, 77, 78])
    def test_a_line_ending_before_or_inside_the_element_columns_falls_back(self, length):
        """Truncated at any of these points there is no usable element field, so the atom
        name decides -- and nothing raises."""
        full = (
            "ATOM      1  CA  ALA A   1       1.000   2.000   3.000  1.00  0.00           C"
        )
        record = parse_pdb_atom_line(full[:length])

        assert record is not None
        assert record.element == "C"

    def test_a_blank_element_field_on_a_full_length_line_falls_back(self):
        line = (
            "ATOM      1  SD  MET A   1       1.000   2.000   3.000  1.00  0.00            "
        )

        assert parse_pdb_atom_line(line).element == "S"
