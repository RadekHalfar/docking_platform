"""Measure one redocking run, from inside a throwaway stack's chemistry container.

This is the measuring half of the `validation` tier. It runs inside a one-off
`chem-runner` container of a throwaway compose project (`docker-compose.yml`,
`docker/compose.harness.yml`), because the four things it needs exist together only there:
RDKit and Meeko, the services' hostnames, the shared output volume, and the repository's code.

It measures and records; it does not judge. Every gate and tolerance is applied on the host by
`tests/validation/test_redocking.py`, which reads the report this writes — so a failed run still
leaves the numbers behind, and the judging is not done by the process whose work is judged.

    python -I tools/redocking_run.py            # inside the container; see the launcher

Environment:
    DOCKING_VALIDATION_WORK     the writable folder for the baseline and the report (the
                                launcher mounts a host folder at /report); required, so the
                                script refuses to run anywhere but its container
    DOCKING_VALIDATION_SHARED   where downloads are cached (default /app/cache/validation)
    DOCKING_VALIDATION_REPEATS  PSO repeats per complex (default the baseline's tier_repeats)
    DOCKING_VALIDATION_PROJECT  the throwaway compose project the launcher created
    DOCKING_IMAGE_TAG           the tag of the images the numbers came from
    MCP_*_URL                   the four services (compose sets them)
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.batch_status import OK, is_usable  # noqa: E402
from common.config import load_shared_secret  # noqa: E402
from common.docking_seed import new_seed  # noqa: E402
from common.mcp_client import call_mcp_tool  # noqa: E402
from common.tool_port import ToolCallError  # noqa: E402
from tools.redocking import (  # noqa: E402
    RedockingSetupError,
    best_pose_rmsd,
    centre_and_extent,
    crystal_ligand,
    load_baseline,
    pose_rmsds,
)

WORK = Path(os.environ.get("DOCKING_VALIDATION_WORK", "/report"))
SHARED = Path(os.environ.get("DOCKING_VALIDATION_SHARED", "/app/cache/validation"))
SERVICES = {
    "rcsb": os.environ.get("MCP_RCSB_DOWNLOADER_URL", "http://rcsb-downloader:8001"),
    "ligand": os.environ.get("MCP_LIGAND_PREPARER_URL", "http://ligand-preparer:8002"),
    "receptor": os.environ.get("MCP_PROTEIN_PREPARER_URL", "http://protein-preparer:8003"),
    "docking": os.environ.get("MCP_MOLDINA_RUNNER_URL", "http://moldina-runner:8004"),
}
#: A box that has drifted this far from the committed one is a different measurement.
BOX_TOLERANCE_A = 0.2
DOWNLOAD_TIMEOUT_S = 300
PREPARE_TIMEOUT_S = 900
DOCK_TIMEOUT_S = 3600


def tier_repeats(baseline: dict[str, Any], env: dict[str, str]) -> dict[str, int]:
    """How many repeats each algorithm gets: the baseline's `tier_repeats`, unless
    `DOCKING_VALIDATION_REPEATS` overrides the PSO count.

    Only the PSO count is overridable, because only it is a sample of a stochastic search; the
    Vina cross-check is near-deterministic and runs once. An unusable override is refused rather
    than ignored, since the report records the repeat count it claims to have run.
    """
    counts = {str(key): int(value) for key, value in baseline["tier_repeats"].items()}
    raw = env.get("DOCKING_VALIDATION_REPEATS")
    if raw is None or raw == str(counts.get("moldina")):
        return counts
    try:
        wanted = int(raw)
    except ValueError:
        raise RedockingSetupError(
            f"DOCKING_VALIDATION_REPEATS is {raw!r}; it names how many PSO repeats to run"
        ) from None
    if wanted < 1:
        raise RedockingSetupError(
            f"DOCKING_VALIDATION_REPEATS is {raw!r}; at least one repeat has to run"
        )
    return {**counts, "moldina": wanted}


class MeasurementFailed(RuntimeError):
    """One complex could not be measured; the others still are, and the report says why."""


def _ligand_facts(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "conversion_method": entry.get("conversion_method"),
        "ph_applied": entry.get("ph_applied"),
        "ph_method": entry.get("ph_method"),
        "charges": entry.get("charges"),
        "rotatable_bonds": entry.get("rotatable_bonds"),
        "repairs": entry.get("repairs") or [],
        "fallback_reason": entry.get("fallback_reason"),
    }


def _receptor_facts(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "conversion_method": entry.get("conversion_method"),
        "charges": entry.get("charges"),
        "ph_method": entry.get("ph_method"),
        "ph_applied": entry.get("ph_applied"),
        "dropped_residues": entry.get("dropped_residues") or [],
        "fallback_reason": entry.get("fallback_reason"),
    }


def _one_entry(result: dict[str, Any], key: str, what: str) -> dict[str, Any]:
    entries = result.get(key) or []
    if not is_usable(result.get("status")) or not entries:
        raise MeasurementFailed(f"{what} failed: {result.get('status')} {result.get('errors')}")
    return entries[0]


def measure(complex_entry: dict[str, Any], tier_repeats: dict[str, int]) -> dict[str, Any]:
    """One complex: download, lift the crystal ligand, prepare, dock the repeats, measure."""
    pdb_id = str(complex_entry["pdb_id"]).upper()
    comp_id = str(complex_entry["comp_id"]).upper()
    base = SHARED / pdb_id
    measured: dict[str, Any] = {"pdb_id": pdb_id, "comp_id": comp_id}

    download = call_mcp_tool(SERVICES["rcsb"], "download_structures", {
        "protein_id": pdb_id,
        "ligand_ids": [comp_id],
        "formats": {"protein": "pdb", "ligand": "sdf"},
        "save_dir": f"{base}/downloaded",
    }, timeout=DOWNLOAD_TIMEOUT_S, secret=load_shared_secret())
    if not is_usable(download.get("status")) or not download.get("protein_path"):
        raise MeasurementFailed(f"{pdb_id}: the download failed: {download}")
    if not download.get("ligand_paths"):
        raise MeasurementFailed(f"{pdb_id}: no ideal SDF came back for {comp_id}: {download}")
    measured["sources"] = download.get("sources")

    crystal = crystal_ligand(
        Path(download["protein_path"]).read_text(encoding="utf-8", errors="replace"),
        download["ligand_paths"][0], comp_id, complex_entry["chain"], complex_entry["res_num"],
    )
    centre, extent = centre_and_extent(crystal)
    measured["centre"] = centre
    measured["extent"] = extent
    _check_box(pdb_id, complex_entry, centre)

    crystal_dir = base / "crystal"
    crystal_dir.mkdir(parents=True, exist_ok=True)
    crystal_path = crystal_dir / f"{comp_id}_crystal.sdf"
    from rdkit import Chem  # noqa: PLC0415 - RDKit exists only in this container

    Chem.MolToMolFile(crystal, str(crystal_path))

    prepared_ligand = call_mcp_tool(SERVICES["ligand"], "prepare_ligands", {
        "ligand_paths": [str(crystal_path)],
        "output_dir": f"{base}/prepared",
        # The crystal geometry is the measurement's reference: never regenerated, never minimised.
        "generate_3d": False,
        "optimize": False,
    }, timeout=PREPARE_TIMEOUT_S, secret=load_shared_secret())
    ligand_entry = _one_entry(prepared_ligand, "prepared_ligands", f"{pdb_id}: ligand preparation")
    measured["ligand"] = {**_ligand_facts(ligand_entry),
                          "preparation_version": prepared_ligand.get("preparation_version")}

    prepared_receptor = call_mcp_tool(SERVICES["receptor"], "prepare_proteins", {
        "protein_paths": [download["protein_path"]],
        "output_dir": f"{base}/prepared",
    }, timeout=PREPARE_TIMEOUT_S, secret=load_shared_secret())
    receptor_entry = _one_entry(prepared_receptor, "prepared_proteins", f"{pdb_id}: receptor preparation")
    measured["receptor"] = {**_receptor_facts(receptor_entry),
                            "preparation_version": prepared_receptor.get("preparation_version")}

    measured["runs"] = {}
    pose_methods: list[str] = []
    for algorithm, run in complex_entry["runs"].items():
        repeats = int(tier_repeats[algorithm])
        settings = {key: value for key, value in run["settings"].items() if key != "docking_algorithm"}
        rmsds, modes, seconds, best_modes, seeds = [], [], [], [], []
        for repeat in range(repeats):
            started = time.monotonic()
            # Its own output_dir per repeat: moldina-runner refuses a second live run in one
            # folder, because the per-ligand pose and log files keep their stem names.
            out = f"{base}/dock/{algorithm}_{repeat}"
            # One seed per repeat, so the repeats stay the sample of a stochastic search the
            # gates rest on, and each of them can be docked again on its own.
            seed = new_seed()
            docked = call_mcp_tool(SERVICES["docking"], "run_docking", {
                "receptor_path": receptor_entry["pdbqt_path"],
                "ligand_paths": [ligand_entry["pdbqt_path"]],
                "output_dir": out,
                "center": complex_entry["centre"],
                "box_size": complex_entry["box_size"],
                "docking_algorithm": algorithm,
                "seed": seed,
                **settings,
            }, timeout=DOCK_TIMEOUT_S, secret=load_shared_secret())
            elapsed = round(time.monotonic() - started, 1)
            # Deliberately strict: a measurement needs every ligand docked.
            if docked.get("status") != OK or not docked.get("results"):
                raise MeasurementFailed(
                    f"{pdb_id}/{algorithm} repeat {repeat + 1}: the dock failed: "
                    f"{docked.get('status')} {docked.get('errors')}"
                )
            result = docked["results"][0]
            poses = call_mcp_tool(SERVICES["ligand"], "convert_docked_poses", {
                "pose_results": docked["results"],
                "output_dir": f"{out}/poses",
                "formats": ["sdf"],
            }, timeout=PREPARE_TIMEOUT_S, secret=load_shared_secret())
            converted = _one_entry(poses, "converted", f"{pdb_id}/{algorithm}: pose conversion")
            pose_methods.append(str(converted.get("conversion_method")))

            per_mode = [None if mol is None else best_pose_rmsd(mol, crystal)
                        for mol in Chem.SDMolSupplier(converted["sdf_path"], removeHs=True)]
            first, best = pose_rmsds(per_mode, len(result["modes"]),
                                     f"{pdb_id}/{algorithm} repeat {repeat + 1}")
            rmsds.append(first)
            best_modes.append(best)
            modes.append([float(mode["affinity"]) for mode in result["modes"]])
            seconds.append(elapsed)
            seeds.append(seed)
        measured["runs"][algorithm] = {
            "rmsd": rmsds,
            "seeds": seeds,
            "rmsd_best_mode": best_modes,
            "affinities": modes,
            "seconds": seconds,
            "settings": run["settings"],
        }

    # One method for the whole complex: every repeat's poses go through the same converter, and
    # an OpenBabel fallback anywhere would change the bond orders the RMSD rests on.
    measured["poses"] = {"conversion_method": pose_methods[0] if len(set(pose_methods)) == 1
                         else sorted(set(pose_methods))}
    return measured


def _check_box(pdb_id: str, complex_entry: dict[str, Any], centre: list[float]) -> None:
    """The committed centre is what is docked; a structure that moved invalidates the numbers."""
    drift = [abs(float(recorded) - float(found))
             for recorded, found in zip(complex_entry["centre"], centre, strict=True)]
    if max(drift) > BOX_TOLERANCE_A:
        raise MeasurementFailed(
            f"{pdb_id}: the crystal ligand's centroid is {centre}, but the baseline docks "
            f"{complex_entry['centre']} (drift {[round(value, 3) for value in drift]} A): the "
            "structure or the extraction changed, so the committed numbers are not comparable"
        )


def main() -> int:
    if "DOCKING_VALIDATION_WORK" not in os.environ:
        print("tools/redocking_run.py runs inside the validation tier's chem-runner container; "
              "start it with: python3 -m pytest tests/validation -m validation", file=sys.stderr)
        return 2
    WORK.mkdir(parents=True, exist_ok=True)
    SHARED.mkdir(parents=True, exist_ok=True)
    baseline = load_baseline(WORK / "baseline.json")
    repeats = tier_repeats(baseline, dict(os.environ))
    report: dict[str, Any] = {
        "project": os.environ.get("DOCKING_VALIDATION_PROJECT", ""),
        "image_tag": os.environ.get("DOCKING_IMAGE_TAG", ""),
        "baseline_measured": baseline.get("measured"),
        "tier_repeats": repeats,
        "complexes": [],
        # A reader of a report left behind by a run that fell over mid-measurement finds the key
        # too, whatever escaped.
        "errors": [],
    }
    started = time.monotonic()
    failures: list[str] = report["errors"]
    # Before the first complex: a measurement that raises something this launcher does not catch
    # has nothing written yet, and no file at all is worse than an empty one.
    _write(report, started)
    for complex_entry in baseline["complexes"]:
        pdb_id = str(complex_entry["pdb_id"]).upper()
        print(f"=== {pdb_id}", flush=True)
        try:
            measured = measure(complex_entry, repeats)
        # A measurement reaches the four services over HTTP, so a Tool call that is refused,
        # answers an error or cannot be reached (`ToolCallError` and its subclasses) fails this
        # complex and no other; `requests`' own errors are OSErrors and are caught here too.
        except (MeasurementFailed, RedockingSetupError, LookupError, OSError,
                ToolCallError) as failure:
            measured = {"pdb_id": pdb_id, "error": f"{type(failure).__name__}: {failure}"}
            # With the complex's id: a port error's own message names the service and the Tool,
            # not the complex whose measurement it ended.
            failures.append(f"{pdb_id}: {measured['error']}")
        report["complexes"].append(measured)
        print(json.dumps(measured, default=str), flush=True)
        _write(report, started)
    _write(report, started)
    return 1 if failures else 0


def _write(report: dict[str, Any], started: float) -> None:
    """The report after every complex, so a crash still leaves the numbers measured so far."""
    report["elapsed_seconds"] = round(time.monotonic() - started, 1)
    (WORK / "report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
