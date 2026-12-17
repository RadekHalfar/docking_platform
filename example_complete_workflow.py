# -*- coding: utf-8 -*-
"""
Complete Docking Workflow Example

This script demonstrates the complete workflow from downloading structures
to running Moldina docking and converting the docked poses for viewing.

Workflow Steps:
1. Download protein and ligands from RCSB PDB
2. Prepare protein receptor (add H, clean, convert to PDBQT)
3. Prepare ligands (add H, optimize, convert to PDBQT)
4. Run Moldina docking (PSO-based molecular docking)
5. Convert docked poses to SDF/PDB/MOL2 (open them in the GUI viewer or any molecule viewer)
6. Display results summary

Prerequisites:
- The four Tool services, at MCP_RCSB_DOWNLOADER_URL, MCP_LIGAND_PREPARER_URL,
  MCP_PROTEIN_PREPARER_URL and MCP_MOLDINA_RUNNER_URL (default http://localhost:8001 to 8004)
- MCP_SHARED_SECRET set (the installer writes it into .env)

Exits 0 when every step succeeded, 1 on any failure: a service that cannot be reached, a missing
secret, a refused call or a Tool result whose status is not ok or partial.
"""
import os
import posixpath
import sys
from pathlib import Path

import requests

from common.config import load_tool_service_settings
from common.mcp_client import call_mcp_tool as _call_mcp_tool
from common.path_utils import from_container_path, normalize_path_for_docker
from common.utils import ensure_shared_directory

# The services keep each call inside one work folder under their path roots (docs/security.md):
# this example writes everything into one folder of demo_output/, which the services see at
# /app/demo_output.
LOCAL_ROOT = Path("demo_output")
CONTAINER_ROOT = "/app/demo_output"
WORK_FOLDER = "example_complete_workflow"


def container_path(*parts: str) -> str:
    """A path inside the work folder, as the services see it."""
    return posixpath.join(CONTAINER_ROOT, WORK_FOLDER, *parts)


class WorkflowFailed(Exception):
    """A step's Tool result was not usable; the message says which step and why."""


def call_mcp_tool(service_url, tool_name, arguments, secret, request_id="1"):
    """Call an MCP tool and print request context."""
    print(f"\n📡 Calling {tool_name} on {service_url}")
    return _call_mcp_tool(service_url, tool_name, arguments, request_id=request_id, secret=secret)


def require_success(step, result):
    """*result* when its status is ok or partial (some items lost, the rest usable); otherwise
    WorkflowFailed naming *step* and the result's errors."""
    status = result.get("status")
    if status in ("ok", "partial"):
        return result
    errors = "; ".join(str(error) for error in result.get("errors") or result.get("failed_ligands") or [])
    raise WorkflowFailed(f"{step}: status {status!r}" + (f" ({errors})" if errors else ""))


def convert_poses(call, url, pose_results, output_dir, secret):
    """Step 5: convert the docked poses into viewer formats (what the CLI's visualize step does);
    WorkflowFailed when the conversion fails, like every other step."""
    result = call(url, "convert_docked_poses", {"pose_results": pose_results, "output_dir": output_dir}, secret)
    return require_success("convert docked poses", result)


def main():
    """Run complete docking workflow"""
    
    print("=" * 80)
    print("MOLDINA DOCKING WORKFLOW")
    print("=" * 80)
    
    # Configuration
    PROTEIN_ID = "6lu7"  # SARS-CoV-2 Main Protease
    LIGAND_IDS = ["ATP", "HEM"]  # Example ligands
    OUTPUT_BASE = LOCAL_ROOT / WORK_FOLDER
    
    # MCP service URLs (MCP_*_URL over localhost:8001-8004) and the shared secret
    settings = load_tool_service_settings()
    secret = settings.secret
    RCSB_URL = settings.urls["rcsb_downloader"]
    LIGAND_PREP_URL = settings.urls["ligand_preparer"]
    PROTEIN_PREP_URL = settings.urls["protein_preparer"]
    MOLDINA_URL = settings.urls["moldina_runner"]
    
    # Create the work folder, writable by the services too (they run as another user)
    ensure_shared_directory(OUTPUT_BASE)
    
    # Step 1: Download structures from RCSB
    print("\n" + "=" * 80)
    print("STEP 1: Download structures from RCSB PDB")
    print("=" * 80)
    
    download_result = call_mcp_tool(
        RCSB_URL,
        "download_structures",
        {
            "protein_id": PROTEIN_ID,
            "ligand_ids": LIGAND_IDS,
            "formats": {
                "protein": "pdb",
                "ligand": "sdf"
            },
            "save_dir": container_path("downloaded")
        },
        secret,
    )
    
    download_data = require_success("download structures", download_result)
    protein_pdb = download_data["protein_path"]
    ligand_sdfs = download_data["ligand_paths"]
    if not protein_pdb or not ligand_sdfs:
        raise WorkflowFailed("download structures: no protein or no ligand was downloaded")
    
    print(f"\n✅ Downloaded protein: {protein_pdb}")
    print(f"✅ Downloaded {len(ligand_sdfs)} ligands:")
    for ligand in ligand_sdfs:
        print(f"   - {ligand}")
    
    # Step 2: Prepare protein
    print("\n" + "=" * 80)
    print("STEP 2: Prepare protein for docking")
    print("=" * 80)
    
    protein_prep_result = call_mcp_tool(
        PROTEIN_PREP_URL,
        "prepare_proteins",
        {
            "protein_paths": [normalize_path_for_docker(protein_pdb)],
            "output_dir": container_path("prepared_proteins"),
            "ph": 7.4,
            "remove_waters": True,
            "remove_heteroatoms": True,
            "add_hydrogens": True
        },
        secret,
    )
    
    protein_data = require_success("prepare protein", protein_prep_result)
    if not protein_data.get("prepared_proteins"):
        raise WorkflowFailed("prepare protein: no protein was prepared")
    receptor_pdbqt = protein_data["prepared_proteins"][0]["pdbqt_path"]
    
    print(f"\n✅ Prepared protein: {receptor_pdbqt}")
    print(f"   Initial atoms: {protein_data['prepared_proteins'][0]['initial_atoms']}")
    print(f"   Final atoms: {protein_data['prepared_proteins'][0]['final_atoms']}")
    print(f"   Atoms removed: {protein_data['prepared_proteins'][0]['atoms_removed']}")
    print(f"   Method: {protein_data['prepared_proteins'][0]['conversion_method']}")
    
    # Step 3: Prepare ligands
    print("\n" + "=" * 80)
    print("STEP 3: Prepare ligands for docking")
    print("=" * 80)
    
    ligand_prep_result = call_mcp_tool(
        LIGAND_PREP_URL,
        "prepare_ligands",
        {
            "ligand_paths": [normalize_path_for_docker(p) for p in ligand_sdfs],
            "output_dir": container_path("prepared_ligands"),
            "ph": 7.4,
            "add_hydrogens": True,
            "optimize": True
        },
        secret,
    )
    
    ligand_data = require_success("prepare ligands", ligand_prep_result)
    ligand_pdbqts = [lig["pdbqt_path"] for lig in ligand_data["prepared_ligands"]]
    if not ligand_pdbqts:
        raise WorkflowFailed("prepare ligands: no ligand was prepared")
    
    print(f"\n✅ Prepared {len(ligand_pdbqts)} ligands:")
    for lig in ligand_data["prepared_ligands"]:
        print(f"   - {lig['id']}: {lig['rotatable_bonds']} rotatable bonds ({lig['conversion_method']})")
    
    # Step 4: Run Moldina docking
    print("\n" + "=" * 80)
    print("STEP 4: Run Moldina docking (PSO-based)")
    print("=" * 80)
    
    # Docking parameters (you should adjust these based on your protein)
    #CENTER = [10.5, 20.3, -5.2]  # Search box center (adjust for your protein)
    CENTER = [0, 10.0, 55.0]  # Search box center (adjust for your protein)
    BOX_SIZE = [25.0, 30.0, 35.0]  # Search box dimensions in Angstroms
    
    print(f"\n⚙️  Docking parameters:")
    print(f"   Center: {CENTER}")
    print(f"   Box Size: {BOX_SIZE}")
    print(f"   Algorithm: Moldina (PSO)")
    print(f"   Population: 500")
    print(f"   CPU: 4, Exhaustiveness: 16 (used only by docking_algorithm='vina'; PSO ignores both)")
    
    docking_result = call_mcp_tool(
        MOLDINA_URL,
        "run_docking",
        {
            "receptor_path": receptor_pdbqt,
            "ligand_paths": [normalize_path_for_docker(p) for p in ligand_pdbqts],
            "output_dir": container_path("docking_results"),
            "center": CENTER,
            "box_size": BOX_SIZE,
            "cpu": 4,
            "population": 500,
            "exhaustiveness": 16,
            "num_modes": 15,
            "energy_range": 100.0,
            "docking_algorithm": "moldina",
        },
        secret,
    )
    
    docking_data = require_success("run docking", docking_result)
    if not docking_data.get("results"):
        raise WorkflowFailed("run docking: no ligand was docked")
    
    print(f"\n✅ Docking completed!")
    print(f"   Total ligands: {docking_data['total']}")
    print(f"   Successful: {docking_data['successful']}")
    print(f"   Failed: {docking_data['failed']}")
    
    # Step 5: Convert docked poses for viewing (what the workflow's
    # "visualize" step does; the GUI shows these files with 3Dmol.js)
    print("\n" + "=" * 80)
    print("STEP 5: Convert docked poses")
    print("=" * 80)

    def written(path):
        local = from_container_path(path, LOCAL_ROOT, CONTAINER_ROOT) if path else None
        return local is not None and local.exists()

    pose_results = [result for result in docking_data["results"] if written(result["output_path"])]
    viz_dir = container_path("visualization")

    if pose_results:
        print(f"\n📊 Converting {len(pose_results)} docked pose file(s)...")

        conversion = convert_poses(call_mcp_tool, LIGAND_PREP_URL, pose_results, viz_dir, secret)
        print(f"\n✅ Converted {len(conversion['converted'])} ligand(s):")
        for entry in conversion["converted"]:
            print(f"   {entry['ligand_id']}: {entry.get('sdf_path', 'no SDF written')}")
        for error in conversion["errors"]:
            print(f"   ⚠️  {error['ligand_id']}: {error['error']}")
    else:
        print(f"\n⚠️  No valid docked poses to convert")

    # Step 6: Display results
    print("\n" + "=" * 80)
    print("DOCKING RESULTS (sorted by best affinity)")
    print("=" * 80)
    
    results = docking_data["results"]
    
    print(f"\n{'Rank':<6} {'Ligand ID':<12} {'Best Affinity':<18} {'Modes':<8} {'Output File'}")
    print("-" * 80)
    
    for i, result in enumerate(results, 1):
        ligand_id = result["ligand_id"]
        affinity = result["best_affinity"]
        num_modes = len(result["modes"])
        output_file = Path(result["output_path"]).name
        
        # Handle None affinity (no log file)
        affinity_str = f"{affinity:>7.2f} kcal/mol" if affinity is not None else "N/A (see output)"
        
        print(f"{i:<6} {ligand_id:<12} {affinity_str:<18} {num_modes:<8} {output_file}")
        
        # Show top 3 modes for each ligand
        if num_modes > 0:
            print(f"       {'Mode':<6} {'Affinity':<15} {'RMSD (lb/ub)'}")
            for mode in result["modes"][:3]:  # Top 3 modes
                print(f"       {mode['mode']:<6} {mode['affinity']:>7.2f} kcal/mol   {mode['rmsd_lb']:.3f} / {mode['rmsd_ub']:.3f}")
            if num_modes > 3:
                print(f"       ... and {num_modes - 3} more modes")
        print()
    
    # Summary
    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    
    if results:
        best = results[0]
        print(f"\n🏆 Best result: {best['ligand_id']}")
        if best['best_affinity'] is not None:
            print(f"   Binding affinity: {best['best_affinity']} kcal/mol")
        else:
            print(f"   Binding affinity: See output file for details")
        print(f"   Output: {best['output_path']}")
        print(f"   Log: {best['log_path']}")
    
    print(f"\n📁 All results saved to: {OUTPUT_BASE}")
    print(f"\n✅ Workflow completed successfully!")
    
    print("\n" + "=" * 80)
    print("NEXT STEPS")
    print("=" * 80)
    
    if results:
        print("\n1. View the docked poses:")
        print(f"   SDF/PDB/MOL2 files in {viz_dir}")
        print("   (open them in any molecule viewer, or run the workflow from the GUI at http://localhost:3000)")
        
        print("\n2. Review log files for detailed statistics:")
        for result in results[:3]:  # Top 3
            if result.get('log_path'):
                print(f"   {result['log_path']}")
        
        print("\n3. Analyze binding modes and interactions in your molecule viewer")
    else:
        print("\n⚠️  No docking results to visualize.")
        print("   Check the Moldina output and log files in:")
        print(f"   {os.path.join(OUTPUT_BASE, 'docking_results')}")
    
    print("=" * 80)


def run():
    """`main` as a command: 0 when the workflow completed, 1 on any failure (the reason printed)."""
    try:
        main()
    except requests.exceptions.ConnectionError:
        print("\n❌ Error: Could not connect to MCP server")
        print("   Start the stack (docker compose up -d), or set MCP_*_URL to where the services run.")
        return 1
    except WorkflowFailed as e:
        print(f"\n❌ Workflow failed at {e}")
        return 1
    except Exception as e:
        print(f"\n❌ Error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run())
