"""Stage 12b, what a reader sees: EC6's pose and download entries, EC7 (an assembly affinity
is never mistaken for a ligand's, Q1) and the Comparison's `affinity_scope`.

    python3 -m pytest tests/acceptance/12b/test_stage12b_results.py -p no:cacheprovider

These are the pure readers (`job_comparator`, `ui/core/results_view.py`); the rendering is the
GUI tier (`test_stage12b_gui.py`) and the conversion is the chemistry tier
(`test_stage12b_pose_conversion.py`).
"""

from __future__ import annotations

import json

import pytest
from stage12b_support import assembly_entry, ligand_entry, results_file

from services.llm_orchestrator.job_comparator import compare_jobs

pytestmark = pytest.mark.acceptance


def scope_warning(comparison):
    """The design's new `scope_warning`, imported late so a missing one fails one check
    rather than the whole module."""
    from services.llm_orchestrator.job_comparator import scope_warning as warning

    return warning(comparison)


# ---------------------------------------------------------------------------
# EC6. Poses carry every copy -- the entries a front end offers
# ---------------------------------------------------------------------------

def _co_docked_job(tmp_path):
    """A finished co-dock run on disk under the output base *tmp_path*: its Job folder is
    `<output base>/<job_id>` (`tmp_path/job_two_atp`), holding one pose PDBQT and its
    converted SDF, PDB and MOL2."""
    docking = tmp_path / "job_two_atp" / "docking_results"
    docking.mkdir(parents=True, exist_ok=True)
    pose = docking / "complex_2xATP_out.pdbqt"
    pose.write_text("MODEL 1\nREMARK VINA RESULT:  -4.5 0 0\nENDMDL\n", encoding="utf-8")
    viz = tmp_path / "job_two_atp" / "visualization"
    viz.mkdir(parents=True, exist_ok=True)
    for name in ("complex_2xATP_poses.sdf", "complex_2xATP_poses.pdb", "complex_2xATP_poses.mol2"):
        (viz / name).write_text("assembly\n\n\n$$$$\n", encoding="utf-8")
    results_file(
        tmp_path / "job_two_atp",
        [assembly_entry(output_path=str(pose))],
        visualize=[{"ligand_id": "complex_2xATP", "sdf_path": str(viz / "complex_2xATP_poses.sdf"),
                    "pdb_path": str(viz / "complex_2xATP_poses.pdb"),
                    "mol2_path": str(viz / "complex_2xATP_poses.mol2"),
                    "num_poses": 2, "conversion_method": "meeko"}],
    )
    return json.loads((tmp_path / "job_two_atp" / "workflow_results.json").read_text(encoding="utf-8"))


def test_the_pose_viewer_offers_the_one_assembly_entry(tmp_path):
    """EC6: "the GUI's pose viewer ... offer that one entry" -- keyed by the assembly id, not
    by a copy."""
    from ui.core.results_view import dock_results_by_ligand, pose_records

    result = _co_docked_job(tmp_path)

    assert list(dock_results_by_ligand(result)) == ["complex_2xATP"]
    assert list(pose_records(result, tmp_path)) == ["complex_2xATP"]


@pytest.mark.parametrize("fmt", ["pdbqt", "sdf", "pdb", "mol2"])
def test_the_pose_downloads_offer_the_one_assembly_entry(fmt, tmp_path):
    """EC6: "and pose downloads offer that one entry", in every format."""
    from ui.core.results_view import pose_download_paths

    result = _co_docked_job(tmp_path)

    offered = pose_download_paths(result, tmp_path, fmt)

    assert [ligand for ligand, _path in offered] == ["complex_2xATP"]
    assert all(path.exists() for _ligand, path in offered)


# ---------------------------------------------------------------------------
# EC7. An assembly affinity is never mistaken for a ligand's (Q1)
# ---------------------------------------------------------------------------

def test_the_results_row_of_a_co_docked_entry_names_the_assembly(tmp_path):
    """EC7: "The Results view labels a co-docked row as the assembly of its copies"."""
    from services.llm_orchestrator import step_outcome
    from ui.core import results_view

    label = results_view.dock_entry_label(assembly_entry())

    assert label == "ATP ×2, co-docked"
    # One reading, shared by both front ends (as `outcome_notes` already is).
    assert results_view.dock_entry_label is step_outcome.dock_entry_label


def test_the_label_is_built_from_the_entrys_ligand_ids(tmp_path):
    """Design: ""ATP ×2, co-docked" for an assembly, built from the entry's `ligand_ids`" --
    not from the assembly id, which need not carry the copies at all."""
    from ui.core.results_view import dock_entry_label

    assert dock_entry_label(assembly_entry(ligand_id="complex_4ligands",
                                           ligand_ids=["ATP", "ATP", "ATP", "ATP"])) == (
        "ATP ×4, co-docked"
    )
    mixed = dock_entry_label(assembly_entry(ligand_id="complex_2xATP_HEM",
                                            ligand_ids=["ATP", "ATP", "HEM"]))
    assert "ATP ×2" in mixed and "HEM" in mixed and mixed.endswith("co-docked")


def test_a_per_ligand_row_is_labelled_as_before(tmp_path):
    """EC3: screening rows read exactly as they did -- the ligand id, nothing added."""
    from ui.core.results_view import dock_entry_label

    assert dock_entry_label(ligand_entry("ATP")) == "ATP"
    assert dock_entry_label({"ligand_id": "HEM"}) == "HEM"


def test_the_comparison_reports_the_affinity_scope_of_every_job(tmp_path):
    """EC7 and the design: "one new key, `"affinity_scope"`: per job, aligned with `"jobs"`,
    `"ligand"`, `"assembly"`, or both joined (a job holding each kind)"."""
    assembly = results_file(tmp_path / "a", [assembly_entry()], job_name="two ATP")
    screening = results_file(tmp_path / "b", [ligand_entry("ATP"), ligand_entry("HEM", -7.1)],
                             job_name="screen")
    mixed = results_file(tmp_path / "c", [assembly_entry(), ligand_entry("HEM", -7.4)], job_name="both")

    comparison = compare_jobs([str(assembly), str(screening), str(mixed)])

    scopes = comparison["affinity_scope"]
    assert len(scopes) == len(comparison["jobs"]) == 3
    assert scopes[0] == "assembly" and scopes[1] == "ligand"
    assert "assembly" in scopes[2] and "ligand" in scopes[2]


def test_the_comparison_reports_every_jobs_assemblies_and_their_copies(tmp_path):
    """EC7 and the design: ""assemblies", `{assembly_id: [ligand ids]}` read from the entries'
    own `ligand_ids`", per job and aligned with `"jobs"`."""
    assembly = results_file(tmp_path / "a", [assembly_entry()], job_name="two ATP")
    screening = results_file(tmp_path / "b", [ligand_entry("ATP")], job_name="screen")
    mixed = results_file(
        tmp_path / "c",
        [assembly_entry(ligand_id="complex_4ligands", ligand_ids=["ATP", "ATP", "HEM", "HEM"]),
         ligand_entry("NAD", -7.4)],
        job_name="both",
    )

    comparison = compare_jobs([str(assembly), str(screening), str(mixed)])

    assert comparison["assemblies"] == [
        {"complex_2xATP": ["ATP", "ATP"]},
        {},
        {"complex_4ligands": ["ATP", "ATP", "HEM", "HEM"]},
    ]
    assert len(comparison["assemblies"]) == len(comparison["jobs"])


def test_the_warnings_copies_come_from_the_assemblies_not_from_the_id(tmp_path):
    """EC7 and the design: "the copy wording is never re-derived by parsing `complex_2xATP`" --
    an assembly whose id says nothing about its copies is still described by them."""
    hidden = results_file(
        tmp_path / "a",
        [assembly_entry(ligand_id="complex_4ligands", ligand_ids=["ATP", "ATP", "ATP", "ATP"])],
        job_name="four ATP",
    )
    screening = results_file(tmp_path / "b", [ligand_entry("ATP")], job_name="one ATP")

    comparison = compare_jobs([str(hidden), str(screening)])

    assert comparison["assemblies"][0] == {"complex_4ligands": ["ATP", "ATP", "ATP", "ATP"]}
    assert "ATP ×4" in scope_warning(comparison)


def test_an_old_job_without_the_key_reads_as_per_ligand(tmp_path):
    """Design: "a `co_dock`-unaware reader sees the keys it knows" -- and a job written before
    this stage carries no `affinity_scope`, which is per-ligand by definition."""
    old = results_file(tmp_path / "old", [{"ligand_id": "ATP", "best_affinity": -8.4}])

    comparison = compare_jobs([str(old)])

    assert comparison["affinity_scope"] == ["ligand"]
    assert scope_warning(comparison) is None


def test_the_comparison_warning_names_the_co_docked_job_and_its_copies(tmp_path):
    """EC7: "a Comparison that includes a job with assembly-scope affinities carries a warning
    line naming those jobs"; the design's `scope_warning`."""
    assembly = results_file(tmp_path / "a", [assembly_entry()], job_name="two ATP")
    screening = results_file(tmp_path / "b", [ligand_entry("ATP")], job_name="one ATP")

    warning = scope_warning(compare_jobs([str(assembly), str(screening)]))

    assert warning == (
        "⚠ two ATP reports one affinity for a co-docked assembly (ATP ×2), which is not "
        "comparable with per-ligand affinities."
    )
    assert "\n" not in warning and "<" not in warning  # plain text; the GUI escapes it


def test_the_comparison_warning_names_every_co_docked_job(tmp_path):
    """EC7: "naming those jobs" -- plural."""
    first = results_file(tmp_path / "a", [assembly_entry()], job_name="two ATP")
    second = results_file(tmp_path / "b", [assembly_entry(ligand_id="complex_2xHEM",
                                                          ligand_ids=["HEM", "HEM"])],
                          job_name="two HEM")
    third = results_file(tmp_path / "c", [ligand_entry("ATP")], job_name="screen")

    warning = scope_warning(compare_jobs([str(first), str(second), str(third)]))

    assert warning is not None and "two ATP" in warning and "two HEM" in warning


def test_no_warning_without_an_assembly(tmp_path):
    """EC3: a Comparison of screening runs is unchanged -- no new warning line."""
    first = results_file(tmp_path / "a", [ligand_entry("ATP")])
    second = results_file(tmp_path / "b", [ligand_entry("ATP", -8.9), ligand_entry("HEM", -7.0)])

    comparison = compare_jobs([str(first), str(second)])

    assert scope_warning(comparison) is None
    assert comparison["affinity_scope"] == ["ligand", "ligand"]


def test_the_comparison_keeps_the_assembly_as_its_own_row(tmp_path):
    """EC7 and the design: "Everything that keys on a ligand id keeps working because the
    assembly has its own id" -- the assembly never shares a row with the single ligand."""
    assembly = results_file(tmp_path / "a", [assembly_entry()], job_name="two ATP")
    screening = results_file(tmp_path / "b", [ligand_entry("ATP")], job_name="one ATP")

    comparison = compare_jobs([str(assembly), str(screening)])

    assert comparison["ligands"] == ["ATP", "complex_2xATP"]
    assert comparison["affinities"] == [[None, -8.4], [-4.5, None]]
    assert comparison["best_per_ligand"]["ATP"] == ("one ATP", -8.4)
    assert comparison["best_per_ligand"]["complex_2xATP"] == ("two ATP", -4.5)


def test_the_warning_survives_a_job_that_cannot_be_read(tmp_path):
    """EC7 with a damaged neighbour: the warning is still about the jobs that were read."""
    assembly = results_file(tmp_path / "a", [assembly_entry()], job_name="two ATP")
    damaged = tmp_path / "b"
    damaged.mkdir()
    (damaged / "workflow_results.json").write_text("{not json", encoding="utf-8")

    comparison = compare_jobs([str(assembly), str(damaged)])

    assert comparison["affinity_scope"] == ["assembly"]
    assert comparison["warnings"] and scope_warning(comparison) is not None
