"""`services.moldina_runner.pose_table`: Moldina's Mode table read into Modes."""

from __future__ import annotations

import pytest

from services.moldina_runner.pose_table import Mode, ModeTable, parse_mode_table

HEADER = (
    "mode |   affinity | dist from best mode\n"
    "     | (kcal/mol) | rmsd l.b.| rmsd u.b.\n"
    "-----+------------+----------+----------\n"
)
ROW_1 = "   1         -4.9      0.000      0.000\n"
ROW_2 = "   2         -4.8     16.704     18.577\n"
MODE_1 = Mode(1, -4.9, 0.0, 0.0)
MODE_2 = Mode(2, -4.8, 16.704, 18.577)


def _modes(text):
    return parse_mode_table(text).modes


def test_a_table_reads_into_modes_in_row_order():
    table = parse_mode_table("AutoDock Vina\n\n" + HEADER + ROW_1 + ROW_2 + "\n")

    assert table == ModeTable(modes=(MODE_1, MODE_2), truncated=False)
    assert table.best_affinity == -4.9


def test_as_result_gives_the_three_result_keys_in_order():
    result = parse_mode_table(HEADER + ROW_1 + ROW_2).as_result()

    assert list(result) == ["modes", "best_affinity", "num_modes_found"]
    assert result == {
        "modes": [{"mode": 1, "affinity": -4.9, "rmsd_lb": 0.0, "rmsd_ub": 0.0},
                  {"mode": 2, "affinity": -4.8, "rmsd_lb": 16.704, "rmsd_ub": 18.577}],
        "best_affinity": -4.9,
        "num_modes_found": 2,
    }
    assert list(result["modes"][0]) == ["mode", "affinity", "rmsd_lb", "rmsd_ub"]


@pytest.mark.parametrize("text", [None, "", "Computing Vina grid ... ", HEADER])
def test_no_rows_is_an_empty_table_that_is_not_truncated(text):
    table = parse_mode_table(text)

    assert table == ModeTable(modes=(), truncated=False)
    assert table.best_affinity is None
    assert table.as_result() == {"modes": [], "best_affinity": None, "num_modes_found": 0}


def test_number_rows_before_the_header_are_ignored():
    assert _modes("Grid size  : X 20 Y 20 Z 20\n   1    2    3    4\n" + HEADER + ROW_1) == (MODE_1,)


def test_numbers_alone_are_no_table():
    assert _modes("   1    2    3    4\n") == ()


def test_the_header_needs_both_words_in_any_case():
    assert _modes("mode only\n" + ROW_1) == ()
    assert _modes("affinity only\n" + ROW_1) == ()
    assert _modes("MODE | AFFINITY\n" + ROW_1) == (MODE_1,)


def test_a_blank_line_before_the_first_row_keeps_the_table_open():
    assert _modes(HEADER + "\n   \n" + ROW_1 + ROW_2) == (MODE_1, MODE_2)


def test_the_first_blank_line_after_a_row_ends_the_table():
    assert _modes(HEADER + ROW_1 + "  \n" + ROW_2) == (MODE_1,)


def test_a_writing_line_after_a_row_ends_the_table():
    assert _modes(HEADER + ROW_1 + "Writing output ... done.\n" + ROW_2) == (MODE_1,)


def test_a_writing_line_before_the_first_row_does_not_end_the_table():
    assert _modes(HEADER + "Writing nothing yet\n" + ROW_1) == (MODE_1,)


def test_a_row_holding_writing_is_read_while_no_row_is():
    """Before the first row a "Writing" line is only a line: when it starts with four numbers,
    it is a row."""
    assert _modes(HEADER + "   1  -4.9  0.000  0.000 Writing\n" + ROW_2) == (
        MODE_1, MODE_2)


def test_lines_without_four_numbers_inside_the_table_are_skipped():
    text = HEADER + ROW_1 + "   (a remark)\n   3   -4.5   1.0\n   4,0  -4,0  1,0  2,0\n" + ROW_2

    assert _modes(text) == (MODE_1, MODE_2)


def test_extra_fields_after_four_numbers_are_ignored():
    assert _modes(HEADER + "   1   -4.9   0.000   0.000   extra 7\n") == (MODE_1,)


def test_integers_read_as_floats_and_negative_zero_keeps_its_sign():
    [mode] = _modes(HEADER + "   1   -0.0   0   21\n")

    assert mode == Mode(1, -0.0, 0.0, 21.0)
    assert str(mode.affinity) == "-0.0" and isinstance(mode.rmsd_ub, float)


@pytest.mark.parametrize("bad", ["-", "1-2", "1.2.3", "."])
@pytest.mark.parametrize("column", [1, 2, 3])
def test_a_row_whose_field_is_not_a_number_ends_the_table_as_truncated(bad, column):
    fields = ["3", "-4.5", "1.000", "2.000"]
    fields[column] = bad
    text = HEADER + ROW_1 + "   " + "   ".join(fields) + "\n" + ROW_2

    assert parse_mode_table(text) == ModeTable(modes=(MODE_1,), truncated=True)


def test_a_row_cut_inside_its_numbers_at_the_end_of_the_text_is_truncated():
    assert parse_mode_table(HEADER + ROW_1 + "   2         -4.8     16.7") == ModeTable(
        modes=(MODE_1,), truncated=True)


def test_a_cut_row_needs_the_open_table():
    """After the table has ended, or before its header, a dangling number line is not a cut row."""
    assert parse_mode_table(HEADER + ROW_1 + "\n   2   -4.8").truncated is False
    assert parse_mode_table("   2   -4.8").truncated is False


def test_a_dangling_line_that_is_not_row_shaped_is_not_a_cut_row():
    assert parse_mode_table(HEADER + ROW_1 + "Writing out").truncated is False
    assert parse_mode_table(HEADER + ROW_1 + "   done").truncated is False


def test_a_complete_last_row_without_a_newline_is_a_mode():
    assert parse_mode_table(HEADER + ROW_1 + ROW_2.rstrip("\n")) == ModeTable(
        modes=(MODE_1, MODE_2), truncated=False)
