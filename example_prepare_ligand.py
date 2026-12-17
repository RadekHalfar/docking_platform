"""
Example: How to prepare ligands for docking

This example shows how to:
1. Download a ligand from RCSB and prepare it for docking
2. Download a protein-ligand complex and prepare its ligand
3. Prepare several ligands at once

The services keep each call inside one work folder under their path roots (docs/security.md),
so every file here lands in one folder of demo_output/, which the services see at
/app/demo_output. Run it with the stack up and MCP_SHARED_SECRET set (the installer writes it
into .env); the services are reached at MCP_RCSB_DOWNLOADER_URL and MCP_LIGAND_PREPARER_URL
(default http://localhost:8001 and :8002). Exits 0 when every example succeeded, 1 otherwise.
"""
import os
import posixpath
import sys

import requests

from common.config import MCP_SERVICE_DEFAULT_URLS, MCP_SERVICE_URL_ENV_VARS, load_shared_secret
from common.mcp_client import call_mcp_tool


def service_url(name):
    """Where the service *name* listens: its MCP_*_URL, or the local default."""
    return os.environ.get(MCP_SERVICE_URL_ENV_VARS[name], MCP_SERVICE_DEFAULT_URLS[name])


# Server URLs
RCSB_SERVER = service_url("rcsb_downloader")
LIGAND_SERVER = service_url("ligand_preparer")

# The one work folder, as the services see it.
WORK_FOLDER = "/app/demo_output/example_prepare_ligand"


def work_path(*parts):
    """A path inside the work folder."""
    return posixpath.join(WORK_FOLDER, *parts)


def call_mcp(server_url, tool_name, arguments):
    """Call an MCP tool; None (and the reason printed) when the call fails."""
    try:
        return call_mcp_tool(server_url, tool_name, arguments, secret=load_shared_secret())
    except requests.exceptions.ConnectionError:
        raise
    except Exception as exc:
        print(f"Error: {exc}")
        return None


def succeeded(result):
    """Whether a Tool result produced something (``ok``, or ``partial``: some items lost)."""
    return bool(result) and result.get("status") in ("ok", "partial")


def report_prepared(result):
    """Print each prepared ligand and each error; True when at least one was prepared."""
    if not succeeded(result):
        print("   ✗ Failed to prepare ligands")
        for error in (result or {}).get("errors", []):
            print(f"   - {error.get('ligand')}: {error.get('error')}")
        return False
    for ligand in result["prepared_ligands"]:
        print(f"   ✓ {ligand['id']}: {ligand['pdbqt_path']}")
        print(f"     - Rotatable bonds: {ligand.get('rotatable_bonds')}, method: {ligand.get('conversion_method')}")
    for error in result.get("errors", []):
        print(f"   ✗ {error.get('ligand')}: {error.get('error')}")
    return True


def example_1_download_and_prepare_ligand():
    """Example 1: download ATP from RCSB and prepare it for docking."""
    print("=" * 60)
    print("Example 1: Download and Prepare ATP Ligand")
    print("=" * 60)

    print("\n1. Downloading ATP ligand from RCSB...")
    result = call_mcp(RCSB_SERVER, "download_structures", {
        "ligand_ids": ["ATP"],
        "save_dir": work_path("ligands"),
    })
    if not succeeded(result) or not result.get("ligand_paths"):
        print("   ✗ Failed to download ligand")
        return False
    ligand_file = result["ligand_paths"][0]
    print(f"   ✓ Downloaded: {ligand_file}")

    print("\n2. Preparing ligand for docking...")
    return report_prepared(call_mcp(LIGAND_SERVER, "prepare_ligands", {
        "ligand_paths": [ligand_file],
        "output_dir": work_path("prepared"),
        "ph": 7.4,
        "add_hydrogens": True,
        "generate_3d": True,
        "optimize": True,
    }))


def example_2_download_ligand_from_complex():
    """Example 2: download 1HSG (HIV-1 protease) with its inhibitor MK1, and prepare MK1."""
    print("\n" + "=" * 60)
    print("Example 2: Download Ligand from Protein-Ligand Complex")
    print("=" * 60)

    print("\n1. Downloading 1HSG and its MK1 ligand...")
    result = call_mcp(RCSB_SERVER, "download_structures", {
        "protein_id": "1HSG",
        "ligand_ids": ["MK1"],
        "save_dir": work_path("complex"),
    })
    if not succeeded(result) or not result.get("ligand_paths"):
        print("   ✗ No ligand files downloaded")
        return False
    print(f"   ✓ Protein: {result.get('protein_path')}")
    print(f"   ✓ Ligand: {result['ligand_paths'][0]}")

    print("\n2. Preparing MK1 ligand...")
    return report_prepared(call_mcp(LIGAND_SERVER, "prepare_ligands", {
        "ligand_paths": result["ligand_paths"],
        "output_dir": work_path("prepared"),
        "ph": 7.4,
    }))


def example_3_batch_preparation():
    """Example 3: download several ligands in one call and prepare them in one call."""
    print("\n" + "=" * 60)
    print("Example 3: Batch Ligand Preparation")
    print("=" * 60)

    ligands_to_download = ["ATP", "ADP", "NAD", "FAD"]
    print(f"\n1. Downloading {len(ligands_to_download)} ligands...")
    result = call_mcp(RCSB_SERVER, "download_structures", {
        "ligand_ids": ligands_to_download,
        "save_dir": work_path("batch"),
    })
    if not succeeded(result) or not result.get("ligand_paths"):
        print("   ✗ No ligand files downloaded")
        return False
    for failed in result.get("failed_ligands", []):
        print(f"   ✗ {failed['ligand_id']}: {failed['error']}")

    print(f"\n2. Preparing {len(result['ligand_paths'])} ligands for docking...")
    return report_prepared(call_mcp(LIGAND_SERVER, "prepare_ligands", {
        "ligand_paths": result["ligand_paths"],
        "output_dir": work_path("prepared_batch"),
        "ph": 7.4,
    }))


def print_usage_tips():
    """Print helpful tips for ligand preparation."""
    print("\n" + "=" * 60)
    print("TIPS FOR LIGAND PREPARATION")
    print("=" * 60)
    print("""
1. WHERE TO GET LIGANDS:
   - RCSB PDB: Download from protein-ligand complexes
   - PubChem: https://pubchem.ncbi.nlm.nih.gov/ (download as SDF)
   - ZINC Database: https://zinc.docking.org/ (pre-prepared for docking)
   - ChEMBL: https://www.ebi.ac.uk/chembl/
   - Draw your own: Use ChemDraw, Avogadro, etc. and save as SDF/MOL

2. SUPPORTED FILE FORMATS:
   ✓ .sdf  (Structure Data File) - RECOMMENDED
   ✓ .mol  (MDL Molfile)
   ✓ .mol2 (Tripos Mol2)
   ✗ .pdb  (Use PDB for proteins, not ligands)

3. PREPARATION PARAMETERS:
   - ph: Set to physiological pH (7.4) or your target pH
   - add_hydrogens: Always keep true for docking
   - generate_3d: True if your ligand needs 3D coordinates
   - optimize: True for better geometry (MMFF optimization)

4. COMMON LIGANDS FOR TESTING:
   - ATP: Adenosine triphosphate (energy molecule)
   - ADP: Adenosine diphosphate
   - NAD: Nicotinamide adenine dinucleotide
   - FAD: Flavin adenine dinucleotide
   - HEM: Heme group
   - MK1: HIV protease inhibitor (from 1HSG)

5. OUTPUT FILES:
   - Format: PDBQT (required by AutoDock Vina)
   - Contains: Atom coordinates, partial charges, rotatable bonds
   - Ready for: Direct use with AutoDock Vina docking

6. NEXT STEPS AFTER PREPARATION:
   - Verify PDBQT file (check for charges, TORSDOF line)
   - Prepare your protein receptor
   - Define docking grid/box
   - Run docking (moldina-runner's run_docking)
   - Analyze and visualize results
""")


if __name__ == "__main__":
    print("\n")
    print("╔" + "=" * 58 + "╗")
    print("║" + " " * 10 + "LIGAND PREPARATION EXAMPLES" + " " * 21 + "║")
    print("╚" + "=" * 58 + "╝")

    try:
        outcomes = [
            example_1_download_and_prepare_ligand(),
            example_2_download_ligand_from_complex(),
            example_3_batch_preparation(),
        ]
    except requests.exceptions.ConnectionError:
        print("\n✗ Error: Could not connect to the services.")
        print("   Start the stack (docker compose up -d) and check:")
        print(f"   - RCSB Downloader: {RCSB_SERVER}")
        print(f"   - Ligand Preparer: {LIGAND_SERVER}")
        sys.exit(1)

    print_usage_tips()
    print("\n" + "=" * 60)
    print(f"{sum(outcomes)} of {len(outcomes)} examples succeeded.")
    print(f"Files are in demo_output/{posixpath.basename(WORK_FOLDER)}/ on the host.")
    print("=" * 60)
    sys.exit(0 if all(outcomes) else 1)
