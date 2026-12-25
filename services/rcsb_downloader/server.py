"""
RCSB Downloader MCP Server

Exposes download_structures tool via JSON-RPC.
"""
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
from services.rcsb_downloader import RCSBDownloader


class RCSBDownloaderServer(MCPServer):
    """MCP Server for RCSB PDB downloads."""

    #: What the envelope confines to one work folder (common/path_confinement.py).
    TOOL_PATH_ARGUMENTS = {"download_structures": ("save_dir",)}
    
    def __init__(self, port: int = 8001, host: str = "0.0.0.0", cache_dir: str = "./cache",
                 *, settings: ServerSettings, shared_secret: str,
                 downloader: Optional[RCSBDownloader] = None):
        """*downloader* serves the Tools; by default an `RCSBDownloader` caching in *cache_dir*."""
        super().__init__("rcsb_downloader", port, host, settings=settings, shared_secret=shared_secret)
        self.downloader = RCSBDownloader(cache_dir=cache_dir) if downloader is None else downloader
    
    def setup_tools(self):
        """Register the service's Tools."""

        def search_ligands_handler(name: str, max_results: int = 10) -> dict:
            """Handler for search_ligands tool."""
            return {
                "query": name,
                "candidates": self.downloader.search_ligands(name=name, max_results=max_results),
            }
        
        def download_structures_handler(
            save_dir: str,
            protein_id: Optional[str] = None,
            ligand_ids: Optional[list] = None,
            enable_name_resolution: bool = False,
            formats: Optional[dict] = None,
        ) -> dict:
            """Handler for download_structures tool."""
            return self.downloader.download_structures(
                protein_id=protein_id,
                ligand_ids=ligand_ids,
                enable_name_resolution=enable_name_resolution,
                formats=formats,
                save_dir=save_dir
            )

        register_mcp_tool(
            self,
            name="search_ligands",
            description="Search RCSB ligands by common name and return ranked component ID candidates",
            handler=search_ligands_handler,
            parameters=build_tool_parameters([
                ("name", "string", "Ligand search text (e.g., 'aspirin')", True),
                ("max_results", "number", "Maximum number of candidates to return (default: 10)"),
            ]),
            # The result's top-level fields; an array of entries shows one entry's fields.
            returns={
                "query": "string",
                "candidates": [{"component_id": "string", "name": "string", "score": "number"}],
            },
        )
        
        register_mcp_tool(
            self,
            name="download_structures",
            description="Download protein structures and ligands from RCSB PDB",
            handler=download_structures_handler,
            parameters=build_tool_parameters([
                ("protein_id", "string", "PDB identifier (4 characters, e.g., '1ABC'). Omit to skip protein download (e.g. when supplying a local protein file)."),
                ("ligand_ids", "array", "List of ligand identifiers or names (e.g., ['ATP', 'HEM', 'aspirin'])"),
                ("enable_name_resolution", "boolean", "Resolve ligand names to chem_comp IDs via RCSB search (default: false; use search_ligands + user selection for interactive flow)"),
                ("formats", "object", "File formats: {'protein': 'pdb'|'cif', 'ligand': 'sdf'|'mol'}"),
                ("save_dir", "string", "Directory to save downloaded files (absolute, inside a work folder)", True),
            ]),
            returns={
                # `partial`: a ligand was lost (named in failed_ligands) but something arrived.
                "status": "string",
                "protein_path": "string",
                "ligand_paths": "array",
                "sources": {"protein": "string", "ligands": "array"},
                "checksums": {"protein": "string", "ligands": "array"},
                "failed_ligands": [{"ligand_id": "string", "error": "string"}],
                "name_resolutions": [{"query": "string", "component_id": "string", "via": "string"}],
                # The request's own failure, when it had nothing to download.
                "errors": [{"tool": "string", "error": "string"}],
            },
        )


def main():
    """Run the RCSB Downloader MCP server."""
    configure_service_logging("rcsb_downloader")
    parser = build_service_arg_parser("rcsb_downloader", "RCSB Downloader MCP Server")
    args = parser.parse_args()
    settings, shared_secret = load_server_config("rcsb_downloader")
    server = RCSBDownloaderServer(
        host=args.host,
        port=resolve_port("rcsb_downloader", args.port),
        cache_dir=resolve_cache_dir(args.cache_dir),
        settings=settings,
        shared_secret=shared_secret,
    )
    server.run()


if __name__ == "__main__":
    main()
