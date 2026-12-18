"""What the Mode table parser returns today, pinned on real Moldina output (Stage 21, EC3).

Each golden table in `mode_tables/` (the owner's real logs, plus one cut inside a row) was
parsed by the pre-stage parser, `MoldinaRunner._parse_moldina_stdout`, and the result committed
next to it. Stage 21 replaces that parser; these tests call the new one through
`parse_mode_table(...).as_result()`, which must give the same JSON byte for byte. Its
`truncated` flag is the one allowed difference and is not part of these results.

Also pinned: the rule's quirks on the shapes a real table can take, as they are today. Not
pinned: a row that matches the pattern but is not numbers (today `float()` raises; the stage
changes that on purpose, EC5).

    python3 -m pytest tests/characterization/21 -p no:cacheprovider
"""

from __future__ import annotations

import math

import pytest
from char21_support import (
    HEADER,
    ROW_1,
    ROW_2,
    as_json,
    fixture_names,
    parse,
    recorded,
    stdout_of,
)

pytestmark = pytest.mark.acceptance

EMPTY = {"modes": [], "best_affinity": None, "num_modes_found": 0}
TWO_MODES = {
    "modes": [
        {"mode": 1, "affinity": -4.9, "rmsd_lb": 0.0, "rmsd_ub": 0.0},
        {"mode": 2, "affinity": -4.8, "rmsd_lb": 16.704, "rmsd_ub": 18.577},
    ],
    "best_affinity": -4.9,
    "num_modes_found": 2,
}


@pytest.mark.parametrize("name", fixture_names())
def test_each_real_table_parses_to_its_recorded_result_byte_for_byte(name):
    """The three result keys, serialised, equal the parse recorded before the stage."""
    assert as_json(parse(stdout_of(name))) == recorded(name)


def test_negative_zero_keeps_its_sign_and_zero_rows_are_kept():
    """A box that misses the receptor: mode 1 is `-0.0`, the rest `0.0`; all fifteen rows are
    modes (the all-zero table is a run-outcome question, not a parsing one)."""
    result = parse(stdout_of("pso_negative_zero"))

    assert math.copysign(1.0, result["best_affinity"]) == -1.0
    assert result["num_modes_found"] == 15
    assert all(mode["affinity"] == 0.0 for mode in result["modes"])


def test_vina_mode_integers_read_as_floats():
    """Monte Carlo (Vina-mode) tables print `%g`-style numbers: `0` and `21` become `0.0` and
    `21.0`; affinities keep three decimals."""
    result = parse(stdout_of("vina_monte_carlo"))

    assert result["modes"][0] == {"mode": 1, "affinity": -6.459, "rmsd_lb": 0.0, "rmsd_ub": 0.0}
    assert result["modes"][7]["rmsd_ub"] == 21.0 and isinstance(result["modes"][7]["rmsd_ub"], float)


def test_a_positive_affinity_is_a_mode_like_any_other():
    """A one-mode table with Affinity `3153119.2` is one mode, best Affinity `3153119.2`."""
    result = parse(stdout_of("pso_one_mode_positive"))

    assert result == {"modes": [{"mode": 1, "affinity": 3153119.2, "rmsd_lb": 0.0, "rmsd_ub": 0.0}],
                      "best_affinity": 3153119.2, "num_modes_found": 1}


def test_a_row_cut_short_is_dropped_and_the_rows_above_it_kept():
    """A table cut inside row 7 (three numbers, no newline): rows 1-6 are returned, silently."""
    result = parse(stdout_of("pso_cut_mid_row"))

    assert [mode["mode"] for mode in result["modes"]] == [1, 2, 3, 4, 5, 6]


@pytest.mark.parametrize("text", [None, "", "Computing Vina grid ... "],
                         ids=["none", "empty", "no-header"])
def test_no_table_is_no_modes(text):
    assert parse(text) == EMPTY


def test_number_rows_before_the_header_are_not_modes():
    """Only rows after a line holding "mode" and "affinity" count."""
    text = "Grid size  : X 20 Y 20 Z 20\n   1    2    3    4\n" + HEADER + ROW_1 + ROW_2

    assert parse(text) == TWO_MODES


def test_a_blank_line_before_the_first_row_does_not_end_the_table():
    """The table ends at a blank line only once a row has been read."""
    assert parse(HEADER + "\n" + ROW_1 + ROW_2 + "\n") == TWO_MODES


def test_the_table_ends_at_the_first_blank_line_after_a_row():
    """A second table after the blank line is not read."""
    second = HEADER + "   1         -9.0      0.000      0.000\n"

    assert parse(HEADER + ROW_1 + ROW_2 + "\n" + second) == TWO_MODES


def test_a_writing_line_ends_the_table_after_a_row():
    """`Writing output ...` after a row ends the table, as a blank line does."""
    text = HEADER + ROW_1 + ROW_2 + "Writing output ... done.\n   3         -4.5      1.000      2.000\n"

    assert parse(text) == TWO_MODES


def test_comma_decimal_rows_are_not_modes():
    """A row printed with comma decimals (a locale the owner's logs never show) does not match
    the row pattern, so it is skipped, not misread as other numbers."""
    text = HEADER + "   1         -4,9      0,000      0,000\n" + ROW_1 + ROW_2

    assert parse(text) == TWO_MODES


def test_the_header_test_ignores_case_and_lines_without_four_numbers_are_skipped():
    """The header is any line holding "mode" and "affinity" in any case; inside the table a line
    that does not start with four numbers is skipped, not an end."""
    text = HEADER.upper() + ROW_1 + "   (a remark inside the table)\n" + ROW_2

    assert parse(text) == TWO_MODES
