"""Stage 12b, the engine call: EC1 (copies dock together), EC2's runner half, EC3's default,
EC4 (a bounded assembly), EC9's refusal (a budget past the service's own runtime limit) and the
assembly id.

    python3 -m pytest tests/acceptance/12b/test_stage12b_engine.py -p no:cacheprovider

The Moldina binary is faked (``stage12b_support.moldina``), so these checks read the argument
list the runner builds, the files it writes and the result it returns -- not what the binary
does with them (that is the ``image`` tier, ``test_stage12b_real_dock.py``).

The two refusals are kept apart by the numbers each check uses, so neither can stand in for the
other: at the checked-in defaults (cap 4, `MAX_JOB_RUNTIME_SECONDS` 3600) five PSO copies break
only the cap (estimate 3000 s) and three Vina copies break only the budget (6480 s, count 3).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from stage12b_support import dock, files_under, moldina, prepared, progress_of, runner

pytestmark = pytest.mark.acceptance


@pytest.fixture(autouse=True)
def checked_in_defaults(monkeypatch):
    """Both variables unset, so every check below starts from the checked-in defaults; the
    checks that are about a configured value set it themselves."""
    monkeypatch.delenv("MAX_CO_DOCK_LIGANDS", raising=False)
    monkeypatch.delenv("MAX_JOB_RUNTIME_SECONDS", raising=False)


def _runner_module():
    import services.moldina_runner as module

    return module


def _budget(ligands: int, algorithm: str = "moldina", exhaustiveness: int = 8) -> int:
    """What the one estimate function says this co-dock call needs."""
    from common.docking_budget import co_dock_seconds

    return co_dock_seconds(ligands, algorithm, exhaustiveness)


# ---------------------------------------------------------------------------
# EC1. Copies dock together
# ---------------------------------------------------------------------------

def test_two_copies_are_one_invocation_with_both_paths_on_one_ligand_flag(tmp_path):
    """EC1: "exactly one Moldina invocation, with both prepared paths on one `--ligand` flag"."""
    run = runner(tmp_path)

    with moldina() as fake:
        dock(run, tmp_path, ("ATP", "ATP"), co_dock=True)

    assert fake.invocations == 1
    expected = prepared(tmp_path, "ATP", "ATP")
    assert fake.ligands() == expected and expected[0] == expected[1]
    assert Path(fake.out()).name == "complex_2xATP_out.pdbqt"


def test_the_co_dock_result_is_one_assembly_entry(tmp_path):
    """EC1: "Its dock result holds exactly one entry, with `ligand_id: "complex_2xATP"`,
    `ligand_ids: ["ATP", "ATP"]`, `co_dock: true`, `affinity_scope: "assembly"`, one
    `best_affinity` and one pose file"; the result shape of the design's public interface."""
    run = runner(tmp_path)
    paths = prepared(tmp_path, "ATP", "ATP")

    with moldina():
        result = dock(run, tmp_path, ("ATP", "ATP"), co_dock=True)

    assert result["co_dock"] is True and result["workers"] == 1
    assert (result["status"], result["total"], result["successful"], result["failed"]) == ("ok", 1, 1, 0)
    assert result["errors"] == [] and result["failed_ligands"] == []
    [entry] = result["results"]
    assert entry["ligand_id"] == "complex_2xATP"
    assert entry["ligand_ids"] == ["ATP", "ATP"]
    assert entry["ligand_paths"] == paths
    assert "ligand_path" not in entry
    assert entry["co_dock"] is True and entry["affinity_scope"] == "assembly"
    assert isinstance(entry["best_affinity"], float) and entry["modes"] and entry["checksum"]
    assert Path(entry["output_path"]).name == "complex_2xATP_out.pdbqt"
    assert Path(entry["output_path"]).exists()
    # "The per-ligand file names follow today's rule with the assembly id as the stem": the PSO
    # default writes `<stem>_moldina_output.log`, which is the log of the one invocation.
    assert Path(entry["log_path"]).name == "complex_2xATP_moldina_output.log"
    assert Path(entry["log_path"]).exists()


def test_a_co_dock_call_counts_one_progress_unit(tmp_path):
    """EC1 "exactly one `run_docking` call and exactly one Moldina invocation": the progress
    file counts the assembly as one unit of work, not one per copy."""
    run = runner(tmp_path)

    with moldina():
        dock(run, tmp_path, ("ATP", "ATP", "ATP"), co_dock=True)

    snapshot = progress_of(tmp_path / "docking_results")
    assert (snapshot["total"], snapshot["completed"], snapshot["failed"]) == (1, 1, 0)
    assert snapshot["status"] == "completed" and snapshot["in_progress"] == []


def test_parallel_and_max_workers_are_ignored_for_a_co_dock_call(tmp_path):
    """Design: "`parallel` and `max_workers` are accepted and ignored for a co-dock call,
    which reports `workers: 1`"."""
    run = runner(tmp_path)

    with moldina() as fake:
        result = dock(run, tmp_path, ("ATP", "ATP", "HEM"), co_dock=True, parallel=True, max_workers=8)

    assert fake.invocations == 1 and result["workers"] == 1
    assert [entry["ligand_id"] for entry in result["results"]] == ["complex_2xATP_HEM"]


def test_a_failed_co_dock_call_fails_once_under_the_assembly_id(tmp_path):
    """Design: "A failed co-dock call reports one `failed_ligands` entry keyed by the
    assembly id"."""
    run = runner(tmp_path)

    with moldina(returncode=1):
        with pytest.raises(RuntimeError) as raised:
            dock(run, tmp_path, ("ATP", "ATP"), co_dock=True)

    assert "complex_2xATP" in str(raised.value)


# ---------------------------------------------------------------------------
# EC2 (runner half). Repeated stems are refused only outside co-docking
# ---------------------------------------------------------------------------

def test_repeated_paths_are_refused_without_co_dock_and_write_nothing(tmp_path):
    """EC2: "With `co_dock` unset or false, repeated `ligand_ids` are still refused" --
    `DuplicateLigandStemError` "stays exactly as it is for `co_dock: false`"."""
    run = runner(tmp_path)
    module = _runner_module()

    with moldina() as fake:
        with pytest.raises(module.DuplicateLigandStemError):
            dock(run, tmp_path, ("ATP", "ATP"))
        with pytest.raises(module.DuplicateLigandStemError):
            dock(run, tmp_path, ("ATP", "ATP"), co_dock=False)

    assert fake.invocations == 0
    assert files_under(tmp_path / "docking_results") == []


def test_repeated_paths_pass_for_a_co_dock_call(tmp_path):
    """EC2: "`DuplicateLigandStemError` ... is **not** raised for `co_dock: true` (the copies
    share one output file by design)"."""
    run = runner(tmp_path)

    with moldina() as fake:
        result = dock(run, tmp_path, ("ATP", "ATP", "ATP", "HEM"), co_dock=True)

    assert fake.invocations == 1 and result["status"] == "ok"
    assert [entry["ligand_id"] for entry in result["results"]] == ["complex_3xATP_HEM"]


# ---------------------------------------------------------------------------
# EC3. Screening is untouched
# ---------------------------------------------------------------------------

def test_co_dock_defaults_to_false(tmp_path):
    """EC3: "`co_dock` defaults to false; a run with distinct ligands and no `co_dock` docks
    one invocation per ligand, one result entry each"."""
    run = runner(tmp_path)

    with moldina() as fake:
        result = dock(run, tmp_path, ("ATP", "HEM"))

    assert fake.invocations == 2
    assert [fake.ligands(i) for i in (0, 1)] == [prepared(tmp_path, "ATP"), prepared(tmp_path, "HEM")]
    assert result["co_dock"] is False and result["total"] == 2 and result["successful"] == 2
    for entry in result["results"]:
        assert entry["affinity_scope"] == "ligand" and entry["co_dock"] is False
        assert "ligand_path" in entry and "ligand_paths" not in entry
        assert Path(entry["output_path"]).name == f"{entry['ligand_id']}_out.pdbqt"


def test_one_ligand_with_co_dock_is_a_no_op(tmp_path):
    """Design decision 5: "`co_dock` with a single ligand is a no-op, not an error: the result
    records `co_dock: false` and `affinity_scope: "ligand"`, because that is what the
    invocation did"."""
    run = runner(tmp_path)

    with moldina() as fake:
        result = dock(run, tmp_path, ("ATP",), co_dock=True)

    assert fake.invocations == 1 and fake.ligands() == prepared(tmp_path, "ATP")
    assert result["co_dock"] is False
    [entry] = result["results"]
    assert entry["ligand_id"] == "ATP" and entry["affinity_scope"] == "ligand"
    assert entry["co_dock"] is False and "ligand_path" in entry


# ---------------------------------------------------------------------------
# EC4. A bounded assembly
# ---------------------------------------------------------------------------

def test_more_copies_than_the_cap_are_refused_before_any_file_is_written(tmp_path):
    """EC4: "A co-dock call with more ligands than `MAX_CO_DOCK_LIGANDS` (checked-in default 4)
    is refused as `-32000` before any file is written, naming the count and the limit".

    Five copies of the PSO default need 3000 s, inside the one-hour tool limit, so only the
    count is broken here -- the budget refusal cannot stand in for this one."""
    run = runner(tmp_path)
    module = _runner_module()
    assert _budget(5) <= 3600

    with moldina() as fake:
        with pytest.raises(module.CoDockLimitError) as raised:
            dock(run, tmp_path, tuple(f"L{i}" for i in range(5)), co_dock=True)

    assert isinstance(raised.value, ValueError)  # a ValueError is what mcp_base answers -32000 to
    assert str(raised.value) == (
        "co_dock asked for 5 ligands; at most 4 fit one box (MAX_CO_DOCK_LIGANDS)"
    )
    assert fake.invocations == 0
    assert files_under(tmp_path / "docking_results") == []


def test_the_cap_itself_is_allowed(tmp_path):
    """EC4: the limit is inclusive -- four copies dock, five do not."""
    run = runner(tmp_path)

    with moldina() as fake:
        result = dock(run, tmp_path, tuple("ATP" for _ in range(4)), co_dock=True)

    assert fake.invocations == 1 and len(fake.ligands()) == 4
    assert [entry["ligand_id"] for entry in result["results"]] == ["complex_4xATP"]


def test_the_cap_is_configurable_and_does_not_limit_screening(tmp_path, monkeypatch):
    """EC4 with `MAX_CO_DOCK_LIGANDS` set; EC3: a screening run of more ligands than the cap
    is untouched by it (the cap is a co-dock rule only)."""
    run = runner(tmp_path)
    module = _runner_module()
    monkeypatch.setenv("MAX_CO_DOCK_LIGANDS", "2")

    with moldina() as fake:
        with pytest.raises(module.CoDockLimitError) as raised:
            dock(run, tmp_path, ("ATP", "ATP", "HEM"), co_dock=True)
        screening = dock(run, tmp_path, ("ATP", "HEM", "NAD"), output="screened")

    assert "3 ligands" in str(raised.value) and "at most 2" in str(raised.value)
    assert fake.invocations == 3 and screening["successful"] == 3


@pytest.mark.parametrize("value", ["1", "17", "0", "-2", "four", "", "2.5"])
def test_an_out_of_bounds_cap_stops_the_service_at_startup(value):
    """EC4: "an out-of-bounds value of the variable stops the service at startup with the
    variable named"."""
    from common.config import ConfigError, load_server_settings

    with pytest.raises(ConfigError) as raised:
        load_server_settings({"MAX_CO_DOCK_LIGANDS": value})

    assert raised.value.variable == "MAX_CO_DOCK_LIGANDS"
    assert "MAX_CO_DOCK_LIGANDS" in str(raised.value)


def test_the_caps_default_and_bounds_are_checked_in():
    """EC4: "checked-in default 4, bounds 2-16"."""
    from common import config

    assert config.MAX_CO_DOCK_LIGANDS_DEFAULT == 4
    assert config.MAX_CO_DOCK_LIGANDS_BOUNDS == (2, 16)
    assert config.MAX_CO_DOCK_LIGANDS_ENV == "MAX_CO_DOCK_LIGANDS"
    assert config.get_max_co_dock_ligands() == 4


@pytest.mark.parametrize("value, expected", [("2", 2), ("16", 16), (" 4 ", 4)])
def test_the_cap_reads_its_environment_variable(value, expected, monkeypatch):
    """EC4: an in-bounds value is read, and the startup check accepts it."""
    from common import config

    monkeypatch.setenv("MAX_CO_DOCK_LIGANDS", value)

    assert config.get_max_co_dock_ligands() == expected
    config.load_server_settings({"MAX_CO_DOCK_LIGANDS": value})  # the startup check's other half


# ---------------------------------------------------------------------------
# EC9. A budget past the service's own runtime limit is refused, not discovered
# ---------------------------------------------------------------------------

BUDGET_REFUSAL = (
    "co-docking 3 ligands with the vina search needs about 6480 s, past this service's "
    "MAX_JOB_RUNTIME_SECONDS of 3600; co-dock fewer ligands, use the moldina search, "
    "or raise the limit"
)


def test_a_budget_past_the_runtime_limit_is_refused_before_any_file_is_written(tmp_path):
    """EC9: "A co-dock budget larger than the service's own `MAX_JOB_RUNTIME_SECONDS` is
    reported to the caller as the reason the call cannot be made, not discovered as a timeout
    mid-run"; the design's message. Three ligands is inside the cap, so only the budget is
    broken here."""
    run = runner(tmp_path)
    module = _runner_module()
    assert _budget(3, "vina", 8) == 6480

    with moldina() as fake:
        with pytest.raises(module.CoDockBudgetError) as raised:
            dock(run, tmp_path, ("ATP", "ATP", "ATP"), co_dock=True,
                 docking_algorithm="vina", exhaustiveness=8)

    assert isinstance(raised.value, ValueError)  # -32000, like every other refusal
    assert str(raised.value) == BUDGET_REFUSAL
    assert fake.invocations == 0
    assert files_under(tmp_path / "docking_results") == []


def test_a_budget_inside_the_runtime_limit_docks(tmp_path):
    """EC9 at the defaults: "this allows four copies of the PSO search (1920 s) and two of
    Vina's (1920 s)"."""
    run = runner(tmp_path)
    assert _budget(2, "vina", 8) == 1920 and _budget(4, "moldina", 8) == 1920

    with moldina() as fake:
        vina = dock(run, tmp_path, ("ATP", "ATP"), co_dock=True, docking_algorithm="vina",
                    exhaustiveness=8, output="vina_run")
        pso = dock(run, tmp_path, ("ATP", "ATP", "ATP", "ATP"), co_dock=True, output="pso_run")

    assert fake.invocations == 2
    assert vina["results"][0]["ligand_id"] == "complex_2xATP"
    assert pso["results"][0]["ligand_id"] == "complex_4xATP"


@pytest.mark.parametrize("limit, refused", [("600", True), ("1920", False), ("7200", False)])
def test_the_refusal_reads_the_services_own_limit(limit, refused, tmp_path, monkeypatch):
    """EC9: the limit is the service's `MAX_JOB_RUNTIME_SECONDS`, not a number of its own; the
    message names the estimate and that limit."""
    run = runner(tmp_path)
    module = _runner_module()
    monkeypatch.setenv("MAX_JOB_RUNTIME_SECONDS", limit)

    with moldina() as fake:
        if refused:
            with pytest.raises(module.CoDockBudgetError) as raised:
                dock(run, tmp_path, ("ATP", "ATP"), co_dock=True, docking_algorithm="vina",
                     exhaustiveness=8)
            assert "1920 s" in str(raised.value) and f"of {limit}" in str(raised.value)
            assert fake.invocations == 0 and files_under(tmp_path / "docking_results") == []
        else:
            dock(run, tmp_path, ("ATP", "ATP"), co_dock=True, docking_algorithm="vina",
                 exhaustiveness=8)
            assert fake.invocations == 1


def test_the_refused_estimate_is_the_one_the_client_uses(tmp_path, monkeypatch):
    """EC9: "the client's timeout and the server's refusal can never disagree" -- the number in
    the refusal is `co_dock_seconds`', which is also the dock step's timeout."""
    from services.llm_orchestrator.orchestrator import docking_timeout_seconds

    run = runner(tmp_path)
    module = _runner_module()
    monkeypatch.setenv("MAX_JOB_RUNTIME_SECONDS", "1000")

    with moldina():
        with pytest.raises(module.CoDockBudgetError) as raised:
            dock(run, tmp_path, ("ATP", "ATP", "ATP"), co_dock=True)

    estimate = _budget(3, "moldina", 8)
    assert f"about {estimate} s" in str(raised.value)
    assert docking_timeout_seconds(3, 1, "moldina", 8, co_dock=True) == estimate


def test_screening_is_not_refused_by_the_co_dock_budget(tmp_path):
    """EC3 and EC9: the co-dock estimate is a co-dock rule; a screening run of the same ligands
    is one invocation each and is never refused by it."""
    run = runner(tmp_path)

    with moldina() as fake:
        result = dock(run, tmp_path, ("ATP", "HEM", "NAD"), docking_algorithm="vina",
                      exhaustiveness=8)

    assert fake.invocations == 3 and result["successful"] == 3


def test_a_call_that_breaks_both_rules_is_refused_by_the_cap_first(tmp_path):
    """EC4 and EC9 together: five Vina copies break the count and the budget, and the cap
    answers -- "the count is the operator's own limit and that message names the one number to
    change". Nothing is written either way."""
    run = runner(tmp_path)
    module = _runner_module()

    with moldina() as fake:
        with pytest.raises(module.CoDockLimitError) as raised:
            dock(run, tmp_path, tuple("ATP" for _ in range(5)), co_dock=True,
                 docking_algorithm="vina", exhaustiveness=8)

    assert not isinstance(raised.value, module.CoDockBudgetError)
    assert str(raised.value) == (
        "co_dock asked for 5 ligands; at most 4 fit one box (MAX_CO_DOCK_LIGANDS)"
    )
    assert fake.invocations == 0 and files_under(tmp_path / "docking_results") == []


# ---------------------------------------------------------------------------
# The assembly id
# ---------------------------------------------------------------------------

ASSEMBLY_IDS = [
    (["ATP.pdbqt", "ATP.pdbqt"], "complex_2xATP"),
    (["ATP.pdbqt", "ATP.pdbqt", "HEM.pdbqt"], "complex_2xATP_HEM"),
    (["HEM.pdbqt", "ATP.pdbqt", "ATP.pdbqt"], "complex_HEM_2xATP"),
    (["ATP.pdbqt", "HEM.pdbqt", "ATP.pdbqt"], "complex_2xATP_HEM"),
    (["ATP.pdbqt"], "complex_ATP"),
    (["ATP.pdbqt", "HEM.pdbqt"], "complex_ATP_HEM"),
    (["/a/b/ATP$1.pdbqt", "/a/b/ATP$1.pdbqt"], "complex_2xATP_1"),
]


@pytest.mark.parametrize("paths, expected", ASSEMBLY_IDS)
def test_the_assembly_id_names_every_distinct_stem_with_its_count(paths, expected):
    """Design: ""complex_" followed by each distinct stem in first-appearance order joined with
    `_`, a stem repeated n times written `<n>x<stem>`, each stem through `sanitize_filename`"."""
    assert _runner_module().assembly_ligand_id(paths) == expected


LONG_STEMS = ("ligand_number_one", "ligand_number_two", "ligand_number_three", "ligand_number_four")


def test_a_long_assembly_id_becomes_a_count():
    """Design: "Longer than 64 characters it becomes `complex_<N>ligands`, so a filename stays
    inside every filesystem's limit"."""
    paths = [f"/prepared/{stem}.pdbqt" for stem in LONG_STEMS]
    assert len("complex_" + "_".join(LONG_STEMS)) > 64

    assembly = _runner_module().assembly_ligand_id(paths)

    assert assembly == "complex_4ligands" and len(assembly) <= 64


def test_the_assembly_id_is_the_file_name_of_a_long_assembly(tmp_path):
    """EC1 and the job-folder contract: whatever the id becomes, the pose file carries it."""
    run = runner(tmp_path)

    with moldina() as fake:
        result = dock(run, tmp_path, LONG_STEMS, co_dock=True)

    [entry] = result["results"]
    assert Path(fake.out()).name == f"{entry['ligand_id']}_out.pdbqt"
    assert len(Path(fake.out()).name) <= 80
