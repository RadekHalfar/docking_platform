"""Stage 2 characterisation — `common/pdb_geometry` as it behaves today.

Pinned before the stage changes the element fallback, so "behaviour unchanged" has a
definition. Run on the host:

    python3 -m pytest tests/characterization/2 -p no:cacheprovider

Deliberately **not** pinned (the defects this stage fixes, R0-9 and R0-54):

* the element of a long line whose columns 77-78 are blank (today: the empty string, so
  `protein_preparer` types N, O and S as `C`);
* how the element is derived from an atom name when the columns are missing, for names
  where `atom_name[0]` is not the element (`1HB`, `FE`).

Measured against the code at `stage-2-start` in `mcp-protein-preparer:stage1`, 2026-12-02.
"""

from __future__ import annotations

import pytest

from common.pdb_geometry import (
    DEFAULT_PADDING_FRACTION,
    compute_protein_center_and_box,
    parse_atom_coordinates,
    parse_pdb_atom_line,
)

#: Columns 1-80 of a conforming ATOM line, element column filled.
ATOM_LINE = "ATOM      1  N   ALA A   1       1.000   2.000   3.000  1.00  0.00           N"
HETATM_LINE = "HETATM 2001  O   HOH B 101     100.000 100.000 100.000  1.00  0.00           O"


# ---------------------------------------------------------------------------
# parse_pdb_atom_line — the one definition of "read a PDB atom line"
# ---------------------------------------------------------------------------

def test_every_field_of_a_conforming_atom_line_is_read_from_its_fixed_columns():
    record = parse_pdb_atom_line(ATOM_LINE)

    assert record.record_type == "ATOM"
    assert record.atom_name == "N"
    assert record.res_name == "ALA"
    assert record.chain == "A"
    assert record.res_num == "1"
    assert (record.x, record.y, record.z) == (1.0, 2.0, 3.0)
    assert record.element == "N"


def test_a_hetatm_line_keeps_its_record_type_and_its_own_chain_and_number():
    record = parse_pdb_atom_line(HETATM_LINE)

    assert record.record_type == "HETATM"
    assert (record.res_name, record.chain, record.res_num) == ("HOH", "B", "101")
    assert record.element == "O"


@pytest.mark.parametrize(
    "line",
    [
        "REMARK   a comment",
        "END",
        "",
        "TER    2002      HOH B 101",
        "ANISOU    1  N   ALA A   1     1000   1000   1000",
    ],
    ids=["remark", "end", "empty", "ter", "anisou"],
)
def test_a_line_that_is_not_an_atom_record_is_skipped(line):
    assert parse_pdb_atom_line(line) is None


@pytest.mark.parametrize(
    "line",
    [
        "ATOM  garbage line too short",
        "ATOM  " + " " * 100,
        "ATOM      1  N   ALA A   1       x.xxx   2.000   3.000",
        "HETATM",
    ],
    ids=["too-short", "all-spaces", "non-numeric-coordinate", "prefix-only"],
)
def test_a_line_that_starts_like_an_atom_but_does_not_parse_is_skipped_not_raised(line):
    """Stray non-conforming lines are common in real files, so callers skip them."""
    assert parse_pdb_atom_line(line) is None


@pytest.mark.parametrize(
    "columns_77_78,expected",
    [("           N", "N"), ("          FE", "FE"), ("          Cl", "Cl")],
    ids=["one-letter", "two-letter-upper", "mixed-case"],
)
def test_a_filled_element_column_is_read_and_stripped(columns_77_78, expected):
    line = ATOM_LINE[:66] + columns_77_78

    assert parse_pdb_atom_line(line).element == expected


@pytest.mark.parametrize(
    "atom_name,expected",
    [("N   ", "N"), (" CA ", "C")],
    ids=["backbone-nitrogen", "alpha-carbon"],
)
def test_a_line_with_no_element_columns_at_all_falls_back_to_the_atom_name(atom_name, expected):
    """A line truncated after the coordinates (no columns 77-78): the element comes from
    the atom name. Only names whose element the stage's fix also derives are pinned here.
    """
    line = f"ATOM      1 {atom_name} ALA A   1       1.000   2.000   3.000"

    assert parse_pdb_atom_line(line).element == expected


# ---------------------------------------------------------------------------
# parse_atom_coordinates — "protein" geometry, by definition ATOM-only
# ---------------------------------------------------------------------------

def test_coordinates_come_from_atom_records_only_and_keep_file_order():
    text = "\n".join(
        [
            "REMARK  header",
            ATOM_LINE,
            HETATM_LINE,
            ATOM_LINE.replace("  1.000   2.000   3.000", " 11.000  22.000  33.000"),
            "END",
        ]
    )

    assert parse_atom_coordinates(text) == [(1.0, 2.0, 3.0), (11.0, 22.0, 33.0)]


def test_every_alternate_location_is_counted():
    """Both altlocs of one atom reach the coordinate list, so a disordered side chain
    widens the box. Unchanged by this stage."""
    text = (
        "ATOM      1  CA AALA A   1       1.000   2.000   3.000  0.50  0.00           C\n"
        "ATOM      2  CA BALA A   1      99.000  99.000  99.000  0.50  0.00           C\n"
    )

    assert parse_atom_coordinates(text) == [(1.0, 2.0, 3.0), (99.0, 99.0, 99.0)]
    assert compute_protein_center_and_box(text) == ([50.0, 50.5, 51.0], [107.8, 106.7, 105.6])


# ---------------------------------------------------------------------------
# compute_protein_center_and_box
# ---------------------------------------------------------------------------

def _box_text(*points):
    return (
        "\n".join(
            f"ATOM  {index + 1:5d}  N   ALA A   1    {x:8.3f}{y:8.3f}{z:8.3f}"
            f"  1.00  0.00           N"
            for index, (x, y, z) in enumerate(points)
        )
        + "\nEND\n"
    )


CORNERS = ((1.0, 2.0, 3.0), (11.0, 2.0, 3.0), (1.0, 22.0, 3.0), (1.0, 2.0, 33.0))


def test_the_centre_is_the_bounding_box_midpoint_not_the_atom_centroid():
    """Four atoms whose centroid (3.5, 7.0, 10.5) differs from the midpoint."""
    center, _ = compute_protein_center_and_box(_box_text(*CORNERS))

    assert center == [6.0, 12.0, 18.0]


@pytest.mark.parametrize(
    "padding,expected",
    [(None, [11.0, 22.0, 33.0]), (0.0, [10.0, 20.0, 30.0]), (0.2, [12.0, 24.0, 36.0])],
    ids=["default-10-percent", "no-padding", "20-percent"],
)
def test_the_box_is_the_extent_grown_by_the_padding_fraction(padding, expected):
    text = _box_text(*CORNERS)
    _, box = (
        compute_protein_center_and_box(text)
        if padding is None
        else compute_protein_center_and_box(text, padding_fraction=padding)
    )

    assert box == expected
    assert DEFAULT_PADDING_FRACTION == 0.10


def test_both_values_are_rounded_to_three_decimals():
    center, box = compute_protein_center_and_box(
        _box_text((0.0, 0.0, 0.0), (1.0001, 0.3337, 7.7777))
    )

    assert center == [0.5, 0.167, 3.889]
    assert box == [1.1, 0.367, 8.556]


def test_a_single_atom_gives_a_zero_sized_box_at_that_atom():
    center, box = compute_protein_center_and_box(_box_text((5.0, 6.0, 7.0)))

    assert center == [5.0, 6.0, 7.0]
    assert box == [0.0, 0.0, 0.0]


@pytest.mark.parametrize(
    "text",
    ["HEADER    nothing here\nEND\n", HETATM_LINE + "\nEND\n", ""],
    ids=["no-records", "hetatm-only", "empty"],
)
def test_a_structure_with_no_atom_records_raises_value_error(text):
    with pytest.raises(ValueError, match="No ATOM records"):
        compute_protein_center_and_box(text)
