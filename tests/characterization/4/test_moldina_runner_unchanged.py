"""What `services/moldina_runner` does today, pinned at its public interface (exit criterion 9).

Everything the stage changes is left out: the per-run file *names*, the progress file's states,
and the defects R0-23 to R0-26. What is pinned here is the rest of `run_moldina_docking` — the
command line it builds, the parameter clamps, the result's keys and ordering, the per-ligand
log and output files, the stop protocol's observable effect and the error for an unknown
algorithm.

    python3 -m pytest tests/characterization/4 -p no:cacheprovider
"""

from __future__ import annotations

from pathlib import Path

import pytest
from char4_support import (
    BOX_CENTRE,
    BOX_SIZE,
    DEFAULT_AFFINITY,
    FakeMoldina,
    dock,
    fake_moldina,
    flag_values,
    make_ligands,
    make_runner,
    mode_table,
)

# ---------------------------------------------------------------------------
# The command line
#
# Both checks read the invocation as flags and their values (`flag_values`), not as one argv
# list: the promise is that PSO mode carries `--population N` and the switch `--search_alg_PSO`
# while Vina mode carries neither, and that each shared flag carries the value the caller asked
# for. Where in the line a flag sits, and whether some later stage adds another flag beside
# these, is structure, not the behaviour these names pin.
# ---------------------------------------------------------------------------

#: The shared flags both modes carry, with the values of the calls below. `--cpu` differs
#: between the two, so each check names its own.
SHARED_FLAGS = [
    ("--receptor", "/r.pdbqt"),
    ("--ligand", "/l.pdbqt"),
    ("--config", "/c.txt"),
    ("--out", "/o.pdbqt"),
    ("--exhaustiveness", "8"),
    ("--num_modes", "15"),
    ("--energy_range", "100.0"),
]


def test_the_pso_command_carries_population_and_the_search_flag():
    """PSO mode ("moldina") passes `--population N` and the valueless `--search_alg_PSO`,
    beside the shared flags, each carrying the value the caller asked for."""
    from services.moldina_runner import _build_docking_command

    cmd = _build_docking_command(
        "/usr/local/bin/moldina", "/r.pdbqt", "/l.pdbqt", "/c.txt", "/o.pdbqt",
        algorithm="moldina", cpu=2, population=500, exhaustiveness=8, num_modes=15,
        energy_range=100.0,
    )

    assert cmd[0] == "/usr/local/bin/moldina", cmd
    flags = flag_values(cmd)
    assert flags.get("--population") == ["500"], cmd
    assert flags.get("--search_alg_PSO") == [], cmd
    for flag, value in SHARED_FLAGS + [("--cpu", "2")]:
        assert flags.get(flag) == [value], (flag, cmd)


def test_the_vina_command_omits_the_pso_flags():
    """Vina mode carries the same shared flags with the same values, and neither
    `--population` nor `--search_alg_PSO`."""
    from services.moldina_runner import _build_docking_command

    cmd = _build_docking_command(
        "/usr/local/bin/moldina", "/r.pdbqt", "/l.pdbqt", "/c.txt", "/o.pdbqt",
        algorithm="vina", cpu=1, population=500, exhaustiveness=8, num_modes=15,
        energy_range=100.0,
    )

    assert "--population" not in cmd and "--search_alg_PSO" not in cmd, cmd
    assert cmd[0] == "/usr/local/bin/moldina", cmd
    flags = flag_values(cmd)
    for flag, value in SHARED_FLAGS + [("--cpu", "1")]:
        assert flags.get(flag) == [value], (flag, cmd)


@pytest.mark.parametrize(
    "requested,expected",
    [
        ((1, 1, 0, 0, 0.0), (1, 5, 1, 1, 0.1)),
        ((1, 10_000, 1_000, 1_000, 10_000.0), (1, 5000, 64, 50, 1000.0)),
        ((1, 500, 8, 15, 100.0), (1, 500, 8, 15, 100.0)),
    ],
)
def test_numeric_parameters_are_clamped_not_rejected(requested, expected):
    """Out-of-range numbers are clamped to the documented bounds (population 5–5000,
    exhaustiveness 1–64, num_modes 1–50, energy_range 0.1–1000), never an error."""
    from services.moldina_runner import _clamp_docking_params

    assert _clamp_docking_params(*requested) == expected


# ---------------------------------------------------------------------------
# The result
# ---------------------------------------------------------------------------

RESULT_KEYS = {
    "status", "stopped", "docking_algorithm", "workers", "skipped", "receptor", "total",
    "successful", "failed", "errors", "results", "config_file", "parameters_file", "output_dir",
}
LIGAND_KEYS = {
    "ligand_id", "ligand_path", "output_path", "log_path", "best_affinity", "modes",
    "num_modes_found", "checksum",
}


def test_a_successful_run_keeps_its_result_keys_and_per_ligand_shape(tmp_path):
    """The batch result's keys and each ligand entry's keys, as consumers read them today."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a")
    out = tmp_path / "docking_results"

    with fake_moldina(FakeMoldina()):
        result = dock(runner, ligands, out)

    assert RESULT_KEYS <= set(result), RESULT_KEYS - set(result)
    assert result["status"] == "ok"
    assert result["stopped"] is False
    assert result["docking_algorithm"] == "moldina"
    assert result["workers"] == 1
    assert result["skipped"] == 0
    assert (result["total"], result["successful"], result["failed"]) == (1, 1, 0)
    assert result["errors"] == []
    assert result["output_dir"] == str(out)

    entry = result["results"][0]
    assert LIGAND_KEYS <= set(entry), LIGAND_KEYS - set(entry)
    assert entry["ligand_id"] == "lig_a"
    assert entry["ligand_path"] == str(ligands[0])
    assert Path(entry["output_path"]).name == "lig_a_out.pdbqt"
    assert entry["log_path"] is None, "the runner asks for no <stem>_out.log"
    assert entry["best_affinity"] == DEFAULT_AFFINITY
    assert entry["num_modes_found"] == 2
    assert entry["modes"][0] == {"mode": 1, "affinity": DEFAULT_AFFINITY, "rmsd_lb": 0.0, "rmsd_ub": 0.0}
    assert len(entry["checksum"]) == 32


def test_results_are_sorted_best_affinity_first(tmp_path):
    """The batch sorts its ligands by best affinity, most negative first."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "weak", "strong", "middle")
    affinities = {"weak": -3.0, "strong": -9.5, "middle": -6.25}

    with fake_moldina(FakeMoldina(affinities=affinities)):
        result = dock(runner, ligands, tmp_path / "docking_results")

    assert [entry["ligand_id"] for entry in result["results"]] == ["strong", "middle", "weak"]


def test_a_per_ligand_log_file_holds_both_streams(tmp_path):
    """Each ligand's `<stem>_moldina_output.log` holds the engine's stdout and stderr under
    their `=== STDOUT ===` / `=== STDERR ===` headings."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a")
    out = tmp_path / "docking_results"

    with fake_moldina(FakeMoldina()):
        dock(runner, ligands, out)

    log = (out / "lig_a_moldina_output.log").read_text(encoding="utf-8")
    assert "=== STDOUT ===" in log and "=== STDERR ===" in log
    assert "mode |   affinity" in log


def test_the_box_file_and_the_parameter_summary_keep_their_contents(tmp_path):
    """The Docking box file's six `key = value` lines and the parameter summary's contents (the
    stage renames these files; what they *say* does not change)."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a")

    with fake_moldina(FakeMoldina()):
        result = dock(runner, ligands, tmp_path / "docking_results", docking_algorithm="moldina")

    box = Path(result["config_file"]).read_text(encoding="utf-8")
    assert box == (
        f"center_x = {BOX_CENTRE[0]}\ncenter_y = {BOX_CENTRE[1]}\ncenter_z = {BOX_CENTRE[2]}\n"
        f"size_x = {BOX_SIZE[0]}\nsize_y = {BOX_SIZE[1]}\nsize_z = {BOX_SIZE[2]}\n"
    ), box

    params = Path(result["parameters_file"]).read_text(encoding="utf-8")
    assert "# Docking run parameters" in params
    assert "docking_algorithm = moldina" in params
    assert f"ligand = {ligands[0]}" in params
    assert "population = 500" in params and "search_alg_PSO" in params


def test_vina_mode_leaves_the_pso_lines_out_of_the_parameter_summary(tmp_path):
    """In Vina mode the summary carries no `population` line and no `search_alg_PSO`."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a")

    with fake_moldina(FakeMoldina()):
        result = dock(runner, ligands, tmp_path / "docking_results", docking_algorithm="vina")

    params = Path(result["parameters_file"]).read_text(encoding="utf-8")
    assert "population" not in params and "search_alg_PSO" not in params
    assert result["docking_algorithm"] == "vina"


def test_an_unknown_algorithm_is_refused_before_any_file_is_written(tmp_path):
    """`docking_algorithm` outside the known set is a `ValueError` listing the allowed values,
    raised before the output folder is touched."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a")
    out = tmp_path / "docking_results"

    with fake_moldina(FakeMoldina()):
        with pytest.raises(ValueError, match="Unknown docking_algorithm"):
            dock(runner, ligands, out, docking_algorithm="gnina")

    assert not out.exists(), sorted(p.name for p in out.iterdir())


@pytest.mark.parametrize("alias,canonical", [("pso", "moldina"), ("AutoDock Vina", "vina")])
def test_algorithm_aliases_are_normalised_in_the_result(tmp_path, alias, canonical):
    """An accepted alias is reported back as its canonical name."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a")

    with fake_moldina(FakeMoldina()):
        result = dock(runner, ligands, tmp_path / "docking_results", docking_algorithm=alias)

    assert result["docking_algorithm"] == canonical


def test_one_ligand_exiting_non_zero_is_a_named_error_while_the_others_dock(tmp_path):
    """A non-zero exit gives `"<stem>: exit <code>: <stderr or stdout>"` in `errors`, the
    ligand is counted in `failed`, and the rest of the batch still docks."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a", "lig_b")

    with fake_moldina(FakeMoldina(failing=["lig_b"])):
        result = dock(runner, ligands, tmp_path / "docking_results")

    assert result["successful"] == 1 and result["failed"] == 1, result
    assert len(result["errors"]) == 1
    assert result["errors"][0].startswith("lig_b: exit 1: "), result["errors"]
    assert [entry["ligand_id"] for entry in result["results"]] == ["lig_a"]


def test_a_batch_where_every_ligand_exits_non_zero_raises(tmp_path):
    """With nothing docked the call raises `RuntimeError("Moldina execution failed for all
    ligands: ...")`, listing each ligand's error."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a", "lig_b")

    with fake_moldina(FakeMoldina(failing=["lig_a", "lig_b"])):
        with pytest.raises(RuntimeError, match="Moldina execution failed for all ligands"):
            dock(runner, ligands, tmp_path / "docking_results")


def test_a_stop_flag_present_before_the_run_leaves_every_ligand_skipped(tmp_path):
    """The stop protocol's observable result: nothing is docked, `status` is `"stopped"`,
    `stopped` is True and `skipped` counts every ligand. (The flag's *name* changes in this
    stage; this test writes it through `common.docking_stop`, which is where the name lives.)"""
    from common.docking_stop import request_docking_stop

    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a", "lig_b")
    out = tmp_path / "docking_results"
    out.mkdir()
    assert request_docking_stop(out, "charstop") is True

    with fake_moldina(FakeMoldina()) as fake:
        result = dock(runner, ligands, out, run_id="charstop")

    assert result["status"] == "stopped"
    assert result["stopped"] is True
    assert result["skipped"] == 2
    assert result["results"] == [] and result["errors"] == []
    assert fake.calls == []


def test_sequential_is_the_default_and_workers_is_clamped_to_the_ligand_count(tmp_path):
    """`workers` is 1 unless `parallel` is set, and never more than the number of ligands."""
    runner = make_runner(tmp_path)
    ligands = make_ligands(tmp_path / "ligands", "lig_a", "lig_b")

    with fake_moldina(FakeMoldina()):
        sequential = dock(runner, ligands, tmp_path / "seq")
        parallel = dock(runner, ligands, tmp_path / "par", parallel=True, max_workers=99)

    assert sequential["workers"] == 1
    assert 1 <= parallel["workers"] <= 2, parallel["workers"]
    assert parallel["successful"] == 2


def test_the_mode_table_parser_reads_the_engines_real_table():
    """`parse_mode_table` on the table the real binary prints: two modes, best affinity
    first."""
    from services.moldina_runner.pose_table import parse_mode_table

    parsed = parse_mode_table(mode_table(-7.5)).as_result()

    assert parsed["num_modes_found"] == 2
    assert parsed["best_affinity"] == -7.5
    assert parsed["modes"][1] == {"mode": 2, "affinity": -6.5, "rmsd_lb": 12.27, "rmsd_ub": 13.64}
