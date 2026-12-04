"""Stage 5 acceptance — real redocking runs, judged from outside the tier (validation tier).

Exit criteria proved here (docs/stages/5/stage.md):
- EC1 `python3 -m pytest -m validation` re-docks all three complexes and reports, per complex,
  every repeat's best-pose RMSD, the mode affinities and the elapsed seconds, for both search
  algorithms
- EC2 the hard gate: at least one of three repeats of the default PSO search within 2.0 Å
  in-place RMSD, with the median recorded; and the Vina cross-check gated per complex as the
  baseline says (6W63's Vina number recorded, not gated)
- EC3 every run is evidence about the trustworthy preparation path, asserted per complex
- EC4 every affinity statistic is inside its committed tolerance
- EC5 one full run finishes inside the 10-minute budget (Q7)
- EC6 the owner's running stack is untouched
- EC7 a complex that misses its gate fails with its measured numbers

How it works, and why it works this way: the tier is run as its own process, exactly as the
stage publishes it, with `DOCKING_VALIDATION_REPORT` pointing at a host file outside the
repository. The checks then read that report, so the numbers come from the real run but the
*judging* is done here, by code the builder does not own — and the owner's-stack checks
(containers, compose projects, file mtimes) are taken from outside the tier rather than trusted
from inside it. EC7 gets a second run, against a baseline whose gates are impossible
(`DOCKING_VALIDATION_BASELINE`), because nothing else can make a passing run miss.

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/5 -m validation -p no:cacheprovider

Two tier runs, so about twice the design's measured ~6 minutes. The statistics compared are the
ones EC2 and EC4 name: the best of the three PSO repeats against the gate, the median of their
best affinities against the affinity baseline, and the single Vina run as it is.
"""

from __future__ import annotations

import pytest
from stage5_support import (
    ALGORITHMS,
    BUDGET_SECONDS,
    COMPLEXES,
    GATES,
    LIGAND_FACTS,
    OWNER_TREES,
    POSE_FACTS,
    RECEPTOR_FACTS,
    STATISTIC,
    THROWAWAY_PREFIX,
    TIER_REPEATS,
    affinity_statistic,
    baseline_complexes,
    baseline_json,
    doctored_baseline,
    gate_statistic,
    load_redocking,
    median,
    mentions_number,
    owner_containers,
    preparation_versions_in_code,
    read_report,
    report_run,
    run_validation_tier,
    tree_mtimes,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.validation]

IMPOSSIBLE_GATE = 0.01


@pytest.fixture(scope="module")
def tier(tmp_path_factory):
    """One redocking run, with the owner's stack photographed before and after it."""
    report_path = tmp_path_factory.mktemp("stage5-validation") / "report.json"
    containers_before = owner_containers()
    mtimes_before = tree_mtimes(*OWNER_TREES)
    run = run_validation_tier(report_path)
    return {
        **run,
        "report_path": report_path,
        "containers_before": containers_before,
        "containers_after": owner_containers(),
        "mtimes_before": mtimes_before,
        "mtimes_after": tree_mtimes(*OWNER_TREES),
    }


@pytest.fixture(scope="module")
def report(tier):
    return read_report(tier["report_path"], tier)


@pytest.fixture(scope="module")
def measured(report):
    return baseline_complexes(report)


@pytest.fixture(scope="module")
def baseline():
    return baseline_complexes(baseline_json())


def facts(entry: dict, block: str) -> dict:
    found = entry.get(block)
    assert isinstance(found, dict) and found, (
        f"{entry.get('pdb_id')}: the report carries no `{block}` block, so nothing says which "
        f"preparation path produced the pose (found {sorted(entry)})"
    )
    return found


# ---------------------------------------------------------------------------
# EC1 — the run and its report
# ---------------------------------------------------------------------------

def test_the_validation_tier_passes_against_a_throwaway_stack(tier):
    """EC1: the published command re-docks all three complexes. A non-zero exit is the tier's
    own verdict on its gates; its output is the finding."""
    assert tier["returncode"] == 0, (
        f"`{' '.join(tier['command'])}` exited {tier['returncode']}:\n{tier['output'][-8000:]}"
    )


@pytest.mark.parametrize("pdb_id", sorted(COMPLEXES))
@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_the_run_reports_every_repeats_rmsd_affinities_and_seconds(measured, pdb_id, algorithm):
    """EC1: "reports, per complex, every repeat's best-pose RMSD, the mode affinities and the
    elapsed seconds, for both search algorithms" — three PSO repeats, one Vina run."""
    assert pdb_id in measured, f"the report does not cover {pdb_id} (it has {sorted(measured)})"
    run = report_run(measured[pdb_id], algorithm)
    repeats = TIER_REPEATS[algorithm]

    assert len(run["rmsds"]) == repeats
    assert all(value >= 0.0 for value in run["rmsds"]), run["rmsds"]
    assert all(value > 0.0 for value in run["seconds"]), run["seconds"]
    for index, modes in enumerate(run["affinities"], start=1):
        assert modes == sorted(modes), f"{pdb_id}/{algorithm} repeat {index}: modes not ranked: {modes}"
        assert modes[0] < 0.0, (
            f"{pdb_id}/{algorithm} repeat {index}: the best affinity is not negative: {modes[0]} "
            "kcal/mol (the design measured +30 to +63 on receptors built by the fallback writer)"
        )


def test_the_report_names_the_images_the_numbers_came_from(report):
    """The design's stale-tag risk: a number that cannot be traced to an image tag cannot be
    compared with the baseline's."""
    assert str(report.get("image_tag", "")).strip(), f"no image tag in the report: {sorted(report)}"


# ---------------------------------------------------------------------------
# EC2 — the gates
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("pdb_id", sorted(COMPLEXES))
def test_the_best_of_the_three_pso_repeats_is_within_two_angstrom(measured, baseline, pdb_id):
    """EC2, the hard gate: "for each complex, at least one of three repeats of the default PSO
    search (`docking_algorithm: "moldina"`, `population: 500`) puts the best-affinity pose
    within 2.0 Å in-place RMSD of the crystal pose".

    Judged with the harness's own `rmsd_finding` against the gate the baseline carries, so the
    number and the gate both come from committed data. The failure names all three repeats
    (EC7).
    """
    run = report_run(measured[pdb_id], "moldina")
    gate = baseline[pdb_id]["runs"]["moldina"]["rmsd_gate"]
    assert gate is not None and float(gate) == GATES[pdb_id]["moldina"], (
        f"{pdb_id}: the PSO gate must be the hard {GATES[pdb_id]['moldina']} A gate, baseline says {gate}"
    )

    best = gate_statistic("moldina", run["rmsds"])
    finding = load_redocking().rmsd_finding(best, float(gate))
    assert finding is None, (
        f"{pdb_id}: no PSO repeat found the crystal pose — repeats {run['rmsds']} A, best {best} A. "
        f"{finding} The threshold is never relaxed to make the stage close: swap the complex, "
        "raise exhaustiveness or the population within the cost budget, or accept two of three "
        "with the third documented (owner, 2026-12-01)."
    )


@pytest.mark.parametrize("pdb_id", sorted(COMPLEXES))
def test_the_three_pso_repeats_support_a_median_and_none_is_absurd(measured, baseline, pdb_id):
    """EC2: "The median of the three repeats is recorded beside the gate as the drift signal".

    The median is a signal, not a gate (the design says so), so this check is deliberately
    weak: three repeats must be there for a median to exist, and the median must be inside the
    docking box — a median further than the box means the search is not finding the site at all,
    which the best-of-three gate alone could still pass. The committed median is named in the
    message, for the owner reading a drift.
    """
    run = report_run(measured[pdb_id], "moldina")
    assert len(run["rmsds"]) == 3, run["rmsds"]

    now = median(run["rmsds"])
    committed = float(baseline[pdb_id]["runs"]["moldina"]["rmsd_median"])
    box = min(baseline[pdb_id]["box_size"])
    assert now <= box, (
        f"{pdb_id}: the median PSO RMSD is {now} A (repeats {run['rmsds']}) against the committed "
        f"{committed} A — further than the {box} A box, so the search is not finding the site"
    )


@pytest.mark.parametrize("pdb_id", sorted(COMPLEXES))
def test_the_vina_run_is_gated_exactly_as_the_baseline_says(measured, baseline, pdb_id):
    """EC2, the Vina cross-check: "one Vina-mode run per complex, recorded, gated per complex as
    the baseline says — 1HSG and 1STP at 2.0 Å …, 6W63 recorded without a mode-1 gate".

    A `null` gate means recorded, not gated: the number must still be there, with the baseline's
    note saying why it carries no gate (Vina ranks an X77 pose 6.19-6.23 Å away first).
    """
    run = report_run(measured[pdb_id], "vina")
    recorded = baseline[pdb_id]["runs"]["vina"]
    gate = recorded["rmsd_gate"]
    assert (None if gate is None else float(gate)) == GATES[pdb_id]["vina"], (
        f"{pdb_id}: the Vina gate is {gate}, not {GATES[pdb_id]['vina']}"
    )

    assert len(run["rmsds"]) == 1, run["rmsds"]
    if gate is None:
        assert str(recorded.get("note", "")).strip(), (
            f"{pdb_id}: an ungated Vina number must carry the note that says why"
        )
        return
    finding = load_redocking().rmsd_finding(gate_statistic("vina", run["rmsds"]), float(gate))
    assert finding is None, f"{pdb_id} (Vina, {STATISTIC['vina']}): {finding}"


# ---------------------------------------------------------------------------
# EC3 — the preparation path behind every number
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("pdb_id", sorted(COMPLEXES))
def test_the_run_is_evidence_about_the_trustworthy_preparation_path(measured, pdb_id):
    """EC3: "the receptor reports `conversion_method: "meeko_polymer"`, `charges: "amber"`,
    `ph_method: "propka"`; the ligand reports `conversion_method: "meeko"` with
    `ph_applied: true`; the pose conversion reports `conversion_method: "meeko"`; both
    `preparation_version` values equal the repository's `PREPARATION_VERSION` constants; and the
    receptor's `dropped_residues` names the native ligand, so the pose was docked into an apo
    receptor"."""
    entry = measured[pdb_id]
    versions = preparation_versions_in_code()
    receptor, ligand, poses = facts(entry, "receptor"), facts(entry, "ligand"), facts(entry, "poses")

    for key, value in RECEPTOR_FACTS.items():
        assert receptor.get(key) == value, f"{pdb_id} receptor: {key} is {receptor.get(key)!r}, not {value!r}"
    for key, value in LIGAND_FACTS.items():
        assert ligand.get(key) == value, f"{pdb_id} ligand: {key} is {ligand.get(key)!r}, not {value!r}"
    for key, value in POSE_FACTS.items():
        assert poses.get(key) == value, f"{pdb_id} pose conversion: {key} is {poses.get(key)!r}, not {value!r}"

    assert receptor.get("preparation_version") == versions["receptor"], receptor
    assert ligand.get("preparation_version") == versions["ligand"], ligand

    dropped = [str(name).upper() for name in (receptor.get("dropped_residues") or [])]
    comp_id = COMPLEXES[pdb_id]["comp_id"]
    assert comp_id in dropped, (
        f"{pdb_id}: the receptor does not report {comp_id} among its dropped residues "
        f"({dropped}), so nothing says the pose was docked into an apo receptor"
    )


# ---------------------------------------------------------------------------
# EC4 — the affinity tolerances
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("pdb_id", sorted(COMPLEXES))
@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_the_affinity_statistic_is_inside_its_committed_tolerance(measured, baseline, pdb_id, algorithm):
    """EC4: "±1.0 kcal/mol on the median of the PSO repeats … and ±0.5 on the single Vina
    number"; "an affinity outside tolerance fails with its measured number, to be explained or
    re-baselined deliberately, never waved through" — judged by the harness's own
    `affinity_finding` against the committed baseline."""
    run = report_run(measured[pdb_id], algorithm)
    recorded = baseline[pdb_id]["runs"][algorithm]
    statistic = affinity_statistic(algorithm, run["best_affinities"])

    finding = load_redocking().affinity_finding(
        statistic, float(recorded["affinity_baseline"]), float(recorded["affinity_tolerance"])
    )
    assert finding is None, (
        f"{pdb_id}/{algorithm}: {finding} (per-repeat best affinities {run['best_affinities']})"
    )


# ---------------------------------------------------------------------------
# EC5 and Q7 — the runtime budget
# ---------------------------------------------------------------------------

def test_one_full_run_finishes_inside_the_wall_clock_budget(tier, report):
    """EC5: "One full run finishes inside 10 minutes wall clock on the owner's host (measured:
    ~6 minutes with the owner's stack and other projects running)" (Q7). The report's own
    elapsed seconds are the measurement; this launcher's wall clock, which also pays for
    bringing the stack up, is named in the message."""
    elapsed = report.get("elapsed_seconds")
    assert isinstance(elapsed, (int, float)), f"the report records no `elapsed_seconds`: {sorted(report)}"
    assert float(elapsed) <= BUDGET_SECONDS, (
        f"the run took {float(elapsed):.0f} s, over the {BUDGET_SECONDS} s budget "
        f"(this launcher, stack included, took {tier['wall_clock']:.0f} s)"
    )


# ---------------------------------------------------------------------------
# EC6 — the owner's stack is untouched
# ---------------------------------------------------------------------------

def test_the_run_used_a_throwaway_project_and_left_none_behind(tier, report):
    """EC6: "the tier asserts the `dockingtest-` project name it created". Checked from outside:
    every compose project that appeared while the tier ran is a throwaway one, and none of them
    is still up afterwards."""
    project = str(report.get("project", ""))
    assert project.startswith(THROWAWAY_PREFIX), f"the report names the project {project!r}"

    appeared = tier["projects_during"] - tier["projects_before"]
    strays = sorted(name for name in appeared if not name.startswith(THROWAWAY_PREFIX))
    assert not strays, f"the tier brought up a project that is not a throwaway one: {strays}"
    left = sorted(name for name in tier["projects_after"] - tier["projects_before"])
    assert not left, f"the tier left a compose project running: {left}"


def test_the_owners_containers_are_the_same_containers_as_before(tier):
    """EC6: "the `mcp-*` containers' ids and start times … are unchanged across the run"."""
    before, after = tier["containers_before"], tier["containers_after"]
    changed = {name: (before.get(name), after.get(name))
               for name in sorted(set(before) | set(after))
               if before.get(name) != after.get(name)}
    assert not changed, f"the owner's containers changed across the run: {changed}"


def test_nothing_under_the_repositorys_output_and_cache_folders_changed(tier):
    """EC6: "the mtimes under the repository's `orchestrator_output/` and `cache/` are unchanged
    across the run" — the throwaway project has its own volumes, so the tier writes none of the
    owner's job folders."""
    before, after = tier["mtimes_before"], tier["mtimes_after"]
    changed = sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path))
    assert not changed, (
        f"{len(changed)} entries under {list(OWNER_TREES)} changed across the run: {changed[:20]}"
    )


# ---------------------------------------------------------------------------
# EC7 — what a miss looks like
# ---------------------------------------------------------------------------

def test_a_complex_that_misses_its_gate_fails_with_its_measured_numbers(tmp_path_factory):
    """EC7: "A complex that misses its gate fails the test with its measured numbers (all three
    repeats) and the stage stops for the owner".

    The only way to make a passing run miss: a second run against a baseline whose every gate
    is 0.01 Å, handed over through `DOCKING_VALIDATION_BASELINE` (the design's own reason for
    that variable). The tier must then fail, its output must carry the gate it missed and one of
    the RMSDs it measured — not a bare `assert False` — and it must still write its report, so
    the owner can read the numbers of a failed run.
    """
    folder = tmp_path_factory.mktemp("stage5-miss")
    baseline_path = doctored_baseline(folder / "impossible_baseline.json", IMPOSSIBLE_GATE)
    report_path = folder / "report.json"
    run = run_validation_tier(report_path, baseline_path=baseline_path)
    output = run["output"]

    assert run["returncode"] != 0, (
        f"every gate was {IMPOSSIBLE_GATE} A and the tier still passed:\n{output[-4000:]}"
    )
    assert mentions_number(output, IMPOSSIBLE_GATE), (
        f"the failure does not name the gate it missed:\n{output[-4000:]}"
    )
    missed = read_report(report_path, run)
    rmsds = [value
             for entry in baseline_complexes(missed).values()
             for algorithm in ALGORITHMS
             for value in report_run(entry, algorithm)["rmsds"]]
    assert any(mentions_number(output, value) for value in rmsds), (
        f"the failure names none of the RMSDs it measured {rmsds}:\n{output[-4000:]}"
    )
