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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional, Tuple

# Default port numbers per service
SERVICE_DEFAULT_PORTS: dict[str, int] = {
    "rcsb_downloader": 8001,
    "ligand_preparer": 8002,
    "protein_preparer": 8003,
    "moldina_runner": 8004,
}

# The Host names every service and the GUI answer (DNS-rebinding guard): the loopback names a
# local client uses. Each service also answers its compose name, and DOCKING_ALLOWED_HOSTS adds
# more (comma-separated).
DEFAULT_ALLOWED_HOSTS: Tuple[str, ...] = ("localhost", "127.0.0.1", "::1")
ALLOWED_HOSTS_ENV = "DOCKING_ALLOWED_HOSTS"
SERVICE_HOST_NAMES: dict[str, str] = {
    "rcsb_downloader": "rcsb-downloader",
    "ligand_preparer": "ligand-preparer",
    "protein_preparer": "protein-preparer",
    "moldina_runner": "moldina-runner",
}

# Where a Tool's path arguments may point (common/path_confinement.py): each call stays inside
# one work folder, a first-level folder under one of these roots. MCP_PATH_ROOTS names others,
# separated by os.pathsep.
DEFAULT_PATH_ROOTS: Tuple[str, ...] = (
    "/app/orchestrator_output", "/app/demo_output", "/app/cache/validation",
)
PATH_ROOTS_ENV = "MCP_PATH_ROOTS"

# Where a Workflow's Ligand folder may be (common/file_utils.scan_ligand_folder): the output
# base, plus the comma-separated folders this variable names.
LIGAND_FOLDER_ROOTS_ENV = "DOCKING_LIGAND_FOLDER_ROOTS"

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

# The largest request body a service reads (waitress refuses a larger one with 413 before
# buffering it; waitress's own default is 1 GiB). 8 MiB holds any Tool call the platform makes.
MAX_REQUEST_BODY_ENV = "MCP_MAX_REQUEST_BODY_BYTES"
MAX_REQUEST_BODY_DEFAULT = 8 * 1024 * 1024
MAX_REQUEST_BODY_BOUNDS: Tuple[int, int] = (1024, 1024 * 1024 * 1024)

PORT_BOUNDS: Tuple[int, int] = (1, 65535)

# Where a composition root reaches the four Tool services: MCP_*_URL over these defaults.
MCP_SERVICE_DEFAULT_URLS: dict[str, str] = {
    "rcsb_downloader": "http://localhost:8001",
    "ligand_preparer": "http://localhost:8002",
    "protein_preparer": "http://localhost:8003",
    "moldina_runner": "http://localhost:8004",
}
MCP_SERVICE_URL_ENV_VARS: dict[str, str] = {
    "rcsb_downloader": "MCP_RCSB_DOWNLOADER_URL",
    "ligand_preparer": "MCP_LIGAND_PREPARER_URL",
    "protein_preparer": "MCP_PROTEIN_PREPARER_URL",
    "moldina_runner": "MCP_MOLDINA_RUNNER_URL",
}

# The secret every /mcp request carries (Authorization: Bearer <secret>), shared by the four
# services and their callers. Required, at least this long: the installer writes 64 hex characters.
SHARED_SECRET_ENV = "MCP_SHARED_SECRET"
SHARED_SECRET_MIN_LENGTH = 32


class ConfigError(ValueError):
    """An environment variable holds a value the services cannot run with.

    A secret's value is never kept or shown: pass ``value=None`` and ``secret=True``.
    """

    def __init__(self, variable: str, value: Optional[str], reason: str, *, secret: bool = False):
        self.variable = variable
        self.value = None if secret else value
        self.reason = reason
        super().__init__(f"{variable}: {reason}" if secret else f"{variable}={value!r}: {reason}")


@dataclass(frozen=True)
class ServerSettings:
    """The checked values one MCP server is built with."""

    tool_runtime_seconds: int = MAX_TOOL_RUNTIME_DEFAULT
    tool_threads: int = MCP_SERVER_THREADS_DEFAULT
    health_reserve_threads: int = MCP_HEALTH_RESERVE_THREADS_DEFAULT
    co_dock_ligands: int = MAX_CO_DOCK_LIGANDS_DEFAULT
    # The Host names the server answers; any other Host is refused before anything runs.
    allowed_hosts: frozenset = frozenset(DEFAULT_ALLOWED_HOSTS)
    # The path roots a Tool call's paths must lie under (one work folder per call).
    path_roots: Tuple[str, ...] = DEFAULT_PATH_ROOTS
    # The largest /mcp request body read; a larger one is answered 413 unread.
    max_request_body_bytes: int = MAX_REQUEST_BODY_DEFAULT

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


def load_allowed_hosts(service: Optional[str], environ: Optional[Mapping[str, str]] = None) -> frozenset:
    """The Host names *service* answers (``None``: the GUI): :data:`DEFAULT_ALLOWED_HOSTS`, the
    service's compose name, and the comma-separated names in ``DOCKING_ALLOWED_HOSTS`` of
    *environ* (default: ``os.environ``). Names are lower-cased, a bracketed IPv6 address loses its
    brackets, and empty items are dropped. A ``*`` is a :class:`ConfigError`: the services match
    names exactly, so a wildcard would allow nothing there and everything in the GUI."""
    env = os.environ if environ is None else environ
    names = set(DEFAULT_ALLOWED_HOSTS)
    if service is not None:
        names.add(SERVICE_HOST_NAMES[service])
    raw = env.get(ALLOWED_HOSTS_ENV, "")
    for item in raw.split(","):
        name = item.strip().lower()
        if "*" in name:
            raise ConfigError(ALLOWED_HOSTS_ENV, raw, f"{name!r} is a wildcard; list each name")
        if name.startswith("[") and name.endswith("]"):
            name = name[1:-1]
        names.add(name)
    names.discard("")
    return frozenset(names)


def gui_host_patterns(allowed: frozenset) -> list:
    """*allowed* as the GUI's Starlette host check needs it, sorted: Starlette compares the host as
    the header spells it, so each IPv6 address is listed bracketed as well."""
    return sorted(allowed | {f"[{name}]" for name in allowed if ":" in name})


def host_allowed(header: Optional[str], allowed: frozenset) -> bool:
    """Whether a request's raw ``Host`` header names one of *allowed* (port and case ignored).

    A missing or empty header is refused, as is anything that is not ``name[:port]`` or
    ``[ipv6][:port]``: a bare IPv6 address is not a valid Host.
    """
    host = (header or "").strip().lower()
    if host.startswith("["):
        name, bracket, rest = host[1:].partition("]")
        if not bracket or (rest and not rest.startswith(":")):
            return False
    else:
        name, _, port = host.partition(":")
        if ":" in port:
            return False
    return bool(name) and name in allowed


def load_path_roots(environ: Mapping[str, str]) -> Tuple[str, ...]:
    """The path roots ``MCP_PATH_ROOTS`` names in *environ* (``os.pathsep``-separated, empty
    items dropped), or :data:`DEFAULT_PATH_ROOTS` when it names none. A relative root is a
    :class:`ConfigError`: it would depend on the service's working directory."""
    raw = environ.get(PATH_ROOTS_ENV, "")
    roots = tuple(item.strip() for item in raw.split(os.pathsep) if item.strip())
    for root in roots:
        if not os.path.isabs(root):
            raise ConfigError(PATH_ROOTS_ENV, raw, f"{root!r} is not an absolute path")
    return roots or DEFAULT_PATH_ROOTS


def load_ligand_folder_roots(
    output_base: "os.PathLike[str] | str", environ: Optional[Mapping[str, str]] = None
) -> Tuple[Path, ...]:
    """The folders a Ligand folder may lie in: *output_base*, then each comma-separated folder
    ``DOCKING_LIGAND_FOLDER_ROOTS`` names in *environ* (default: ``os.environ``)."""
    env = os.environ if environ is None else environ
    named = (item.strip() for item in env.get(LIGAND_FOLDER_ROOTS_ENV, "").split(","))
    return (Path(output_base), *(Path(item) for item in named if item))


def load_server_settings(environ: Optional[Mapping[str, str]] = None, service: Optional[str] = None) -> ServerSettings:
    """Read and check every server variable in *environ* (default: ``os.environ``); *service*
    names whose Host names the server answers (:func:`load_allowed_hosts`).

    The four service ports are checked too, so a bad one stops any service at
    startup. Raises :class:`ConfigError` for the first bad value.
    """
    env = os.environ if environ is None else environ
    for port_service, variable in SERVICE_PORT_ENV_VARS.items():
        _bounded_int(env, variable, SERVICE_DEFAULT_PORTS[port_service], PORT_BOUNDS)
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
        allowed_hosts=load_allowed_hosts(service, env),
        path_roots=load_path_roots(env),
        max_request_body_bytes=_bounded_int(
            env, MAX_REQUEST_BODY_ENV, MAX_REQUEST_BODY_DEFAULT, MAX_REQUEST_BODY_BOUNDS
        ),
    )


def load_shared_secret(environ: Optional[Mapping[str, str]] = None) -> str:
    """The shared secret from *environ* (default: ``os.environ``).

    Raises :class:`ConfigError` naming the variable, never its value, when it is unset, empty or
    shorter than ``SHARED_SECRET_MIN_LENGTH`` characters.
    """
    env = os.environ if environ is None else environ
    secret = env.get(SHARED_SECRET_ENV) or ""
    if not secret:
        raise ConfigError(SHARED_SECRET_ENV, None, "not set; the installer writes one into .env",
                          secret=True)
    if len(secret) < SHARED_SECRET_MIN_LENGTH:
        raise ConfigError(SHARED_SECRET_ENV, None,
                          f"shorter than {SHARED_SECRET_MIN_LENGTH} characters", secret=True)
    return secret


@dataclass(frozen=True)
class ToolServiceSettings:
    """Where the four Tool services are, and the secret their callers send."""

    urls: dict[str, str]
    secret: str = field(repr=False)


def load_tool_service_settings(environ: Optional[Mapping[str, str]] = None) -> ToolServiceSettings:
    """The service URLs (``MCP_*_URL`` over the defaults) and the shared secret from *environ*
    (default: ``os.environ``); :class:`ConfigError` as in :func:`load_shared_secret`."""
    env = os.environ if environ is None else environ
    urls = {name: env.get(MCP_SERVICE_URL_ENV_VARS[name], default)
            for name, default in MCP_SERVICE_DEFAULT_URLS.items()}
    return ToolServiceSettings(urls=urls, secret=load_shared_secret(env))


def get_service_port(service_name: str) -> int:
    """Return the port for *service_name*, respecting env-var override.

    Raises KeyError for an unknown service and ConfigError for a bad value.
    """
    env_var = SERVICE_PORT_ENV_VARS[service_name]
    return _bounded_int(os.environ, env_var, SERVICE_DEFAULT_PORTS[service_name], PORT_BOUNDS)


def get_cache_dir() -> str:
    """Return the cache directory path, respecting CACHE_DIR env override."""
    return os.getenv(CACHE_DIR_ENV, CACHE_DIR_DEFAULT)


def get_max_co_dock_ligands() -> int:
    """Return the most ligands one co-dock call may hold, respecting MAX_CO_DOCK_LIGANDS."""
    return _bounded_int(
        os.environ, MAX_CO_DOCK_LIGANDS_ENV, MAX_CO_DOCK_LIGANDS_DEFAULT, MAX_CO_DOCK_LIGANDS_BOUNDS
    )
