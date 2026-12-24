"""Stage 12b characterisation — ligand screening as it behaves today, so EC3 ("Screening is
untouched") can be shown rather than asserted.

    python3 -m pytest tests/characterization/12b -p no:cacheprovider

What this stage must leave alone: one Moldina invocation per ligand with exactly one
`--ligand` path, the per-ligand result entry and its file names, the run's own keys, the
progress count, the duplicate-stem refusal when nothing asks to co-dock, the worker clamp,
the dock step's request and its timeout, and the Comparison of per-ligand jobs.

Deliberately **not** pinned — this stage changes them on purpose:

* the text of the repeated-`ligand_ids` refusal (EC2 rewords it to name co-docking; only the
  fact that it raises, with which keys, is pinned here);
* the *set* of keys in a result entry and in a comparison dict (both gain keys, additively:
  `affinity_scope`, `co_dock`, `ligand_ids`/`ligand_paths`, `"affinity_scope"`), so every
  check below reads the keys it names and never asserts that no other key exists;
* `_build_docking_command`'s signature, which takes a list of ligands after this stage (the
  argument list it produces is pinned instead).

One row here pins a promise rather than today's behaviour, because the owner changed the rule
after this stage closed (`/amend-acceptance 12b`, 2026-12-24): a dock asked for no ligand is
refused by a message that names the empty `ligand_paths`
(`test_an_empty_ligand_list_is_refused_by_a_message_naming_ligand_paths`, Stage 24 EC3). It
fails until that is built; everything else in this file is green on today's code.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from char12b_support import dock, files_under, moldina, prepared, progress_of, run_workflow, runner

from services.llm_orchestrator.job_comparator import compare_jobs
from services.llm_orchestrator.orchestrator import docking_timeout_seconds
from services.llm_orchestrator.run_sources import SourceError, resolve_sources

PROTEIN = {"protein_id": "6LU7"}


# ---------------------------------------------------------------------------
# One invocation per ligand
# ---------------------------------------------------------------------------

def test_each_ligand_gets_its_own_invocation_with_one_ligand_path(tmp_path):
    run = runner(tmp_path)

    with moldina() as fake:
        dock(run, tmp_path, ("ATP", "HEM", "NAD"))

    assert fake.invocations == 3
    for index, stem in enumerate(("ATP", "HEM", "NAD")):
        assert fake.ligands(index) == prepared(tmp_path, stem)
        assert Path(fake.out(index)).name == f"{stem}_out.pdbqt"


def test_the_pso_command_line_is_what_it_is(tmp_path):
    run = runner(tmp_path)

    with moldina() as fake:
        dock(run, tmp_path, ("ATP",), cpu=2, population=50, exhaustiveness=4,
             num_modes=5, energy_range=3.0)

    command = fake.commands[0]
    assert command[0] == "/usr/bin/Moldina"
    for flag, value in (("--cpu", "2"), ("--population", "50"), ("--exhaustiveness", "4"),
                        ("--num_modes", "5"), ("--energy_range", "3.0")):
        assert command[command.index(flag) + 1] == value, flag
    assert "--search_alg_PSO" in command
    assert command[command.index("--receptor") + 1].endswith("receptor.pdbqt")
    assert command[command.index("--config") + 1].endswith(".txt")


def test_the_vina_command_line_omits_the_pso_flags(tmp_path):
    run = runner(tmp_path)

    with moldina() as fake:
        dock(run, tmp_path, ("ATP",), docking_algorithm="vina")

    command = fake.commands[0]
    assert "--search_alg_PSO" not in command and "--population" not in command


# ---------------------------------------------------------------------------
# The result of a screening run
# ---------------------------------------------------------------------------

def test_a_per_ligand_entry_carries_todays_fields(tmp_path):
    run = runner(tmp_path)

    with moldina():
        result = dock(run, tmp_path, ("ATP", "HEM"))

    for entry in result["results"]:
        assert entry["ligand_id"] in ("ATP", "HEM")
        assert entry["ligand_path"] == prepared(tmp_path, entry["ligand_id"])[0]
        assert Path(entry["output_path"]).name == f"{entry['ligand_id']}_out.pdbqt"
        assert entry["log_path"] is None, "today only a Vina-style <id>_out.log is reported"
        assert entry["best_affinity"] == -4.5
        assert entry["num_modes_found"] == 2 and len(entry["modes"]) == 2
        assert entry["modes"][0] == {"mode": 1, "affinity": -4.5, "rmsd_lb": 0.0, "rmsd_ub": 0.0}
        assert isinstance(entry["checksum"], str) and entry["checksum"]
    assert len(result["results"]) == 2


def test_a_screening_run_carries_todays_own_keys(tmp_path):
    run = runner(tmp_path)

    with moldina():
        result = dock(run, tmp_path, ("ATP", "HEM"))

    assert result["status"] == "ok" and result["stopped"] is False
    assert result["docking_algorithm"] == "moldina" and result["workers"] == 1
    assert (result["total"], result["successful"], result["failed"], result["skipped"]) == (2, 2, 0, 0)
    assert result["errors"] == [] and result["failed_ligands"] == []
    assert Path(result["output_dir"]).name == "docking_results"
    assert Path(result["config_file"]).name.startswith("center_")
    assert Path(result["parameters_file"]).name.startswith("parameters_")
    assert Path(result["progress_file"]).name.startswith("docking_progress_")
    assert result["run_id"] and Path(result["config_file"]).exists()


def test_the_files_a_screening_run_writes_are_named_per_ligand(tmp_path):
    run = runner(tmp_path)

    with moldina():
        dock(run, tmp_path, ("ATP", "HEM"))

    names = files_under(tmp_path / "docking_results")
    assert "ATP_out.pdbqt" in names and "HEM_out.pdbqt" in names
    assert "ATP_moldina_output.log" in names and "HEM_moldina_output.log" in names


def test_the_parameters_file_lists_every_ligand(tmp_path):
    run = runner(tmp_path)

    with moldina():
        result = dock(run, tmp_path, ("ATP", "HEM"))

    text = Path(result["parameters_file"]).read_text(encoding="utf-8")
    assert text.count("ligand = ") == 2 and "search_alg_PSO" in text


def test_the_progress_file_counts_one_unit_per_ligand(tmp_path):
    run = runner(tmp_path)

    with moldina():
        dock(run, tmp_path, ("ATP", "HEM", "NAD"))

    snapshot = progress_of(tmp_path / "docking_results")
    assert (snapshot["total"], snapshot["completed"], snapshot["failed"]) == (3, 3, 0)
    assert snapshot["status"] == "completed"


def test_an_empty_ligand_list_is_refused_by_a_message_naming_ligand_paths(tmp_path):
    """A dock asked for no ligand is refused, and the refusal says what is missing: the
    message names the empty `ligand_paths`, the caller reads it as `-32000`, and no Moldina
    process is started. Neither the `not results` message that named nothing nor the
    unreachable empty-batch `ok` branch behind it is left.

    Re-pinned by `/amend-acceptance 12b` (2026-12-24) from
    `"Moldina execution failed for all ligands: "`, which named nothing
    (`.scratch/stage12b-findings/issues/01`). A **non-empty** dock whose every ligand fails
    keeps that message, with the ligand named; that is pinned where it belongs, in Stage 16's
    checks and in Stage 24's own EC3 row."""
    from common.mcp_base import REFUSALS, Codes

    run = runner(tmp_path)

    with moldina() as fake:
        # Only a REFUSALS exception carries its own message to the caller; every other one
        # becomes "internal error (ref ...)", which names nothing either.
        with pytest.raises(REFUSALS) as raised:
            dock(run, tmp_path, ())

    message = str(raised.value)
    assert "ligand_paths" in message or "ligand paths" in message.lower(), message
    assert Codes.TOOL_EXECUTION_ERROR == -32000, "the code a refusal reaches the caller with"
    assert fake.invocations == 0


# ---------------------------------------------------------------------------
# Refusals as they are today
# ---------------------------------------------------------------------------

def test_two_ligands_sharing_a_stem_are_refused_and_nothing_is_written(tmp_path):
    from services.moldina_runner import DuplicateLigandStemError

    run = runner(tmp_path)

    with moldina() as fake:
        with pytest.raises(DuplicateLigandStemError) as raised:
            dock(run, tmp_path, ("ATP", "ATP"))

    assert "ATP" in str(raised.value)
    assert fake.invocations == 0 and files_under(tmp_path / "docking_results") == []


def test_repeated_ligand_ids_are_refused_by_the_source_rule(tmp_path):
    """The *message* changes in this stage; that it raises, with these keys, does not."""
    with pytest.raises(SourceError) as raised:
        resolve_sources({**PROTEIN, "ligand_ids": ["ATP", "ATP"]})

    assert raised.value.field == "Ligands" and raised.value.keys == ("ligand_ids",)


def test_a_ligand_folder_with_ligand_ids_is_still_refused():
    with pytest.raises(SourceError) as raised:
        resolve_sources({**PROTEIN, "ligand_folder": "/data/ligs", "ligand_ids": ["ATP"]})

    assert set(raised.value.keys) == {"ligand_folder", "ligand_ids"}


def test_distinct_ligands_resolve(tmp_path):
    sources = resolve_sources({**PROTEIN, "ligand_ids": ["ATP", "HEM"]})

    assert sources.ligand_ids == ["ATP", "HEM"] and sources.ligand_folder is None


# ---------------------------------------------------------------------------
# Parallel screening
# ---------------------------------------------------------------------------

def test_parallel_screening_still_docks_one_ligand_per_invocation(tmp_path):
    run = runner(tmp_path)

    with moldina() as fake:
        result = dock(run, tmp_path, ("ATP", "HEM", "NAD"), parallel=True, max_workers=3)

    assert fake.invocations == 3
    assert all(len(fake.ligands(index)) == 1 for index in range(3))
    assert 1 <= result["workers"] <= 3
    assert result["successful"] == 3


def test_parallel_with_one_ligand_uses_one_worker(tmp_path):
    run = runner(tmp_path)

    with moldina():
        result = dock(run, tmp_path, ("ATP",), parallel=True, max_workers=8)

    assert result["workers"] == 1


# ---------------------------------------------------------------------------
# The dock step
# ---------------------------------------------------------------------------

def test_the_dock_steps_request_is_what_it_is_today(tmp_path):
    results, tools = run_workflow(tmp_path, {**PROTEIN, "ligand_ids": ["ATP", "HEM"]})

    assert results["status"] == "completed", results.get("errors")
    request = tools.only("run_docking")
    assert [Path(p).name for p in request["ligand_paths"]] == ["ATP.pdbqt", "HEM.pdbqt"]
    assert request["center"] == [1.0, 2.0, 3.0] and request["box_size"] == [20.0, 20.0, 20.0]
    assert (request["cpu"], request["population"], request["exhaustiveness"]) == (1, 500, 8)
    assert (request["num_modes"], request["energy_range"]) == (15, 100.0)
    assert request["parallel"] is False and request["max_workers"] == 1
    assert request["docking_algorithm"] == "moldina" and request["run_id"]


def test_one_prepared_ligand_per_distinct_input(tmp_path):
    results, tools = run_workflow(tmp_path, {**PROTEIN, "ligand_ids": ["ATP", "HEM"]})

    assert tools.only("download_structures")["ligand_ids"] == ["ATP", "HEM"]
    prepared_entries = results["results"]["prepare_ligands"]["prepared_ligands"]
    assert [entry["id"] for entry in prepared_entries] == ["ATP", "HEM"]


@pytest.mark.parametrize("ligands, workers, algorithm, exhaustiveness, expected", [
    (1, 1, "moldina", 8, 300),
    (10, 1, "moldina", 8, 1200),
    (10, 10, "moldina", 8, 300),
    (1, 1, "vina", 8, 300),
    (10, 1, "vina", 8, 2400),
    (10, 5, "vina", 16, 960),
])
def test_todays_docking_timeouts(ligands, workers, algorithm, exhaustiveness, expected):
    assert docking_timeout_seconds(ligands, workers, algorithm, exhaustiveness) == expected


# ---------------------------------------------------------------------------
# The Comparison of per-ligand jobs
# ---------------------------------------------------------------------------

def _job(tmp_path, name, entries):
    import json

    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "workflow_results.json").write_text(json.dumps({
        "job_id": name, "job_name": name, "status": "completed",
        "results": {"dock": {"results": entries, "docking_algorithm": "moldina"}},
    }), encoding="utf-8")
    return str(folder)


def test_a_comparison_of_screening_jobs_is_what_it_is_today(tmp_path):
    first = _job(tmp_path, "one", [{"ligand_id": "ATP", "best_affinity": -8.4},
                                   {"ligand_id": "HEM", "best_affinity": -7.1}])
    second = _job(tmp_path, "two", [{"ligand_id": "ATP", "best_affinity": -8.9}])

    comparison = compare_jobs([first, second])

    assert comparison["ligands"] == ["ATP", "HEM"]
    assert comparison["jobs"] == ["one", "two"]
    assert comparison["algorithms"] == ["moldina", "moldina"]
    assert comparison["affinities"] == [[-8.4, -8.9], [-7.1, None]]
    assert comparison["best_per_ligand"] == {"ATP": ("two", -8.9), "HEM": ("one", -7.1)}
    assert comparison["warnings"] == []


def test_the_same_ligand_docked_twice_in_one_job_still_reads_as_two_rows(tmp_path):
    job = _job(tmp_path, "dup", [{"ligand_id": "WWO", "best_affinity": -8.1},
                                 {"ligand_id": "WWO", "best_affinity": -7.9}])

    comparison = compare_jobs([job])

    assert comparison["ligands"] == ["WWO", "WWO #2"]
    assert comparison["affinities"] == [[-8.1], [-7.9]]
