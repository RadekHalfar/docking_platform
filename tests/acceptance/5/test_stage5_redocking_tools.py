"""Stage 5 acceptance — the harness functions the exit criteria rest on (host tier).

Exit criteria proved here (docs/stages/5/stage.md):
- EC3 the crystal ligand that gets docked is the *deposited instance* of that one component,
  with its hydrogens dropped by the element column (the extraction seam)
- EC4 the committed baseline is read as written — the boxes, the gates, the affinity
  tolerances and the budget — and an affinity outside its tolerance, or an RMSD over its gate,
  is a finding that names its measured number
- EC1/EC4 the docking box is `max(20.0, extent + 10.0)` per axis, rounded to 0.1 Å, so the box
  recorded in the baseline is never re-derived differently

Everything here is pure: no RDKit, no services, no Docker. `tools/redocking.py` must therefore
import where RDKit is absent (the design's seam 1 tests these functions on the host tier), which
means its chemistry imports belong inside the functions that use them.
"""

from __future__ import annotations

import json

import pytest
from stage5_support import (
    ALGORITHMS,
    BASELINE_PATH,
    BOX_1HSG,
    BUDGET_SECONDS,
    COMPLEX_PDB,
    COMPLEXES,
    GATES,
    PREPARATION_KINDS,
    TIER_REPEATS,
    TOLERANCE,
    UNWANTED_COORDINATES,
    WANTED_ATOM_NAMES,
    baseline_complexes,
    baseline_json,
    load_redocking,
    mentions_number,
    preparation_versions_in_code,
)

pytestmark = pytest.mark.acceptance


def committed_complexes() -> dict[str, dict]:
    return baseline_complexes(baseline_json())


PUBLIC_NAMES = (
    "crystal_ligand_block",
    "docking_box",
    "centre_and_extent",
    "crystal_ligand",
    "heavy_skeleton",
    "best_pose_rmsd",
    "affinity_finding",
    "rmsd_finding",
    "load_baseline",
    "RedockingSetupError",
)


@pytest.fixture(scope="module")
def redocking():
    return load_redocking()


def test_the_harness_publishes_the_interface_the_design_names(redocking):
    """The design's "Public interface (used by the acceptance checks)" section.

    Also pins that the module imports with no RDKit present: these checks run on the host
    tier, where `import rdkit` fails.
    """
    missing = [name for name in PUBLIC_NAMES if not hasattr(redocking, name)]
    assert not missing, f"tools/redocking.py does not publish {missing}"
    assert issubclass(redocking.RedockingSetupError, Exception)


# ---------------------------------------------------------------------------
# EC3 — lifting the deposited instance out of the complex
# ---------------------------------------------------------------------------

def test_the_crystal_ligand_block_holds_only_that_components_heavy_atoms(redocking):
    """EC3: the pose is measured against the native ligand of *this* complex, so the extracted
    block is exactly the wanted component's deposited heavy atoms.

    The fixture holds MK1 twice over (chain B residue 902, chain A residue 902 and chain B
    residue 903), another component at the same chain and residue number, water, protein atoms,
    a hydrogen named `HD21`, a bare `H`, a deuterium `D1` and a mercury named `HG`. Only the
    three heavy atoms of MK1/B/902 survive, and mercury is one of them: the drop is by the
    element column, not by the atom's name.
    """
    block = redocking.crystal_ligand_block(COMPLEX_PDB, "MK1", "B", "902")

    records = [line for line in block.splitlines() if line.strip()]
    atoms = [line for line in records if line.startswith("HETATM")]
    assert len(atoms) == 3, f"expected the three heavy atoms of MK1/B/902, got:\n{block}"
    assert [line[12:16].strip() for line in atoms] == list(WANTED_ATOM_NAMES)
    assert [round(float(line[30:38]), 3) for line in atoms] == [1.0, 2.0, 6.0]
    for line in atoms:
        assert line in COMPLEX_PDB, f"the line was rewritten rather than lifted:\n{line}"
    assert records[-1].startswith("END"), f"the block must be terminated by END:\n{block}"
    assert all(line.startswith(("HETATM", "END")) for line in records), block
    for value in UNWANTED_COORDINATES:
        assert f"{value:>8.3f}" not in block, f"an atom at x={value} leaked into the block:\n{block}"


@pytest.mark.parametrize(
    "comp_id, chain, res_num",
    [
        ("XYZ", "B", "902"),   # no such component
        ("MK1", "C", "902"),   # right component, wrong chain
        ("MK1", "B", "999"),   # right component and chain, wrong residue
        ("HOH", "B", "902"),   # a component that is elsewhere in the file
    ],
)
def test_a_component_that_is_not_there_is_a_lookup_error(redocking, comp_id, chain, res_num):
    """EC3, negative: a silently empty block would dock nothing and measure an RMSD against
    nothing, so a miss is an error."""
    with pytest.raises(LookupError):
        redocking.crystal_ligand_block(COMPLEX_PDB, comp_id, chain, res_num)


# ---------------------------------------------------------------------------
# EC1/EC4 — the docking box
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "extent, expected",
    [
        ([14.9, 10.2, 7.3], BOX_1HSG),           # 1HSG's committed box, from its own extent
        ([0.0, 0.0, 0.0], [20.0, 20.0, 20.0]),   # the floor applies per axis
        ([14.86, 10.149, 3.0], [24.9, 20.1, 20.0]),  # rounded to 0.1 A
        ([30.0, 9.999, 10.04], [40.0, 20.0, 20.0]),
    ],
)
def test_the_box_is_the_extent_plus_ten_angstrom_never_under_twenty(redocking, extent, expected):
    """The design's `docking_box`: "Per-axis box size: max(minimum, extent + padding), rounded
    to 0.1"."""
    assert redocking.docking_box(extent) == pytest.approx(expected, abs=1e-9)


def test_the_padding_and_minimum_are_the_documented_defaults(redocking):
    assert redocking.docking_box([5.0], padding=2.0, minimum=4.0) == pytest.approx([7.0])
    assert redocking.docking_box([1.0], padding=2.0, minimum=4.0) == pytest.approx([4.0])
    assert redocking.docking_box([5.0, 1.0]) == pytest.approx([20.0, 20.0])


def test_every_committed_box_follows_that_rule(redocking):
    """EC4: the box lives in the baseline "so the box is never re-derived differently" — then
    each recorded box must be a box this rule could have produced."""
    for pdb_id, entry in sorted(committed_complexes().items()):
        box = entry["box_size"]
        assert len(box) == 3, f"{pdb_id}: a box size per axis, got {box}"
        for axis, size in zip("xyz", box, strict=True):
            assert size >= 20.0, f"{pdb_id}: the {axis} box is under the 20 A floor: {box}"
            assert abs(round(size, 1) - size) < 1e-9, f"{pdb_id}: {axis} is not on the 0.1 A grid: {box}"
            if size > 20.0:
                assert redocking.docking_box([size - 10.0])[0] == pytest.approx(size, abs=1e-9)


# ---------------------------------------------------------------------------
# EC4 — the affinity tolerance
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "measured, baseline, tolerance",
    [
        (-10.3, -10.3, 1.0),    # on the baseline (1HSG's PSO median)
        (-11.3, -10.3, 1.0),    # exactly at the tolerance, low side
        (-9.3, -10.3, 1.0),     # exactly at the tolerance, high side
        (-11.52, -11.52, 0.5),  # 1HSG's Vina number with its tighter tolerance
        (-11.02, -11.52, 0.5),  # exactly at the Vina tolerance
    ],
)
def test_an_affinity_inside_its_tolerance_is_no_finding(redocking, measured, baseline, tolerance):
    """The design's `affinity_finding`: "None when |measured - baseline| <= tolerance"."""
    assert redocking.affinity_finding(measured, baseline, tolerance) is None


@pytest.mark.parametrize(
    "measured, baseline, tolerance",
    [
        (-11.35, -10.3, 1.0),   # just outside, low side
        (-9.25, -10.3, 1.0),    # just outside, high side
        (-10.95, -11.52, 0.5),  # just outside the Vina tolerance
        (30.4, -10.3, 1.0),     # the stale-image case the design measured (+30 kcal/mol)
    ],
)
def test_an_affinity_outside_its_tolerance_is_a_finding_naming_its_measured_number(
    redocking, measured, baseline, tolerance
):
    """EC4: "an affinity outside tolerance fails with its measured number, to be explained or
    re-baselined deliberately, never waved through"."""
    finding = redocking.affinity_finding(measured, baseline, tolerance)

    assert isinstance(finding, str) and finding.strip(), f"expected a finding line, got {finding!r}"
    assert mentions_number(finding, measured), f"the finding does not name the measured {measured}: {finding}"
    assert mentions_number(finding, baseline) or mentions_number(finding, tolerance), (
        f"the finding names neither the baseline {baseline} nor the tolerance {tolerance}: {finding}"
    )


@pytest.mark.parametrize("measured, gate", [(0.477, 2.0), (1.996, 2.0), (2.0, 2.0)])
def test_an_rmsd_inside_its_gate_is_no_finding(redocking, measured, gate):
    """The design's `rmsd_finding`: "None when measured <= gate" — including a pose exactly on
    the gate, and 1STP's measured 1.996 Å repeat, which passes."""
    assert redocking.rmsd_finding(measured, gate) is None


@pytest.mark.parametrize("measured, gate", [(2.001, 2.0), (5.949, 2.0), (7.830, 2.0), (6.207, 2.0)])
def test_an_rmsd_over_its_gate_is_a_finding_naming_both_numbers(redocking, measured, gate):
    """EC7: "A complex that misses its gate fails the test with its measured numbers". The three
    numbers here are the design's own misses: PSO's 5.949 Å on 1HSG and 7.830 Å on 1STP, and
    Vina's 6.207 Å top-ranked pose on 6W63."""
    finding = redocking.rmsd_finding(measured, gate)

    assert isinstance(finding, str) and finding.strip(), f"expected a finding line, got {finding!r}"
    assert mentions_number(finding, measured), f"the finding does not name the measured {measured}: {finding}"
    assert mentions_number(finding, gate), f"the finding does not name the gate {gate}: {finding}"


# ---------------------------------------------------------------------------
# EC4 — the committed baseline, through its published reader
# ---------------------------------------------------------------------------

def test_load_baseline_reads_the_committed_file_from_a_path_or_a_string(redocking):
    """EC4: "The baseline file is committed with …" — the published reader returns the
    complexes, boxes, gates, tolerances and budget the stage promises, from either argument
    type."""
    from_path = redocking.load_baseline(BASELINE_PATH)
    from_string = redocking.load_baseline(str(BASELINE_PATH))
    assert from_path == from_string

    loaded = baseline_complexes(from_path)
    assert sorted(loaded) == sorted(COMPLEXES), f"the validation set is {sorted(loaded)}"
    assert from_path["budget_seconds"] == BUDGET_SECONDS
    assert {key: int(value) for key, value in from_path["tier_repeats"].items()} == TIER_REPEATS
    assert {key: int(value) for key, value in from_path["preparation_version"].items()} == \
        preparation_versions_in_code()
    for pdb_id, promised in COMPLEXES.items():
        entry = loaded[pdb_id]
        assert entry["comp_id"] == promised["comp_id"]
        for algorithm in ALGORITHMS:
            run = entry["runs"][algorithm]
            recorded = float(run["affinity_tolerance"])
            assert recorded == TOLERANCE[algorithm], (
                f"{pdb_id}/{algorithm}: the owner decided ±{TOLERANCE[algorithm]} kcal/mol, "
                f"the baseline records ±{recorded}"
            )
            gate = run["rmsd_gate"]
            assert (None if gate is None else float(gate)) == GATES[pdb_id][algorithm], (
                f"{pdb_id}/{algorithm}: the gate is {gate}, not {GATES[pdb_id][algorithm]}"
            )


@pytest.mark.parametrize("missing", ["complexes", "tier_repeats", "budget_seconds", "preparation_version"])
def test_an_incomplete_baseline_is_refused_rather_than_defaulted(redocking, tmp_path, missing):
    """EC4, negative: a baseline that lost a key must fail loudly. A reader that filled in a
    default would turn the hard gate into whatever the default happened to be."""
    payload = baseline_json()
    payload.pop(missing)
    path = tmp_path / "redocking_baseline.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(Exception) as caught:  # noqa: B017 - the type is the harness's to choose
        redocking.load_baseline(path)
    assert missing in str(caught.value), f"the error does not name the missing `{missing}`: {caught.value}"


def test_a_baseline_that_is_not_json_is_refused(redocking, tmp_path):
    path = tmp_path / "redocking_baseline.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(Exception):  # noqa: B017 - the type is the harness's to choose
        redocking.load_baseline(path)


def test_the_baseline_names_the_images_and_versions_that_produced_it(redocking):
    """EC4: the baseline carries "the `preparation_version` and image tag that produced them"
    (scope), so a number can always be traced to what measured it."""
    loaded = redocking.load_baseline(BASELINE_PATH)
    assert str(loaded.get("image_tag", "")).strip(), f"no image tag in the baseline: {sorted(loaded)}"
    assert str(loaded.get("measured", "")).strip(), f"no measurement date in the baseline: {sorted(loaded)}"
    assert sorted(loaded["preparation_version"]) == sorted(PREPARATION_KINDS)
