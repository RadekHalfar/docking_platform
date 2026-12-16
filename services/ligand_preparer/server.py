"""
Ligand Preparer MCP Server

Exposes prepare_ligands tool via JSON-RPC.
"""
import logging
from typing import List, Optional

from common.mcp_base import MCPServer
from common.config import ServerSettings
from common.mcp_bootstrap import (
    build_service_arg_parser,
    configure_service_logging,
    load_server_config,
    resolve_cache_dir,
    resolve_port,
)
from common.mcp_tooling import build_tool_parameters, register_mcp_tool
from services.ligand_preparer import LigandPreparer
logger = logging.getLogger(__name__)


class LigandPreparerServer(MCPServer):
    """MCP Server for ligand preparation."""

    #: What the envelope confines to one work folder (common/path_confinement.py).
    TOOL_PATH_ARGUMENTS = {
        "prepare_ligands": ("ligand_paths", "output_dir"),
        "convert_docked_poses": ("pose_results[].output_path", "output_dir"),
    }
    
    def __init__(self, port: int = 8002, host: str = "0.0.0.0", cache_dir: str = "./cache",
                 *, settings: ServerSettings, shared_secret: str,
                 preparer: Optional[LigandPreparer] = None):
        """*preparer* serves the Tools; by default a `LigandPreparer` (which needs RDKit)."""
        super().__init__("ligand_preparer", port, host, settings=settings, shared_secret=shared_secret)
        if preparer is not None:
            self.preparer = preparer
            return
        try:
            self.preparer = LigandPreparer(cache_dir=cache_dir)
        except RuntimeError as e:
            logger.error(f"Failed to initialize LigandPreparer: {e}")
            logger.error("Please install RDKit: pip install rdkit")
            raise
    
    def setup_tools(self):
        """Register the service's Tools."""
        
        def prepare_ligands_handler(
            ligand_paths: list,
            output_dir: str,
            ph: float = 7.4,
            add_hydrogens: bool = True,
            generate_3d: bool = True,
            optimize: bool = True
        ) -> dict:
            """Handler for prepare_ligands tool."""
            return self.preparer.prepare_ligands(
                ligand_paths=ligand_paths,
                output_dir=output_dir,
                ph=ph,
                add_hydrogens=add_hydrogens,
                generate_3d=generate_3d,
                optimize=optimize
            )
        
        register_mcp_tool(
            self,
            name="prepare_ligands",
            description=(
                "Prepare ligand molecules for AutoDock Vina docking (convert to PDBQT with "
                "proper charges and hydrogens). A multi-molecule SDF file (multiple "
                "$$$$-delimited records) expands into one prepared ligand per molecule."
            ),
            handler=prepare_ligands_handler,
            parameters=build_tool_parameters([
                ("ligand_paths", "array", "List of paths to ligand files (SDF, MOL, MOL2, or an already-prepared PDBQT, used as-is). A single SDF path may contain multiple molecules, each of which is prepared separately.", True),
                ("output_dir", "string", "Directory to save prepared ligands (absolute, in the same work folder as the ligand files)", True),
                ("ph", "number", "pH for protonation state (default: 7.4)"),
                ("add_hydrogens", "boolean", "Add explicit hydrogens (default: true)"),
                ("generate_3d", "boolean", "Generate 3D coordinates if missing (default: true)"),
                ("optimize", "boolean", "Optimize 3D structure with force field (default: true)"),
            ]),
            # The batch's fields; `prepared_ligands` shows one prepared ligand's fields.
            returns={
                "status": "string",
                "prepared_ligands": [{
                    "id": "string",
                    "input_path": "string",
                    "pdb_path": "string",
                    "pdbqt_path": "string",
                    "checksum": "string",
                    "charges": "string",
                    "ph_applied": "boolean",
                    "ph_method": "string",
                    "repairs": "array",
                    "conversion_method": "string",
                    "rotatable_bonds": "number",
                    "preparation_version": "number",
                    "fallback_reason": "string",
                    "warnings": "array",
                    "tool_versions": "object",
                    "preparation_params": "object",
                }],
                "errors": [{"ligand": "string", "error": "string", "tool": "string"}],
                "successful": "number",
                "failed": "number",
                "total": "number",
                "total_ligands": "number",
                "preparation_version": "number",
            },
        )

        def convert_docked_poses_handler(
            pose_results: list,
            output_dir: str,
            formats: Optional[List[str]] = None,
        ) -> dict:
            """Handler for convert_docked_poses tool.

            `formats` is annotated Optional and the tuple is built here, inside the call:
            a `list = None` default is a type error that a caller passing no formats would
            only meet at runtime.
            """
            kwargs = {}
            if formats:
                kwargs["formats"] = tuple(formats)
            return self.preparer.convert_docked_poses(
                pose_results=pose_results,
                output_dir=output_dir,
                **kwargs,
            )

        register_mcp_tool(
            self,
            name="convert_docked_poses",
            description=(
                "Convert each ligand's docked-pose PDBQT (all Vina/Moldina modes) into one "
                "multi-pose file per requested format (default: sdf, pdb, mol2), restoring "
                "bond orders via Meeko's PDBQT->RDKit round trip (falls back to OpenBabel, "
                "converting each format independently, if that fails)."
            ),
            handler=convert_docked_poses_handler,
            parameters=build_tool_parameters([
                ("pose_results", "array", "Per-ligand docking result dicts (ligand_id, output_path, modes) as produced by run_docking", True),
                ("output_dir", "string", "Directory to write <ligand_id>_poses.<format> files to", True),
                ("formats", "array", "Output formats to write: any of 'sdf', 'pdb', 'mol2' (default: all three; PDBQT is never generated here since it's already the native docked-pose file)"),
            ]),
            returns={
                # `partial` joins `ok` and `failed`: some ligand's poses were lost, and
                # every lost pose file is named in `errors` with its reason.
                "status": "string",
                "converted": [{
                    "ligand_id": "string",
                    "conversion_method": "string",
                    "num_poses": "number",
                    "sdf_path": "string",
                    "pdb_path": "string",
                    "mol2_path": "string",
                }],
                "errors": [{"ligand_id": "string", "error": "string"}],
            },
        )


def main():
    """Run the Ligand Preparer MCP server."""
    configure_service_logging("ligand_preparer")
    parser = build_service_arg_parser("ligand_preparer", "Ligand Preparer MCP Server")
    args = parser.parse_args()
    settings, shared_secret = load_server_config("ligand_preparer")
    server = LigandPreparerServer(
        host=args.host,
        port=resolve_port("ligand_preparer", args.port),
        cache_dir=resolve_cache_dir(args.cache_dir),
        settings=settings,
        shared_secret=shared_secret,
    )
    server.run()


if __name__ == "__main__":
    main()
