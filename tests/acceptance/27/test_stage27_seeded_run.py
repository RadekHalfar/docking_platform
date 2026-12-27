"""Stage 27, EC1, EC2 and EC4: the binary is run with the seed, and the run records the seed it
ran with.

Host tier: the real runner and its real server around the stand-in binary
(`harness.moldina_recording`), which also records the argv of every invocation, so the flag the
binary would be given is read rather than assumed. The box holds a receptor atom, as Stage 24's
EC2 requires of any dock that is to run at all.

    python3 -m pytest tests/acceptance/27/test_stage27_seeded_run.py -p no:cacheprovider
"""

from __future__ import annotations

import json

import pytest
from stage27_support import (
    APPLIED_FIELDS,
    CENTER_TEXT,
    OTHER_SEED,
    SEED,
    box_file_text,
    dock,
    dock_over_the_envelope,
    parameter_lines,
    progress_snapshot,
    seed_on_the_command_line,
)

from tests import harness

pytestmark = pytest.mark.acceptance

ALGORITHMS = ("moldina", "vina")


@pytest.fixture
def recording(tmp_path):
    """The real runner and server around the recording stand-in binary."""
    return harness.moldina_recording(tmp_path / "runner")


# ---------------------------------------------------------------------------
# EC1 — the binary is run with the seed
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_the_binary_is_run_with_the_seed_the_request_names(recording, tmp_path, algorithm):
    """EC1: "for both algorithms the built command contains `--seed <n>` with the request's
    seed"."""
    result = dock(recording, tmp_path / "runner", seed=SEED, docking_algorithm=algorithm)

    assert result["status"] == "ok", result["errors"]
    assert len(recording.commands) == 1, recording.commands
    assert seed_on_the_command_line(recording.commands[0]) == str(SEED), recording.commands[0]


def test_the_energy_range_stays_the_last_flag_in_vina_mode(recording, tmp_path):
    """EC1: "`--energy_range` stays its last flag in Vina mode" — the seed is inserted before it,
    not appended (`tests/characterization/4` reads that tail, and
    `tests/test_moldina_runner.py` the PSO one)."""
    dock(recording, tmp_path / "runner", seed=SEED, docking_algorithm="vina", energy_range=100.0)

    [command] = recording.commands
    assert command[-2:] == ["--energy_range", "100.0"], command
    assert "--seed" in command, command


def test_the_pso_search_flags_stay_the_last_two_in_moldina_mode(recording, tmp_path):
    """EC1: the same promise in PSO mode — `--population N --search_alg_PSO` stay the tail."""
    dock(recording, tmp_path / "runner", seed=SEED, docking_algorithm="moldina", population=500)

    [command] = recording.commands
    assert command[-3:] == ["--population", "500", "--search_alg_PSO"], command
    assert "--seed" in command, command


def test_every_invocation_of_one_run_carries_that_runs_seed(recording, tmp_path):
    """EC1: "One seed per run reaches every invocation" — a two-ligand batch is two invocations
    of the binary, both with the one seed the run recorded."""
    result = dock(recording, tmp_path / "runner", ligands=("LIG_A", "LIG_B"), seed=SEED)

    assert result["successful"] == 2, result["errors"]
    assert len(recording.commands) == 2, recording.commands
    assert [seed_on_the_command_line(command) for command in recording.commands] == [str(SEED)] * 2


def test_a_co_docked_assembly_is_run_with_the_seed_too(recording, tmp_path):
    """EC1: "co-docked assemblies included, because a co-dock run is a batch of one
    `_DockUnit`"."""
    result = dock(recording, tmp_path / "runner", ligands=("LIG_A", "LIG_B"), seed=SEED, co_dock=True)

    assert result["co_dock"] is True and result["successful"] == 1, result
    assert len(recording.commands) == 1, recording.commands
    assert seed_on_the_command_line(recording.commands[0]) == str(SEED), recording.commands[0]


# ---------------------------------------------------------------------------
# EC2 — what a successful run records
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_a_run_names_its_seed_in_its_result_its_progress_file_and_its_parameters_file(
        recording, tmp_path, algorithm):
    """EC2: "Every successful run names the seed it used in its result, its progress snapshot and
    its `parameters_<run_id>.txt`"."""
    result = dock(recording, tmp_path / "runner", seed=SEED, docking_algorithm=algorithm)

    assert result["seed"] == SEED, result
    assert progress_snapshot(result).get("seed") == SEED, progress_snapshot(result)
    assert parameter_lines(result).get("seed") == str(SEED), parameter_lines(result)


def test_the_recorded_seed_is_the_one_the_binary_was_given(recording, tmp_path):
    """The design's risk: "A seed recorded but not honoured would be worse than none" — the
    number in the result, the progress file and the parameters file is the one on the command
    line of every invocation."""
    result = dock(recording, tmp_path / "runner", ligands=("LIG_A", "LIG_B"), seed=OTHER_SEED)

    recorded = result["seed"]
    assert recorded == OTHER_SEED, result
    assert {seed_on_the_command_line(command) for command in recording.commands} == {str(recorded)}
    assert progress_snapshot(result)["seed"] == recorded
    assert parameter_lines(result)["seed"] == str(recorded)


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_a_run_asked_for_without_a_seed_is_given_one_by_the_runner(recording, tmp_path, algorithm):
    """EC3: "the runner mints one for any other caller"; EC2: "No run records an absent, null or
    zero seed". A dock that names no seed is still reproducible: it records a real seed, and
    that is the number the binary was given."""
    result = dock(recording, tmp_path / "runner", docking_algorithm=algorithm)

    assert result["status"] == "ok", result["errors"]
    minted = result["seed"]
    assert isinstance(minted, int) and not isinstance(minted, bool), repr(minted)
    assert minted >= 1, minted
    assert seed_on_the_command_line(recording.commands[0]) == str(minted), recording.commands[0]
    assert progress_snapshot(result)["seed"] == minted
    assert parameter_lines(result)["seed"] == str(minted)


def test_two_runs_that_name_no_seed_get_different_ones(recording, tmp_path):
    """EC3: the runner mints *per run* — a seed fixed in code, or minted once per process or per
    output folder, would make two docks of the same inputs indistinguishable."""
    first = dock(recording, tmp_path / "first")
    second = dock(recording, tmp_path / "second")

    assert first["seed"] != second["seed"], (first["seed"], second["seed"])
    assert {first["seed"], second["seed"]} == {
        int(seed_on_the_command_line(command)) for command in recording.commands}


def test_the_binary_is_never_given_the_seed_that_means_choose_one(recording, tmp_path):
    """EC3: "`--seed 0` is never passed", and EC2: no run records a zero seed. `--seed 0` is what
    the binary uses when nothing is passed, and the stage measured that it is not reproducible
    (runs d and e). A request that names 0 is either refused or minted over; neither leaves a
    `--seed 0` on the command line."""
    status, body = dock_over_the_envelope(recording, tmp_path / "runner", seed=0)

    assert status == 200, body
    if "error" not in body:
        result = body["result"]
        assert result["seed"] != 0 and result["seed"] >= 1, result["seed"]
        assert parameter_lines(result)["seed"] == str(result["seed"])
    else:
        assert "seed" in json.dumps(body["error"]).lower(), body["error"]
    for command in recording.commands:
        assert seed_on_the_command_line(command) != "0", command


def test_the_seed_is_recorded_beside_the_applied_values_not_inside_them(recording, tmp_path):
    """EC2 / the design: the seed is "a top-level `seed`, **not** inside `applied`", which
    `tests/acceptance/24/test_stage24_applied_values.py` pins by set equality."""
    result = dock(recording, tmp_path / "runner", seed=SEED)

    assert set(result["applied"]) == APPLIED_FIELDS, result["applied"]
    assert result["seed"] == SEED, result


def test_the_box_file_is_byte_for_byte_what_it_was(recording, tmp_path):
    """EC2: "`center_<run_id>.txt` is byte-unchanged" — the seed goes into
    `parameters_<run_id>.txt` instead."""
    result = dock(recording, tmp_path / "runner", seed=SEED)

    assert box_file_text(result) == CENTER_TEXT, box_file_text(result)
    assert str(SEED) not in box_file_text(result)


def test_the_parameters_file_still_names_what_it_named_before(recording, tmp_path):
    """EC2: the seed line is additive — the summary keeps the lines
    `tests/characterization/4` and `tests/characterization/12b` read."""
    result = dock(recording, tmp_path / "runner", seed=SEED, docking_algorithm="moldina")

    lines = parameter_lines(result)
    assert lines["run_id"] == result["run_id"]
    assert lines["docking_algorithm"] == "moldina"
    assert lines["population"] == "500"
    assert lines["seed"] == str(SEED)


# ---------------------------------------------------------------------------
# EC4 — a request may name a seed
# ---------------------------------------------------------------------------

def test_a_request_may_name_a_seed_and_that_seed_is_used_and_recorded(recording, tmp_path):
    """EC4, over the envelope: "A request may name a seed, and that seed is the one used and
    recorded" — the Tool call carries `seed`, the invocation carries `--seed`, and the result and
    the run's files carry the number."""
    status, body = dock_over_the_envelope(recording, tmp_path / "runner", seed=SEED)

    assert status == 200, body
    assert "error" not in body, body["error"]
    result = body["result"]
    assert result["status"] == "ok", result["errors"]
    assert result["seed"] == SEED, result
    assert seed_on_the_command_line(recording.commands[0]) == str(SEED), recording.commands[0]
    assert parameter_lines(result)["seed"] == str(SEED)
    assert progress_snapshot(result)["seed"] == SEED


def test_a_request_without_a_seed_is_accepted_and_given_a_minted_one(recording, tmp_path):
    """EC4 / public interface 1: the argument is optional, and "A request that names none gets
    one minted by the runner, so every dock of the Tool is reproducible whoever called it" —
    read here over `/mcp`, the way any caller but the orchestrator asks."""
    status, body = dock_over_the_envelope(recording, tmp_path / "runner")

    assert status == 200, body
    assert "error" not in body, body["error"]
    result = body["result"]
    assert result["status"] == "ok", result["errors"]
    assert result["results"][0]["ligand_id"] == "LIG"
    minted = result["seed"]
    assert isinstance(minted, int) and not isinstance(minted, bool) and minted >= 1, repr(minted)
    assert seed_on_the_command_line(recording.commands[0]) == str(minted), recording.commands[0]
    assert progress_snapshot(result)["seed"] == minted
    assert parameter_lines(result)["seed"] == str(minted)


def test_the_box_the_seed_was_docked_in_is_still_the_box_that_was_asked_for(recording, tmp_path):
    """EC2's guard: the seed changes nothing else about the run. The receptor and the box of the
    request are the ones on the command line."""
    status, body = dock_over_the_envelope(recording, tmp_path / "runner", seed=SEED)

    assert status == 200, body
    [command] = recording.commands
    assert command[command.index("--receptor") + 1].endswith("receptor.pdbqt"), command
    assert box_file_text(body["result"]) == CENTER_TEXT
    assert body["result"]["receptor"].endswith("receptor.pdbqt")
