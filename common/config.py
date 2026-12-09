"""
Shared runtime configuration defaults for MCP service servers.

Each service reads its port from an environment variable whose name is
listed in SERVICE_PORT_ENV_VARS, falling back to SERVICE_DEFAULT_PORTS.
The cache directory is shared across all services via CACHE_DIR_ENV.

Every numeric server variable is checked against its bounds here, once, when a
server is built (:func:`load_server_settings`), so a bad value stops the
service at startup with the variable named, instead of failing every call.
"""
import os
from dataclasses import dataclass
from typing import Mapping, Optional, Tuple

# Default port numbers per service
SERVICE_DEFAULT_PORTS: dict[str, int] = {
    "rcsb_downloader": 8001,
    "ligand_preparer": 8002,
    "protein_preparer": 8003,
    "moldina_runner": 8004,
}

# Environment-variable names that override port defaults
SERVICE_PORT_ENV_VARS: dict[str, str] = {
    "rcsb_downloader": "RCSB_DOWNLOADER_PORT",
    "ligand_preparer": "LIGAND_PREPARER_PORT",
    "protein_preparer": "PROTEIN_PREPARER_PORT",
    "moldina_runner": "MOLDINA_RUNNER_PORT",
}

# Shared cache-directory env var / default
CACHE_DIR_ENV = "CACHE_DIR"
CACHE_DIR_DEFAULT = "./cache"

# Per-tool-call timeout, shared by every MCP service (see common/mcp_base.py).
# Was already documented in .env.example but never actually read anywhere.
MAX_TOOL_RUNTIME_ENV = "MAX_JOB_RUNTIME_SECONDS"
MAX_TOOL_RUNTIME_DEFAULT = 3600
# Up to a week: 0 would time out every call, and a far larger value overflows
# the executor's wait.
MAX_TOOL_RUNTIME_BOUNDS: Tuple[int, int] = (1, 604800)

# Tool-executor pool size per service (see common/mcp_base.py).
MCP_SERVER_THREADS_ENV = "MCP_SERVER_THREADS"
MCP_SERVER_THREADS_DEFAULT = 8
MCP_SERVER_THREADS_BOUNDS: Tuple[int, int] = (1, 256)

# Extra waitress threads kept free for /health and tools/list.
MCP_HEALTH_RESERVE_THREADS_ENV = "MCP_HEALTH_RESERVE_THREADS"
MCP_HEALTH_RESERVE_THREADS_DEFAULT = 4
MCP_HEALTH_RESERVE_THREADS_BOUNDS: Tuple[int, int] = (1, 64)

# The most ligands one co-dock call may place in one Docking box (moldina-runner). Four copies
# of ATP already overflow a 24 A box, and four is the most PSO copies whose time estimate
# (common/docking_budget.py) fits the default one-hour tool limit.
MAX_CO_DOCK_LIGANDS_ENV = "MAX_CO_DOCK_LIGANDS"
MAX_CO_DOCK_LIGANDS_DEFAULT = 4
MAX_CO_DOCK_LIGANDS_BOUNDS: Tuple[int, int] = (2, 16)

PORT_BOUNDS: Tuple[int, int] = (1, 65535)


class ConfigError(ValueError):
    """An environment variable holds a value the services cannot run with."""

    def __init__(self, variable: str, value: Optional[str], reason: str):
        self.variable = variable
        self.value = value
        self.reason = reason
        super().__init__(f"{variable}={value!r}: {reason}")


@dataclass(frozen=True)
class ServerSettings:
    """The checked values one MCP server is built with."""

    tool_runtime_seconds: int
    tool_threads: int
    health_reserve_threads: int
    co_dock_ligands: int = MAX_CO_DOCK_LIGANDS_DEFAULT

    @property
    def waitress_threads(self) -> int:
        """Larger than the tool pool, so /health answers while every tool thread is busy."""
        return self.tool_threads + self.health_reserve_threads


def _bounded_int(
    environ: Mapping[str, str], variable: str, default: int, bounds: Tuple[int, int]
) -> int:
    """The integer value of *variable* in *environ* (or *default*), inside *bounds* inclusive."""
    raw = environ.get(variable)
    if raw is None:
        return default
    low, high = bounds
    try:
        value = int(raw.strip())
    except ValueError:
        raise ConfigError(variable, raw, f"not an integer (expected {low}-{high})") from None
    if not low <= value <= high:
        raise ConfigError(variable, raw, f"outside {low}-{high}")
    return value


def load_server_settings(environ: Optional[Mapping[str, str]] = None) -> ServerSettings:
    """Read and check every server variable in *environ* (default: ``os.environ``).

    The four service ports are checked too, so a bad one stops any service at
    startup. Raises :class:`ConfigError` for the first bad value.
    """
    env = os.environ if environ is None else environ
    for service, variable in SERVICE_PORT_ENV_VARS.items():
        _bounded_int(env, variable, SERVICE_DEFAULT_PORTS[service], PORT_BOUNDS)
    return ServerSettings(
        tool_runtime_seconds=_bounded_int(
            env, MAX_TOOL_RUNTIME_ENV, MAX_TOOL_RUNTIME_DEFAULT, MAX_TOOL_RUNTIME_BOUNDS
        ),
        tool_threads=_bounded_int(
            env, MCP_SERVER_THREADS_ENV, MCP_SERVER_THREADS_DEFAULT, MCP_SERVER_THREADS_BOUNDS
        ),
        health_reserve_threads=_bounded_int(
            env, MCP_HEALTH_RESERVE_THREADS_ENV, MCP_HEALTH_RESERVE_THREADS_DEFAULT,
            MCP_HEALTH_RESERVE_THREADS_BOUNDS,
        ),
        co_dock_ligands=_bounded_int(
            env, MAX_CO_DOCK_LIGANDS_ENV, MAX_CO_DOCK_LIGANDS_DEFAULT, MAX_CO_DOCK_LIGANDS_BOUNDS
        ),
    )


def get_service_port(service_name: str) -> int:
    """Return the port for *service_name*, respecting env-var override.

    Raises KeyError for an unknown service and ConfigError for a bad value.
    """
    env_var = SERVICE_PORT_ENV_VARS[service_name]
    return _bounded_int(os.environ, env_var, SERVICE_DEFAULT_PORTS[service_name], PORT_BOUNDS)


def get_cache_dir() -> str:
    """Return the cache directory path, respecting CACHE_DIR env override."""
    return os.getenv(CACHE_DIR_ENV, CACHE_DIR_DEFAULT)


def get_max_tool_runtime_seconds() -> int:
    """Return the per-tool-call timeout, respecting MAX_JOB_RUNTIME_SECONDS override."""
    return _bounded_int(os.environ, MAX_TOOL_RUNTIME_ENV, MAX_TOOL_RUNTIME_DEFAULT, MAX_TOOL_RUNTIME_BOUNDS)


def get_max_co_dock_ligands() -> int:
    """Return the most ligands one co-dock call may hold, respecting MAX_CO_DOCK_LIGANDS."""
    return _bounded_int(
        os.environ, MAX_CO_DOCK_LIGANDS_ENV, MAX_CO_DOCK_LIGANDS_DEFAULT, MAX_CO_DOCK_LIGANDS_BOUNDS
    )
