"""Stage 21, EC4 and EC6 at the host tier: what `MoldinaRunner` reports for each golden Mode
table, what the pose converter is handed from it, what `tools/redocking.py` reads from it, and the
log the runner writes.

The Moldina binary is the harness's stand-in (`harness.moldina_runner_printing`): it prints a
golden table's stdout, exits 0 and writes one `MODEL` per mode; everything between that and the
result is the real runner. The pose converter's RDKit/Meeko step is the harness's recording
stand-in (`harness.stubbed_ligand_preparer`); that pose *i* is tagged with mode *i* inside that
step needs RDKit and is checked in the chemistry tier (`test_stage21_pose_tags_chemistry.py`).

    python3 -m pytest tests/acceptance/21 -p no:cacheprovider
"""

from __future__ import annotations

import logging

import pytest
from stage21_support import (
    WITH_MODES,
    WITHOUT_MODES,
    as_json,
    committed,
    dock,
    golden,
    ligand_file,
    load_redocking,
    model_count,
    result_keys,
)

from tests import harness

pytestmark = pytest.mark.acceptance


def _parse(text):
    from services.moldina_runner.pose_table import parse_mode_table

    return parse_mode_table(text)


def _docked(tmp_path, name, *, stderr=""):
    table = golden(name)
    runner = harness.moldina_runner_printing(tmp_path / "runner", table.stdout, stderr=stderr,
                                             poses=len(table.expected["modes"]))
    output_dir = tmp_path / "docking_results"
    result = dock(runner, ligand_file(tmp_path / "ligands"), output_dir)
    return table, result, output_dir


# ---------------------------------------------------------------------------
# EC4: the runner's result carries the parser's modes
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", WITH_MODES)
def test_the_runners_result_carries_the_parsers_modes(tmp_path, name):
    """EC4: "the result `MoldinaRunner` writes carries the parser's `modes`" — and its
    `best_affinity` and `num_modes_found`, byte for byte the parser's `as_result()` and the
    parse recorded before the stage."""
    table, result, _ = _docked(tmp_path, name)

    assert result["status"] == "ok", result["errors"]
    [entry] = result["results"]
    assert as_json(result_keys(entry)) == as_json(_parse(table.stdout).as_result())
    assert as_json(result_keys(entry)) == committed(table)


@pytest.mark.parametrize("name", WITHOUT_MODES)
def test_an_output_without_modes_is_a_failed_ligand_not_an_empty_success(tmp_path, name):
    """EC4 for the zero-mode fixtures: the parser finds no modes, so the runner reports the
    ligand as "no poses produced (no mode table in Moldina's output)"
    (`docs/contracts/moldina-runner.md`; Stage 4's terminal states are unchanged)."""
    from common.tool_errors import MCPToolError

    with pytest.raises(MCPToolError, match=r"LIG: no poses produced \(no mode table"):
        _docked(tmp_path, name)


def test_a_truncated_table_is_still_a_success_and_is_logged(tmp_path, caplog):
    """Fork 1 (recommended): a cut-off table "is reported in `ModeTable.truncated` and logged as
    a warning, while the result keys stay as today: a partial table is still a success when it
    has one mode". The complete table it was cut from logs fewer warnings."""
    caplog.set_level(logging.WARNING)
    _docked(tmp_path / "complete", "pso_aea4fd5")
    complete_warnings = len([r for r in caplog.records if r.levelno >= logging.WARNING])
    caplog.clear()

    table, result, _ = _docked(tmp_path / "cut", "pso_cut_mid_row")
    cut_warnings = len([r for r in caplog.records if r.levelno >= logging.WARNING])

    assert result["status"] == "ok" and result["successful"] == 1
    assert as_json(result_keys(result["results"][0])) == committed(table)
    assert cut_warnings > complete_warnings, [r.getMessage() for r in caplog.records]


# ---------------------------------------------------------------------------
# EC4: the pose converter is handed that list, in order
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", WITH_MODES)
def test_the_pose_converter_is_handed_the_results_modes_in_order(tmp_path, name):
    """EC4: "`convert_docked_poses` given that result tags pose *i* with mode *i*" — host half:
    the list its tagging step receives for the ligand is the result's `modes`, unchanged and in
    order, and the converted entry counts one pose per mode."""
    table, result, _ = _docked(tmp_path, name)
    [entry] = result["results"]
    preparer = harness.stubbed_ligand_preparer(tmp_path / "preparer")

    converted = preparer.convert_docked_poses([entry], str(tmp_path / "visualization"))

    assert converted["errors"] == [] and len(converted["converted"]) == 1
    assert preparer.tagged_modes == [table.expected["modes"]]
    assert converted["converted"][0]["num_poses"] == len(table.expected["modes"])


# ---------------------------------------------------------------------------
# EC4: tools/redocking.py reads the same list
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", WITH_MODES)
def test_redocking_reads_the_same_mode_list(tmp_path, name):
    """EC4: "`tools/redocking.py` reads the same list": `pose_rmsds` takes one RMSD per pose
    and the result's mode count, and accepts the poses the dock wrote against that count
    (mode 1 first), while one pose fewer is refused."""
    redocking = load_redocking()
    _, result, _ = _docked(tmp_path, name)
    [entry] = result["results"]
    per_pose = [float(index) for index in range(model_count(entry["output_path"]))]

    first, best = redocking.pose_rmsds(per_pose, len(entry["modes"]), name)

    assert (first, best) == (0.0, 0.0)
    with pytest.raises(redocking.RedockingSetupError):
        redocking.pose_rmsds(per_pose[:-1], len(entry["modes"]), name)


# ---------------------------------------------------------------------------
# EC6: the log the runner writes stays as the job-folder contract describes it
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["pso_aea4fd5", "vina_monte_carlo", "pso_cut_mid_row"])
def test_the_runner_log_keeps_the_contracts_framing(tmp_path, name):
    """EC6: "`docs/contracts/job-folder.md`'s description of `*_moldina_output.log` stays true":
    `=== STDOUT ===`, the binary's stdout, a blank line, `=== STDERR ===` and its stderr; the
    stdout read back from the log parses to the result's modes."""
    stderr = "WARNING: Search space volume is greater than 27000 Angstrom^3 (See FAQ)\n"
    table, result, output_dir = _docked(tmp_path, name, stderr=stderr)

    log = (output_dir / "LIG_moldina_output.log").read_text(encoding="utf-8")

    assert log == "=== STDOUT ===\n" + table.stdout + "\n\n=== STDERR ===\n" + stderr
    stdout = log[len("=== STDOUT ===\n"):log.index("\n\n=== STDERR ===\n")]
    assert as_json(_parse(stdout).as_result()) == as_json(result_keys(result["results"][0]))
