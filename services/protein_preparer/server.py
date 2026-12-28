"""
Protein Preparer MCP Server

This server provides an MCP tool to prepare proteins for AutoDock Vina docking.
"""
import logging
from typing import Optional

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
from services.protein_preparer import ProteinPreparer
logger = logging.getLogger(__name__)


class ProteinPreparerServer(MCPServer):
    """MCP Server for protein preparation."""

    #: What the envelope confines to one work folder (common/path_confinement.py).
    TOOL_PATH_ARGUMENTS = {"prepare_proteins": ("protein_paths", "output_dir")}
    
    def __init__(self, port: int = 8003, host: str = "0.0.0.0", cache_dir: str = "./cache",
                 *, settings: ServerSettings, shared_secret: str,
                 preparer: Optional[ProteinPreparer] = None):
        """*preparer* serves the Tools; by default a `ProteinPreparer` (which needs RDKit)."""
        super().__init__("protein_preparer", port, host, settings=settings, shared_secret=shared_secret)
        if preparer is not None:
            self.preparer = preparer
            return
        try:
            self.preparer = ProteinPreparer(cache_dir=cache_dir)
        except RuntimeError as e:
            logger.error(f"Failed to initialize ProteinPreparer: {e}")
            logger.error("Please install RDKit: pip install rdkit")
            raise
    
    def setup_tools(self):
        """Register the prepare_proteins tool."""
        
        def prepare_proteins_handler(
            protein_paths: list,
            output_dir: str,
            ph: float = 7.4,
            add_hydrogens: bool = True,
            remove_waters: bool = True,
            remove_heteroatoms: bool = False,
            keep_residues: Optional[list] = None
        ) -> dict:
            """Handler for prepare_proteins tool."""
            return self.preparer.prepare_proteins(
                protein_paths=protein_paths,
                output_dir=output_dir,
                ph=ph,
                add_hydrogens=add_hydrogens,
                remove_waters=remove_waters,
                remove_heteroatoms=remove_heteroatoms,
                keep_residues=keep_residues
            )
        
        register_mcp_tool(
            self,
            name="prepare_proteins",
            description="Prepare protein structures for AutoDock Vina docking",
            handler=prepare_proteins_handler,
            parameters=build_tool_parameters([
                ("protein_paths", "array", "List of paths to protein files to prepare (.pdb, or .cif/.mmcif, converted with gemmi)", True),
                ("output_dir", "string", "Directory where prepared PDBQT files will be saved", True),
                ("ph", "number", "pH the receptor is protonated at, applied with pdb2pqr/PROPKA (default: 7.4)"),
                ("add_hydrogens", "boolean", "Add explicit hydrogens (default: true). false is not honoured by the receptor path, which protonates at ph; the result warns"),
                ("remove_waters", "boolean", "Remove water molecules (default: true)"),
                ("remove_heteroatoms", "boolean", "Remove all heteroatoms/ligands (default: false). Non-standard residues are dropped either way: the receptor path has no parameters for them, and the result lists them in dropped_residues"),
                ("keep_residues", "array", "Residue names to keep (e.g., ['HEM', 'NAD']). Not honoured by the receptor path, which drops every non-standard residue; the result warns when a request could not be kept"),
            ]),
            # The batch's fields; `prepared_proteins` shows one prepared receptor's fields.
            returns={
                "status": "string",
                "prepared_proteins": [{
                    "id": "string",
                    "input_path": "string",
                    "pdb_path": "string",
                    "pdbqt_path": "string",
                    "checksum": "string",
                    "charges": "string",
                    "ph_applied": "boolean",
                    "ph_method": "string",
                    "conversion_method": "string",
                    "dropped_residues": "array",
                    "dropped_residue_ids": "array",
                    "renumbered_residues": "object",
                    "preparation_version": "number",
                    "fallback_reason": "string",
                    "warnings": "array",
                    "tool_versions": "object",
                    "initial_atoms": "number",
                    "final_atoms": "number",
                    "atoms_removed": "number",
                    "preparation_params": "object",
                }],
                "errors": [{"protein": "string", "error": "string"}],
                "successful": "number",
                "failed": "number",
                "total": "number",
                "preparation_version": "number",
            },
        )


def main():
    """Start the protein preparer MCP server."""
    configure_service_logging("protein_preparer")
    parser = build_service_arg_parser("protein_preparer", "Protein Preparer MCP Server")
    args = parser.parse_args()
    settings, shared_secret = load_server_config("protein_preparer")
    server = ProteinPreparerServer(
        host=args.host,
        port=resolve_port("protein_preparer", args.port),
        cache_dir=resolve_cache_dir(args.cache_dir),
        settings=settings,
        shared_secret=shared_secret,
    )
    server.run()


if __name__ == "__main__":
    main()
