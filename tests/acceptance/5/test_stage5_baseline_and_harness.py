"""Stage 5 acceptance — the committed baseline, the benchmark note and the tier's machinery.

Exit criteria proved here (docs/stages/5/stage.md):
- EC2 the gates are per complex per algorithm, taken from the baseline: the best of three PSO
  repeats against 2.0 Å, the single Vina run against 2.0 Å on 1HSG and 1STP, and 6W63's Vina
  number recorded without a gate, with the reason written down
- EC4 the baseline is committed with the design's five repeats per complex per setting, the
  gates, and the affinity tolerances the owner set on 2026-12-04 (±1.0 on the PSO median, ±0.5
  on the single Vina number), each recorded statistic re-derived from its own repeats
- EC5 the wall-clock budget is recorded in `docs/benchmarks/redocking.md` (Q7)
- EC7 a miss stops for the owner with the named options, and the threshold is never relaxed
- EC6 the tier cannot touch the owner's stack: the one-off chemistry container is a dev-profile
  service that mounts the repository read-only and writes into the throwaway project's own
  volumes, never the repository's `cache/` and `orchestrator_output/`
- Q6 the new tier is opt-in: a plain `pytest` selects none of it

All host tier: text, JSON and YAML, plus two inner pytest collections. Nothing here starts a
container.
"""

from __future__ import annotations

import pytest
from stage5_support import (
    ALGORITHMS,
    BOX_1HSG,
    BUDGET_SECONDS,
    CENTRE_1HSG,
    COMPLEXES,
    DESIGN_REPEATS,
    GATES,
    SETTINGS,
    STATISTIC,
    TIER_REPEATS,
    TOLERANCE,
    baseline_complexes,
    baseline_json,
    compose_services,
    environment_map,
    gate_statistic,
    median,
    read_text,
    selected_ids,
    service_block,
)

pytestmark = pytest.mark.acceptance

NOTE = "docs/benchmarks/redocking.md"
BASE_COMPOSE = "docker-compose.yml"
HARNESS_COMPOSE = "docker/compose.harness.yml"
CHEMISTRY_TEST = "tests/acceptance/5/test_stage5_rmsd_chemistry.py"


@pytest.fixture(scope="module")
def baseline():
    return baseline_json()


@pytest.fixture(scope="module")
def complexes(baseline):
    return baseline_complexes(baseline)


# ---------------------------------------------------------------------------
# EC4 — the committed baseline
# ---------------------------------------------------------------------------

def test_the_baseline_records_the_validation_set_the_owner_decided(complexes):
    """EC4 with the plan's 2026-12-03 decision: 1HSG/MK1, 6W63/X77 and 1STP/BTN, with the
    ligand sizes the design measured, and the chain, residue, centre and box that
    `crystal_ligand` and the box are derived from."""
    assert sorted(complexes) == sorted(COMPLEXES)
    for pdb_id, promised in COMPLEXES.items():
        entry = complexes[pdb_id]
        assert entry["comp_id"] == promised["comp_id"], entry
        assert entry["heavy_atoms"] == promised["heavy_atoms"], entry
        assert entry["rotatable_bonds"] == promised["rotatable_bonds"], entry
        assert str(entry["chain"]).strip(), f"{pdb_id}: the deposited instance needs its chain: {entry}"
        assert str(entry["res_num"]).strip(), f"{pdb_id}: the deposited instance needs its residue: {entry}"
        assert len(entry["centre"]) == 3, entry
        assert len(entry["box_size"]) == 3, entry


def test_the_box_the_design_published_for_1hsg_is_the_one_committed(complexes):
    """EC4: "size per axis … recorded in the baseline so the box is never re-derived
    differently" — the design published 1HSG's centre and box, so they are fixed here."""
    entry = complexes["1HSG"]
    assert entry["centre"] == pytest.approx(CENTRE_1HSG, abs=1e-9)
    assert entry["box_size"] == pytest.approx(BOX_1HSG, abs=1e-9)


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_the_baseline_records_the_design_repeats_and_the_settings_they_used(complexes, algorithm):
    """EC4: "the design's five repeats per complex per setting", and EC2's settings — PSO at
    `population: 500`, Vina at `exhaustiveness: 8`, both at `num_modes: 9, cpu: 4`. Numbers
    measured under other settings cannot be compared with the tier's."""
    for pdb_id, entry in sorted(complexes.items()):
        run = entry["runs"][algorithm]
        for key in ("rmsd", "affinity", "seconds"):
            assert len(run[key]) == DESIGN_REPEATS, (
                f"{pdb_id}/{algorithm}: {DESIGN_REPEATS} design repeats of `{key}`, got {run[key]}"
            )
        settings = {key: value for key, value in run["settings"].items() if key in SETTINGS[algorithm]}
        assert settings == SETTINGS[algorithm], f"{pdb_id}/{algorithm}: settings {run['settings']}"
        assert run["statistic"] == STATISTIC[algorithm], f"{pdb_id}/{algorithm}: {run['statistic']}"


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_every_recorded_tolerance_is_the_one_the_owner_set(complexes, algorithm):
    """EC4: "±1.0 kcal/mol on the median of the PSO repeats … and ±0.5 on the single Vina
    number" (owner, 2026-12-04), and the affinity baseline is the median of the repeats it
    summarises — derived here, so neither can drift without the numbers behind it."""
    for pdb_id, entry in sorted(complexes.items()):
        run = entry["runs"][algorithm]
        affinities = [float(value) for value in run["affinity"]]

        assert float(run["affinity_tolerance"]) == TOLERANCE[algorithm], (
            f"{pdb_id}/{algorithm}: the owner set ±{TOLERANCE[algorithm]}, "
            f"the baseline records ±{run['affinity_tolerance']}"
        )
        assert float(run["affinity_baseline"]) == pytest.approx(median(affinities), abs=1e-9), (
            f"{pdb_id}/{algorithm}: the baseline affinity {run['affinity_baseline']} is not the "
            f"median of its own repeats {affinities} ({median(affinities)})"
        )


def test_the_recorded_pso_median_is_the_median_of_its_repeats(complexes):
    """EC2: "The median of the three repeats is recorded beside the gate as the drift signal" —
    so the number committed as the drift signal is the median of the repeats it came from."""
    for pdb_id, entry in sorted(complexes.items()):
        run = entry["runs"]["moldina"]
        rmsds = [float(value) for value in run["rmsd"]]
        assert float(run["rmsd_median"]) == pytest.approx(median(rmsds), abs=1e-9), (
            f"{pdb_id}: `rmsd_median` {run['rmsd_median']} is not the median of {rmsds}"
        )


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_every_gate_is_the_one_the_owner_set_and_the_design_numbers_pass_it(complexes, algorithm):
    """EC2: the hard gate is the best of the PSO repeats within 2.0 Å; the Vina run is gated at
    2.0 Å on 1HSG and 1STP and recorded without a gate on 6W63.

    Applied here to the design's own repeats, under each run's own `statistic`: a baseline whose
    committed numbers would not pass its own gate ships a failure. 1HSG's 5.949 Å and 1STP's
    7.830 Å PSO repeats are *expected* to be there — the best of the repeats is what is gated.
    """
    for pdb_id, entry in sorted(complexes.items()):
        run = entry["runs"][algorithm]
        gate = run["rmsd_gate"]
        rmsds = [float(value) for value in run["rmsd"]]
        assert (None if gate is None else float(gate)) == GATES[pdb_id][algorithm], (
            f"{pdb_id}/{algorithm}: the gate is {gate}, not {GATES[pdb_id][algorithm]}"
        )
        if gate is None:
            assert str(run.get("note", "")).strip(), (
                f"{pdb_id}/{algorithm}: a recorded-not-gated number must say why it is not gated"
            )
            continue
        if STATISTIC[algorithm] == "best_of_repeats":
            assert gate_statistic(algorithm, rmsds) <= float(gate), f"{pdb_id}: best of {rmsds} over {gate} A"
        else:
            assert max(rmsds) <= float(gate), (
                f"{pdb_id}/{algorithm}: a single run is gated, so every design repeat must be "
                f"inside {gate} A: {rmsds}"
            )


def test_the_tier_repeats_and_the_budget_are_the_numbers_the_stage_promised(baseline):
    """EC2 and EC5: three PSO repeats and one Vina run per complex, inside a 10-minute budget."""
    assert {key: int(value) for key, value in baseline["tier_repeats"].items()} == TIER_REPEATS
    assert float(baseline["budget_seconds"]) == BUDGET_SECONDS


def test_the_baseline_records_the_host_its_numbers_came_from(baseline):
    """Q7: a runtime number means nothing without the machine it was measured on."""
    host = baseline.get("host") or {}
    assert host.get("cpu_limit"), f"no cpu limit recorded: {host}"
    assert host.get("memory_limit"), f"no memory limit recorded: {host}"


# ---------------------------------------------------------------------------
# EC5 and EC7 — the benchmark note
# ---------------------------------------------------------------------------

def test_the_benchmark_note_says_how_to_re_run_the_tier_and_what_it_may_cost():
    """EC5: "the budget is recorded in `docs/benchmarks/redocking.md` (Q7)", the scope's "a
    `docs/benchmarks/` note on how to re-run it", and the design's single-run invocation, since
    `-m validation` alone docks everything twice."""
    text = read_text(NOTE)
    lowered = text.lower()
    assert "-m validation" in text, f"{NOTE} does not give the command that re-runs the tier"
    assert "tests/validation" in text, (
        f"{NOTE} does not give the single-run invocation; `-m validation` alone runs the tier twice"
    )
    assert "DOCKING_IMAGE_TAG" in text, (
        f"{NOTE} must say which images the run uses; the design's risk is a stale tag"
    )
    for pdb_id in COMPLEXES:
        assert pdb_id.lower() in lowered, f"{NOTE} does not name {pdb_id}"
    assert str(BUDGET_SECONDS) in text or "10 minutes" in lowered, (
        f"{NOTE} does not record the wall-clock budget"
    )


def test_the_benchmark_note_explains_the_two_measured_properties_the_gates_rest_on():
    """EC2: the three PSO repeats exist because the seedless search misses about one run in
    five, and 6W63's Vina number is recorded without a gate "documented in
    `docs/benchmarks/redocking.md` as a measured property of Vina's ranking on this ligand, not
    as a defect"."""
    lowered = read_text(NOTE).lower()
    for word in ("repeat", "stochastic", "6w63", "rank"):
        assert word in lowered, f"{NOTE} does not mention `{word}`"
    assert "6.1" in lowered or "6.2" in lowered, (
        f"{NOTE} does not record how far Vina's top-ranked X77 pose sits from the crystal pose"
    )


def test_the_benchmark_note_names_the_options_on_a_miss():
    """EC7: "the stage stops for the owner with the named options — swap the complex, raise
    exhaustiveness or the population within the cost budget, or accept two of three with the
    third documented. The threshold is never relaxed to make the stage close"."""
    lowered = read_text(NOTE).lower()
    for word in ("miss", "swap", "exhaustiveness", "population", "threshold"):
        assert word in lowered, f"{NOTE} does not mention `{word}`, one of EC7's named options"


def test_claude_md_documents_the_validation_tier_and_the_chemistry_seam():
    """The design's Files table: `CLAUDE.md` gains the validation-tier command and this stage's
    RDKit checks in the chemistry-tier file list, "so the RDKit seams run in the CI `chemistry`
    job"."""
    text = read_text("CLAUDE.md")
    assert "-m validation" in text
    assert NOTE in text, f"CLAUDE.md does not point at {NOTE}"
    assert CHEMISTRY_TEST in text, (
        f"CLAUDE.md's chemistry-tier file list does not include {CHEMISTRY_TEST}, so the CI "
        "chemistry job would not run the RMSD checks"
    )


def test_the_glossary_defines_redocking_validation():
    """The design's Files table: a **Redocking validation** entry, "because **Redock** already
    means a rerun from the dock step and the two senses would otherwise collide"."""
    text = read_text("GLOSSARY.md")
    assert "**Redocking validation**" in text, "GLOSSARY.md has no Redocking validation entry"
    assert "**Redock**" in text, "the existing Redock entry must stay, so the two senses are both defined"


def test_the_architecture_doc_names_the_new_tier_and_its_container():
    """The design's level check: "`docs/architecture.md` needs only the new tier and the
    `chem-runner` service in its tooling section"."""
    lowered = read_text("docs/architecture.md").lower()
    assert "chem-runner" in lowered
    assert "redocking" in lowered


# ---------------------------------------------------------------------------
# EC6 — the one-off chemistry container cannot reach the owner's files
# ---------------------------------------------------------------------------

def test_chem_runner_is_a_dev_profile_service_on_the_chemistry_image():
    """The design's "Compose service added": the tier runs inside an image that has RDKit, and
    it is a `dev` profile service, so no plain `up` ever starts it."""
    service = compose_services(BASE_COMPOSE).get("chem-runner")
    assert service, f"{BASE_COMPOSE} has no `chem-runner` service"
    assert service.get("profiles") == ["dev"], service.get("profiles")
    assert service.get("image") == "mcp-ligand-preparer:${DOCKING_IMAGE_TAG:-latest}", service.get("image")
    assert service.get("working_dir") == "/workspace", service.get("working_dir")
    assert environment_map(service).get("PYTHONPATH") == "/workspace", environment_map(service)
    assert "mcp-network" in (service.get("networks") or []), service.get("networks")
    volumes = [str(entry) for entry in (service.get("volumes") or [])]
    assert any(entry.startswith("./:/workspace") and entry.endswith(":ro") for entry in volumes), volumes


def test_the_throwaway_override_keeps_chem_runner_off_the_repositorys_folders():
    """EC6: "the mtimes under the repository's `orchestrator_output/` and `cache/` are
    unchanged across the run" — so in a throwaway project the one-off container writes into the
    project's own volumes (where the inner run leaves
    `/app/cache/validation/<project>/report.json`), exactly as `script-runner` already does, and
    carries no fixed container name that could collide with the owner's stack.
    """
    block = service_block(HARNESS_COMPOSE, "chem-runner")
    assert "container_name: !reset null" in block, block
    assert "volumes: !override" in block, block

    service = compose_services(HARNESS_COMPOSE).get("chem-runner") or {}
    volumes = [str(entry) for entry in (service.get("volumes") or [])]
    assert volumes, f"{HARNESS_COMPOSE}: chem-runner overrides no volumes"
    for entry in volumes:
        host_side = entry.split(":", 1)[0]
        if host_side.startswith("./") or host_side.startswith("../"):
            assert entry.endswith(":ro"), f"a writable repository mount survives the override: {entry}"
            assert host_side == "./", f"a repository sub-folder is still mounted: {entry}"
        else:
            assert host_side.startswith("harness-"), f"not one of the project's own volumes: {entry}"


# ---------------------------------------------------------------------------
# Q6 — the tier is opt-in
# ---------------------------------------------------------------------------

def test_a_plain_pytest_run_selects_none_of_the_validation_tier(tmp_path):
    """Q6: "The default `pytest` invocation opens no socket and writes no repo state" — every
    test that needs the stack, RCSB and the Moldina binary carries the `validation` marker, so a
    default run cannot reach them."""
    default = selected_ids(tmp_path, "tests/validation", "tests/acceptance/5")
    live = [node for node in default if node.startswith("tests/validation")]
    assert not live, f"a default run selects the redocking tier: {live}"
    assert not [node for node in default if "test_stage5_validation_run" in node], default


def test_the_validation_marker_selects_the_tier(tmp_path):
    """EC1: `python3 -m pytest -m validation` is what runs the redocking."""
    selected = selected_ids(tmp_path, "tests/validation", "tests/acceptance/5", "-m", "validation")
    assert [node for node in selected if node.startswith("tests/validation")], selected
    assert [node for node in selected if "test_stage5_validation_run" in node], selected
