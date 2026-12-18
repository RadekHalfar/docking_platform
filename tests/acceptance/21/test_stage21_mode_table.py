"""Stage 21: `parse_mode_table` on the golden Mode tables and on the rows the old rule raised on.

Host tier, pure: the parser takes text and returns a `ModeTable`.

    python3 -m pytest tests/acceptance/21 -p no:cacheprovider
"""

from __future__ import annotations

import dataclasses
import math

import pytest
from stage21_support import (
    GOLDEN_NAMES,
    RESULT_KEYS,
    TABLES,
    as_json,
    committed,
    golden,
    golden_tables,
    table_text,
)

pytestmark = pytest.mark.acceptance


def _parse(text):
    from services.moldina_runner.pose_table import parse_mode_table

    return parse_mode_table(text)


# ---------------------------------------------------------------------------
# EC2: the golden set
# ---------------------------------------------------------------------------

def test_the_golden_set_covers_the_shapes_the_stage_names():
    """EC2: "Golden fixtures cover a normal PSO table, a zero-mode output, a truncated table and a
    Vina-mode table, and each fixture's expected parse is committed." The `-0.0` table is the
    Scope's "locale oddity" seen in the owner's logs."""
    tables = golden_tables()
    covered = {shape for table in tables for shape in table.covers}

    assert {"normal_pso", "zero_modes", "truncated", "vina_mode", "negative_zero"} <= covered, covered
    for table in tables:
        assert (TABLES / f"{table.name}.stdout").is_file(), table.name
        assert list(table.expected) == RESULT_KEYS, (table.name, list(table.expected))


def test_the_golden_inputs_keep_lf_line_endings():
    """EC2/EC3: the parser's input is compared byte for byte, so a checkout that turned the
    fixtures into CRLF would change what is parsed (the repo is cloned with
    `core.autocrlf=true`; the fixture folder's own `.gitattributes` is `* text eol=lf`)."""
    with_cr = [table.name for table in golden_tables() if "\r" in table.stdout]

    assert with_cr == [], f"fixtures with a carriage return: {with_cr}"


# ---------------------------------------------------------------------------
# EC3 (the new side): byte-identical results
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", GOLDEN_NAMES)
def test_each_golden_table_gives_its_committed_result_byte_for_byte(name):
    """EC3: "The new parser's `as_result()` gives byte-identical JSON" to the parse recorded
    before the stage."""
    table = golden(name)

    result = _parse(table.stdout).as_result()

    assert list(result) == RESULT_KEYS
    assert as_json(result) == committed(table)


@pytest.mark.parametrize("name", GOLDEN_NAMES)
def test_each_golden_table_reports_truncation_as_promised(name):
    """Fork 1 / EC3: `truncated` is set when the table header was seen but its end was not, and
    it is the one difference `as_result()` does not show. Only the table cut inside a row is
    truncated; an empty output and one cut off before the header are not."""
    table = golden(name)

    assert _parse(table.stdout).truncated is table.truncated


@pytest.mark.parametrize("name", GOLDEN_NAMES)
def test_the_mode_table_holds_typed_modes_in_table_order(name):
    """Public interface: `ModeTable.modes` is a tuple of `Mode` (`mode: int`, `affinity`,
    `rmsd_lb`, `rmsd_ub`: float), in the order of the table's rows; `best_affinity` is the first
    mode's Affinity, or None."""
    from services.moldina_runner.pose_table import Mode

    table = golden(name)
    parsed = _parse(table.stdout)

    assert isinstance(parsed.modes, tuple)
    assert all(isinstance(mode, Mode) for mode in parsed.modes)
    assert [type(mode.mode) for mode in parsed.modes] == [int] * len(parsed.modes)
    assert [(mode.mode, mode.affinity, mode.rmsd_lb, mode.rmsd_ub) for mode in parsed.modes] == [
        (row["mode"], row["affinity"], row["rmsd_lb"], row["rmsd_ub"]) for row in table.expected["modes"]
    ]
    assert all(isinstance(value, float) for mode in parsed.modes
               for value in (mode.affinity, mode.rmsd_lb, mode.rmsd_ub))
    expected_best = table.expected["best_affinity"]
    assert parsed.best_affinity == expected_best
    assert (parsed.best_affinity is None) is (expected_best is None)


def test_negative_zero_keeps_its_sign():
    """The owner's `-0.0` tables (75 of 8,861 logs): mode 1 stays `-0.0`, the rest `0.0`."""
    parsed = _parse(golden("pso_negative_zero").stdout)

    assert math.copysign(1.0, parsed.best_affinity) == -1.0
    assert math.copysign(1.0, parsed.modes[1].affinity) == 1.0


def test_the_mode_table_is_frozen():
    """Public interface: `ModeTable` and `Mode` are frozen dataclasses."""
    parsed = _parse(golden("pso_aea4fd5").stdout)

    with pytest.raises(dataclasses.FrozenInstanceError):
        parsed.truncated = True  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        parsed.modes[0].affinity = 0.0  # type: ignore[misc]


@pytest.mark.parametrize("text", [None, ""], ids=["none", "empty"])
def test_no_text_is_an_empty_table(text):
    """`parse_mode_table(text: Optional[str])`: no output is no modes, no best Affinity and no
    truncation, with today's result keys."""
    parsed = _parse(text)

    assert parsed.modes == ()
    assert parsed.best_affinity is None
    assert parsed.truncated is False
    assert parsed.as_result() == {"modes": [], "best_affinity": None, "num_modes_found": 0}


# ---------------------------------------------------------------------------
# EC5: a row that matches the pattern but is not numbers
# ---------------------------------------------------------------------------

GOOD_ROWS = ("   1         -4.9      0.000      0.000", "   2         -4.8     16.704     18.577")
AFTER_ROW = "   4         -4.0      6.800     10.700"


@pytest.mark.parametrize("bad_row", [
    "   3          -      0.000      0.000",
    "   3        1-2      0.000      0.000",
    "   3       -4.5        1-2      0.000",
], ids=["dash-affinity", "range-affinity", "range-rmsd"])
def test_a_row_that_is_not_numbers_ends_the_table_and_sets_truncated(bad_row):
    """EC5: "A row that matches the pattern but does not parse as numbers no longer raises. It
    ends the table, and `truncated` is set." (Before the stage `float()` raised ValueError on
    each of these rows.) The rows above it are kept; the row below it is not read."""
    parsed = _parse(table_text(*GOOD_ROWS, bad_row, AFTER_ROW, after="\n"))

    assert parsed.truncated is True
    assert [mode.mode for mode in parsed.modes] == [1, 2]
    assert parsed.as_result() == {
        "modes": [
            {"mode": 1, "affinity": -4.9, "rmsd_lb": 0.0, "rmsd_ub": 0.0},
            {"mode": 2, "affinity": -4.8, "rmsd_lb": 16.704, "rmsd_ub": 18.577},
        ],
        "best_affinity": -4.9,
        "num_modes_found": 2,
    }


def test_a_first_row_that_is_not_numbers_leaves_an_empty_truncated_table():
    """EC5 at the edge: the bad row is the first one, so no mode is read and the table is
    reported truncated rather than raising."""
    parsed = _parse(table_text("   1          -      0.000      0.000", *GOOD_ROWS, after="\n"))

    assert parsed.truncated is True
    assert parsed.modes == ()
    assert parsed.as_result()["num_modes_found"] == 0
