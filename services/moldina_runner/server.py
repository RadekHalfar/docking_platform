"""
Moldina Runner MCP Server

This server provides Moldina molecular docking capabilities through MCP.
It runs Moldina's PSO search (default) or the binary's classic Vina Monte
Carlo search, with WSL support on Windows.
"""
import os
import logging

from common.docking_algorithm import DEFAULT_DOCKING_ALGORITHM
from common.mcp_base import MCPServer
from common.config import ServerSettings
from common.mcp_bootstrap import build_service_arg_parser, configure_service_logging, load_server_config, resolve_port
from common.mcp_tooling import build_tool_parameters, register_mcp_tool
from common.tool_errors import MCPToolError
from services.moldina_runner import MoldinaRunner
logger = logging.getLogger(__name__)


class MoldinaRunnerServer(MCPServer):
    """MCP server for Moldina molecular docking"""

    #: What the envelope confines to one work folder (common/path_confinement.py).
    TOOL_PATH_ARGUMENTS = {"run_docking": ("receptor_path", "ligand_paths", "output_dir")}
    
    def __init__(
        self,
        port: int = 8004,
        host: str = "0.0.0.0",
        cache_dir: str = None,
        moldina_path: str | None = None,
        wsl_distro: str | None = None,
        *,
        settings: ServerSettings,
        shared_secret: str,
        runner: MoldinaRunner | None = None,
    ):
        """*runner* serves the Tool; by default a `MoldinaRunner` built on the first call, from
        *moldina_path* (or `MOLDINA_PATH`) and *wsl_distro*."""
        super().__init__("moldina_runner", port, host, settings=settings, shared_secret=shared_secret)
        self.cache_dir = cache_dir or os.path.join(os.path.expanduser("~"), ".docking_cache", "moldina")
        self.moldina_path = moldina_path or os.environ.get("MOLDINA_PATH")
        # Prefer explicit arg, then env var, then default Ubuntu
        self.wsl_distro = wsl_distro or os.environ.get("MOLDINA_WSL_DISTRO") or "Ubuntu"
        self.runner = runner
    
    def setup_tools(self):
        """Register the run_docking tool."""
        
        def run_docking_handler(
            receptor_path: str,
            ligand_paths: list,
            output_dir: str,
            center: list,
            box_size: list,
            cpu: int = 1,
            population: int = 500,
            exhaustiveness: int = 8,
            num_modes: int = 15,
            energy_range: float = 100.0,
            parallel: bool = False,
            max_workers: int = 1,
            docking_algorithm: str = DEFAULT_DOCKING_ALGORITHM,
            run_id: str | None = None,
            co_dock: bool = False,
            seed: int | None = None,
        ) -> dict:
            """Handler for run_docking tool."""
            # Initialize runner if needed
            if self.runner is None:
                try:
                    self.runner = MoldinaRunner(
                        cache_dir=self.cache_dir,
                        moldina_path=self.moldina_path,
                        wsl_distro=self.wsl_distro,
                        settings=self.settings,
                    )
                except RuntimeError as e:
                    logger.error(f"Failed to initialize MoldinaRunner: {e}")
                    # A Tool refusal keeps its message in the reply; a plain RuntimeError
                    # would reach the caller as an opaque "internal error (ref ...)", leaving
                    # a mis-built image's absent binary readable only in the container log.
                    raise MCPToolError(str(e)) from e
            
            # run_moldina_docking takes tuples; JSON brings lists. Anything
            # else goes through unchanged, so the runner refuses it naming the
            # field (common/docking_box) instead of tuple() raising TypeError.
            if isinstance(center, list):
                center = tuple(center)
            if isinstance(box_size, list):
                box_size = tuple(box_size)

            logger.info(f"Running {docking_algorithm} docking: {len(ligand_paths)} ligands")
            
            # Run docking
            results = self.runner.run_moldina_docking(
                receptor_path=receptor_path,
                ligand_paths=ligand_paths,
                output_dir=output_dir,
                center=center,
                box_size=box_size,
                cpu=cpu,
                population=population,
                exhaustiveness=exhaustiveness,
                num_modes=num_modes,
                energy_range=energy_range,
                parallel=parallel,
                max_workers=max_workers,
                docking_algorithm=docking_algorithm,
                run_id=run_id,
                co_dock=co_dock,
                seed=seed,
            )
            
            return results

        def stop_on_timeout(arguments: dict) -> bool:
            """Stop the run a timed-out call started, so it frees its slot."""
            if self.runner is None or not arguments.get("output_dir"):
                return False
            return self.runner.stop_live_run(arguments["output_dir"]) is not None
        
        register_mcp_tool(
            self,
            name="run_docking",
            description=(
                "Run molecular docking with the Moldina binary, using Moldina's PSO search "
                "(docking_algorithm='moldina', default) or classic Vina Monte Carlo search "
                "(docking_algorithm='vina'). Ligands are docked "
                "one at a time by default; set parallel=true to dock up to max_workers "
                "ligands concurrently instead. Set co_dock=true to co-dock: every path in "
                "ligand_paths (a repeated path is one more copy) is docked together in one box "
                "in one invocation, and the one result entry's affinity is the assembly's "
                "(affinity_scope 'assembly'), bounded by MAX_CO_DOCK_LIGANDS."
            ),
            handler=run_docking_handler,
            on_timeout=stop_on_timeout,
            parameters=build_tool_parameters([
                ("receptor_path", "string", "Path to receptor PDBQT file", True),
                ("ligand_paths", "array", "List of paths to ligand PDBQT files", True),
                ("output_dir", "string", "Directory for output files", True),
                ("center", "array", "Search box center coordinates [x, y, z]", True),
                ("box_size", "array", "Search box dimensions [x, y, z] in Angstroms", True),
                ("cpu", "number", "CPUs per ligand; Vina mode only, PSO ignores it (default: 1)"),
                ("population", "number", "Population size for PSO, ignored in Vina mode (default: 500, min: 5)"),
                ("exhaustiveness", "number", "Search exhaustiveness (default: 8)"),
                ("num_modes", "number", "Maximum number of binding modes (default: 15)"),
                ("energy_range", "number", "Maximum energy difference for modes in kcal/mol (default: 100.0)"),
                ("parallel", "boolean", "Dock ligands concurrently, up to max_workers at a time, instead of one at a time (default: false)"),
                ("max_workers", "number", "Maximum number of ligands to dock concurrently when parallel is true; clamped to the container's CPU quota divided by cpu in Vina mode (PSO uses 1 CPU per ligand) (default: 1)"),
                ("docking_algorithm", "string", "Search algorithm: 'moldina' (PSO, default) or 'vina' (classic Monte Carlo search)"),
                ("co_dock", "boolean", "Dock every path in ligand_paths together in one box, in one invocation; a repeated path is one more copy. One result entry for the assembly, with affinity_scope 'assembly'; parallel and max_workers are ignored; at most MAX_CO_DOCK_LIGANDS ligands (default: false)"),
                ("seed", "integer", "Random seed both searches honour, so the same inputs with the same seed give the same poses; 0 or above. A request that names none, or names 0 (the binary's own choose-one seed, which is not reproducible), is given a minted one, and the run records the seed it ran with either way"),
                ("run_id", "string", "Docking run id naming this run's per-run files (center_<run_id>.txt, parameters_<run_id>.txt, docking_progress_<run_id>.json, STOP_REQUESTED_<run_id>); 1-64 of [A-Za-z0-9_-], generated when omitted; single-use, since a stop flag is never deleted"),
            ]),
            # The run's fields; `results` shows one docked unit's fields (a single ligand carries
            # ligand_path, a co-docked assembly ligand_ids and ligand_paths).
            returns={
                "status": "string",
                "stopped": "boolean",
                "run_id": "string",
                "docking_algorithm": "string",
                "co_dock": "boolean",
                "workers": "number",
                # The random seed this run was given, so it can be re-docked.
                "seed": "number",
                # The search numbers this dock ran with, after clamping.
                "applied": {"exhaustiveness": "number", "population": "number",
                            "num_modes": "number", "energy_range": "number"},
                "skipped": "number",
                "receptor": "string",
                "total": "number",
                "successful": "number",
                "failed": "number",
                "errors": "array",
                "failed_ligands": [{"ligand_id": "string", "error": "string"}],
                "results": [{
                    "ligand_id": "string",
                    "ligand_path": "string",
                    "ligand_ids": "array",
                    "ligand_paths": "array",
                    "co_dock": "boolean",
                    "affinity_scope": "string",
                    "output_path": "string",
                    "log_path": "string",
                    "best_affinity": "number",
                    "modes": [{"mode": "number", "affinity": "number", "rmsd_lb": "number", "rmsd_ub": "number"}],
                    "num_modes_found": "number",
                    "checksum": "string",
                }],
                "config_file": "string",
                "parameters_file": "string",
                "progress_file": "string",
                "output_dir": "string",
            },
        )


def main():
    """Run the MCP server"""
    configure_service_logging("moldina_runner")
    parser = build_service_arg_parser(
        "moldina_runner", "Moldina Runner MCP Server",
        cache_dir_help="Cache directory (default: ~/.docking_cache/moldina)",
    )
    # --cache-dir's default is intentionally left as None here (not resolved
    # via common.config.get_cache_dir()) -- MoldinaRunner's own default,
    # ~/.docking_cache/moldina, differs from the other services' ./cache and
    # is applied inside MoldinaRunnerServer/__init__ itself when None.
    parser.add_argument(
        "--moldina-path",
        dest="moldina_path",
        default=None,
        help="Path to Moldina executable inside WSL/Linux (overrides auto-detect). Can also set env MOLDINA_PATH",
    )
    parser.add_argument(
        "--wsl-distro",
        dest="wsl_distro",
        default=None,
        help="WSL distribution name (default: Ubuntu). Can also set env MOLDINA_WSL_DISTRO",
    )

    args = parser.parse_args()
    settings, shared_secret = load_server_config("moldina_runner")

    server = MoldinaRunnerServer(
        host=args.host,
        port=resolve_port("moldina_runner", args.port),
        cache_dir=args.cache_dir,
        moldina_path=args.moldina_path,
        wsl_distro=args.wsl_distro,
        settings=settings,
        shared_secret=shared_secret,
    )
    server.run()


if __name__ == "__main__":
    main()
