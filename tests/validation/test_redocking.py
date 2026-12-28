"""The redocking validation tier: three complexes re-docked through the real services.

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/validation -m validation

Opt-in (`validation`), never in CI: it needs a throwaway compose stack, the Moldina binary and
RCSB. `docs/benchmarks/redocking.md` says how to read a failure and what a miss means.

Two levels, as the `docker` tier uses for the same reason: this module brings the throwaway
project up on the host, measures inside a one-off `chem-runner` container of that project
(`tools/redocking_run.py`, which has RDKit and the services' hostnames), and then judges the
numbers here, against `docs/benchmarks/redocking_baseline.json`. The gates are applied to the
report rather than inside the measuring process, so a failed run still leaves its numbers on
disk for the owner.

What is gated, and why (owner, 2026-12-04): the PSO search misses outright about one run in five,
so the hard gate is the *best* of three repeats within 2.0 A, with the median recorded as the
drift signal. Each repeat is docked with a seed of its own, so the three stay a sample of the
search as users get it, and the report records which seed produced which number. The Vina cross-check runs once and is gated per complex,
because Vina ranks an X77 pose 6.2 A from the crystal pose first on 6W63.
"""

from __future__ import annotations

import json
import os
import shutil
import statistics
from pathlib import Path

import pytest

from tools import redocking
from tools import stack_harness as harness

REPO = Path(__file__).resolve().parents[2]
BASELINE = REPO / "docs" / "benchmarks" / "redocking_baseline.json"
NOTE = "docs/benchmarks/redocking.md"
MISS_OPTIONS = (
    "The threshold is never relaxed to make the stage close (G2, owner 2026-12-01): swap the "
    "complex, raise exhaustiveness or the population within the cost budget, or accept two of "
    f"three with the third documented. See {NOTE}."
)

pytestmark = pytest.mark.validation

#: The owner's folders a throwaway run must not touch.
OWNER_FOLDERS = ("orchestrator_output", "cache")




def _baseline_path() -> Path:
    """The baseline this run is judged against: the committed one unless another is named.

    `DOCKING_VALIDATION_BASELINE` exists so a run can be judged against gates nobody can meet,
    which is the only way to exercise what a miss looks like.
    """
    named = os.environ.get("DOCKING_VALIDATION_BASELINE")
    return Path(named) if named else BASELINE


@pytest.fixture(scope="module")
def measured(tmp_path_factory) -> dict:
    """One redocking run: stack up, measure in a one-off chemistry container, stack down.

    The container gets the baseline and writes its report into a host folder mounted at
    /report, so the numbers outlive `down -v`. The report is also copied to
    `DOCKING_VALIDATION_REPORT` when that names a path, pass or fail.
    """
    work = tmp_path_factory.mktemp("redocking")
    baseline = redocking.load_baseline(_baseline_path())
    (work / "baseline.json").write_text(json.dumps(baseline, indent=2), encoding="utf-8")

    tag = os.environ.get("DOCKING_IMAGE_TAG", "latest")
    stack = harness.ThrowawayStack(tag=tag)
    owner_before = (harness.owner_containers(), harness.tree_mtimes(REPO, *OWNER_FOLDERS))
    with stack:
        result = stack.run(
            "chem-runner", "python", "-I", "tools/redocking_run.py",
            env={"DOCKING_VALIDATION_PROJECT": stack.project,
                 "DOCKING_IMAGE_TAG": tag,
                 "DOCKING_VALIDATION_WORK": "/report",
                 # Forwarded, not read here: the measuring container decides how many repeats it
                 # runs, and the report records the count it used.
                 "DOCKING_VALIDATION_REPEATS": os.environ.get(
                     "DOCKING_VALIDATION_REPEATS",
                     str(baseline["tier_repeats"]["moldina"]))},
            volumes=(f"{work}:/report",),
        )

    report_file = work / "report.json"
    requested = os.environ.get("DOCKING_VALIDATION_REPORT")
    if requested and report_file.exists():
        Path(requested).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(report_file, requested)

    assert report_file.exists(), (
        "the measuring container wrote no report:\n"
        f"{result.stdout[-6000:]}\n{result.stderr[-4000:]}"
    )
    owner_after = (harness.owner_containers(), harness.tree_mtimes(REPO, *OWNER_FOLDERS))
    report = json.loads(report_file.read_text(encoding="utf-8"))
    return {"report": report, "baseline": baseline, "project": stack.project, "tag": tag,
            "owner_before": owner_before, "owner_after": owner_after,
            "returncode": result.returncode, "output": result.stdout + "\n" + result.stderr}


@pytest.fixture(scope="module")
def complexes(measured) -> list[str]:
    return [str(entry["pdb_id"]).upper() for entry in measured["baseline"]["complexes"]]


def _entry(measured: dict, pdb_id: str) -> dict:
    for entry in measured["report"]["complexes"]:
        if str(entry["pdb_id"]).upper() == pdb_id.upper():
            return entry
    raise AssertionError(
        f"the report does not cover {pdb_id}: {measured['report']}\n"
        # The report says nothing about a container that was killed mid-measurement; its output
        # does.
        f"the measuring container's output (exit {measured.get('returncode')}):\n"
        f"{str(measured.get('output', ''))[-4000:]}"
    )


def _run(measured: dict, pdb_id: str, algorithm: str) -> dict:
    entry = _entry(measured, pdb_id)
    assert "error" not in entry, f"{pdb_id} was not measured: {entry['error']}"
    return entry["runs"][algorithm]


def _ids(measured: dict) -> list[str]:
    return [str(entry["pdb_id"]).upper() for entry in measured["baseline"]["complexes"]]


# ---------------------------------------------------------------------------
# The run happened at all
# ---------------------------------------------------------------------------

def test_every_complex_was_measured(measured):
    """A complex that could not be measured says why; nothing is silently skipped."""
    failed = {str(entry["pdb_id"]): entry["error"]
              for entry in measured["report"]["complexes"] if "error" in entry}
    assert not failed, f"complexes that could not be measured: {json.dumps(failed, indent=2)}"
    assert _ids(measured) == [str(entry["pdb_id"]).upper()
                              for entry in measured["report"]["complexes"]]


def test_the_report_records_the_project_and_the_image_tag(measured):
    """A number that cannot be traced to the images that produced it cannot be compared with
    the baseline's — the design's stale-tag risk."""
    report = measured["report"]
    assert report.get("image_tag") == measured["tag"], report
    assert str(report.get("project", "")).startswith("dockingtest-"), report
    assert report["project"] == measured["project"]


def test_the_owners_stack_and_folders_were_left_alone(measured):
    """The run brings up its own project and never touches the owner's: the `mcp-*`
    containers keep their ids and start times, and nothing under `orchestrator_output/` or
    `cache/` is created, removed or modified."""
    containers_before, mtimes_before = measured["owner_before"]
    containers_after, mtimes_after = measured["owner_after"]
    assert containers_after == containers_before
    changed = sorted(set(mtimes_before.items()) ^ set(mtimes_after.items()))
    assert not changed, f"the run touched the owner's folders: {changed[:20]}"


def test_every_pose_was_searched_not_echoed(measured, complexes):
    """The docked input carries the crystal coordinates, so a dock that returned its input would
    pass every RMSD gate; at least one repeat per run must land away from it."""
    findings = []
    for pdb_id in complexes:
        for algorithm in ("moldina", "vina"):
            finding = redocking.echo_finding(_run(measured, pdb_id, algorithm)["rmsd"])
            if finding:
                findings.append(f"{pdb_id}/{algorithm}: {finding}")
    assert not findings, "\n".join(findings)


# ---------------------------------------------------------------------------
# EC3 — every number is evidence about the trustworthy preparation path
# ---------------------------------------------------------------------------

def test_every_receptor_took_the_trustworthy_path(measured):
    """pdb2pqr/PROPKA then Meeko's `Polymer`, with real charges: a receptor that fell back to
    the hand-written writer reports `charges: none`, and a score built on it says nothing about
    the preparation this validation exists to prove."""
    for pdb_id in _ids(measured):
        receptor = _entry(measured, pdb_id)["receptor"]
        assert receptor["conversion_method"] == "meeko_polymer", f"{pdb_id}: {receptor}"
        assert receptor["charges"] == "amber", f"{pdb_id}: {receptor}"
        assert receptor["ph_method"] == "propka", f"{pdb_id}: {receptor}"


def test_every_ligand_took_the_trustworthy_path(measured):
    for pdb_id in _ids(measured):
        ligand = _entry(measured, pdb_id)["ligand"]
        assert ligand["conversion_method"] == "meeko", f"{pdb_id}: {ligand}"
        assert ligand["ph_applied"] is True, f"{pdb_id}: {ligand}"


def test_every_pose_came_back_through_meeko(measured):
    """An OpenBabel fallback would re-perceive the bond orders the RMSD's atom match rests on."""
    for pdb_id in _ids(measured):
        poses = _entry(measured, pdb_id)["poses"]
        assert poses["conversion_method"] == "meeko", f"{pdb_id}: {poses}"


def test_the_preparation_versions_are_the_repositorys_own(measured):
    recorded = measured["baseline"]["preparation_version"]
    for pdb_id in _ids(measured):
        entry = _entry(measured, pdb_id)
        assert entry["receptor"]["preparation_version"] == recorded["receptor"], entry["receptor"]
        assert entry["ligand"]["preparation_version"] == recorded["ligand"], entry["ligand"]


def test_the_native_ligand_was_dropped_from_its_own_receptor(measured):
    """Redocking into a receptor that still holds the ligand proves nothing: the pose would have
    nowhere to go. pdb2pqr drops every non-standard residue, and this is where that is checked
    rather than assumed."""
    for pdb_id in _ids(measured):
        entry = _entry(measured, pdb_id)
        dropped = [str(name).upper() for name in entry["receptor"]["dropped_residues"]]
        assert str(entry["comp_id"]).upper() in dropped, (
            f"{pdb_id}: {entry['comp_id']} is not among the receptor's dropped residues {dropped}"
        )


# ---------------------------------------------------------------------------
# EC2 — the gates
# ---------------------------------------------------------------------------

def test_the_best_of_the_pso_repeats_is_inside_the_gate(measured):
    """The hard gate: at least one of three repeats of the default PSO search puts the
    best-affinity pose within the committed gate of the crystal pose."""
    misses = []
    for pdb_id in _ids(measured):
        recorded = redocking.baseline_complex(measured["baseline"], pdb_id)["runs"]["moldina"]
        rmsds = _run(measured, pdb_id, "moldina")["rmsd"]
        assert len(rmsds) == int(measured["baseline"]["tier_repeats"]["moldina"]), rmsds
        finding = redocking.rmsd_finding(min(rmsds), float(recorded["rmsd_gate"]))
        if finding:
            misses.append(f"{pdb_id}: {finding} — repeats {rmsds} A, best {min(rmsds)} A")
    assert not misses, "\n".join(misses) + "\n" + MISS_OPTIONS


def test_the_vina_run_is_inside_whatever_gate_the_baseline_gives_it(measured):
    """Gated per complex: a `null` gate means recorded, not gated, and the baseline says why."""
    misses = []
    for pdb_id in _ids(measured):
        recorded = redocking.baseline_complex(measured["baseline"], pdb_id)["runs"]["vina"]
        rmsds = _run(measured, pdb_id, "vina")["rmsd"]
        assert len(rmsds) == int(measured["baseline"]["tier_repeats"]["vina"]), rmsds
        if recorded["rmsd_gate"] is None:
            assert str(recorded.get("note", "")).strip(), f"{pdb_id}: an ungated number needs its note"
            continue
        finding = redocking.rmsd_finding(rmsds[0], float(recorded["rmsd_gate"]))
        if finding:
            misses.append(f"{pdb_id} (Vina): {finding}")
    assert not misses, "\n".join(misses) + "\n" + MISS_OPTIONS


def test_the_median_pso_rmsd_is_recorded_beside_the_gate(measured):
    """The drift signal: the median of the repeats is reported next to the committed one, and a
    median outside the docking box means the search is not finding the site at all — which the
    best-of-three gate alone could still pass."""
    drifted = []
    for pdb_id in _ids(measured):
        entry = redocking.baseline_complex(measured["baseline"], pdb_id)
        rmsds = _run(measured, pdb_id, "moldina")["rmsd"]
        now = statistics.median(rmsds)
        committed = float(entry["runs"]["moldina"]["rmsd_median"])
        box = min(float(axis) for axis in entry["box_size"])
        if now > box:
            drifted.append(
                f"{pdb_id}: median PSO RMSD {now} A (repeats {rmsds}) against the committed "
                f"{committed} A, outside the {box} A box"
            )
    assert not drifted, "\n".join(drifted)


# ---------------------------------------------------------------------------
# EC1 and EC4 — what the run reports, and the affinity baseline
# ---------------------------------------------------------------------------

def test_every_repeat_reports_ranked_modes_and_its_elapsed_time(measured):
    for pdb_id in _ids(measured):
        for algorithm in ("moldina", "vina"):
            run = _run(measured, pdb_id, algorithm)
            assert len(run["affinities"]) == len(run["rmsd"]) == len(run["seconds"]), run
            for index, modes in enumerate(run["affinities"], start=1):
                assert modes == sorted(modes), f"{pdb_id}/{algorithm} repeat {index}: {modes}"
                assert modes[0] < 0.0, (
                    f"{pdb_id}/{algorithm} repeat {index}: best affinity {modes[0]} kcal/mol is "
                    "not negative, which is what a receptor built by the fallback writer produces"
                )
            assert all(value > 0.0 for value in run["seconds"]), run["seconds"]


def test_the_affinity_statistic_is_inside_its_committed_tolerance(measured):
    """The soft signal: the median of the PSO repeats and the single Vina number, each against
    its own recorded tolerance. A drift is explained or re-baselined deliberately."""
    findings = []
    for pdb_id in _ids(measured):
        for algorithm in ("moldina", "vina"):
            recorded = redocking.baseline_complex(measured["baseline"], pdb_id)["runs"][algorithm]
            best = [min(modes) for modes in _run(measured, pdb_id, algorithm)["affinities"]]
            statistic = statistics.median(best) if len(best) > 1 else best[0]
            finding = redocking.affinity_finding(
                statistic, float(recorded["affinity_baseline"]), float(recorded["affinity_tolerance"])
            )
            if finding:
                findings.append(f"{pdb_id}/{algorithm}: {finding} (per-repeat best {best})")
    assert not findings, "\n".join(findings)


# ---------------------------------------------------------------------------
# EC5 — the budget (Q7)
# ---------------------------------------------------------------------------

def test_the_run_finished_inside_its_recorded_budget(measured):
    budget = float(measured["baseline"]["budget_seconds"])
    elapsed = float(measured["report"]["elapsed_seconds"])
    assert elapsed <= budget, (
        f"the measuring run took {elapsed:.0f} s, over the recorded {budget:.0f} s budget; the "
        f"per-complex seconds are in the report"
    )
