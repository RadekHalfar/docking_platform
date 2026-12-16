"""Stage 6b, configuration (R0-53): EC4.

Hermetic: `load_server_settings(environ=...)`, `get_service_port`, a server built by
`harness.probe_server` from loaded settings, and a tool service's startup (`main()` of
`services.rcsb_downloader.server`, its public entry point) under a patched environment (Flask is
on the host; no socket is opened, because `waitress.serve` is replaced). The import check runs a
child interpreter so a bad environment can be given to a fresh import.

    python3 -m pytest tests/acceptance/6b/test_stage6b_config.py -p no:cacheprovider
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests import harness

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[3]

PORT_VARS = ["RCSB_DOWNLOADER_PORT", "LIGAND_PREPARER_PORT", "PROTEIN_PREPARER_PORT", "MOLDINA_RUNNER_PORT"]
SERVER_VARS = ["MAX_JOB_RUNTIME_SECONDS", "MCP_SERVER_THREADS", "MCP_HEALTH_RESERVE_THREADS", *PORT_VARS]

#: (variable, bad value): below, above, non-numeric and non-integer for each bound the stage states
#: (runtime 1–604800, tool threads 1–256, health reserve 1–64, ports 1–65535).
BAD_VALUES = [
    ("MAX_JOB_RUNTIME_SECONDS", "0"),
    ("MAX_JOB_RUNTIME_SECONDS", "-5"),
    ("MAX_JOB_RUNTIME_SECONDS", "604801"),
    ("MAX_JOB_RUNTIME_SECONDS", "1e9"),
    ("MAX_JOB_RUNTIME_SECONDS", "an hour"),
    ("MCP_SERVER_THREADS", "abc"),
    ("MCP_SERVER_THREADS", "0"),
    ("MCP_SERVER_THREADS", "257"),
    ("MCP_SERVER_THREADS", "4.5"),
    ("MCP_HEALTH_RESERVE_THREADS", "0"),
    ("MCP_HEALTH_RESERVE_THREADS", "65"),
    ("MCP_HEALTH_RESERVE_THREADS", "many"),
    *[(var, value) for var in PORT_VARS for value in ("0", "65536", "http", "8001.0")],
]


@pytest.fixture
def clean_env(monkeypatch):
    for var in SERVER_VARS:
        monkeypatch.delenv(var, raising=False)
    return monkeypatch


def _start_service(monkeypatch, tmp_path, served: list) -> None:
    """Start the RCSB downloader the way its container does (`main()`), under the environment
    already set plus `harness.service_env()`; `waitress.serve` records its thread count instead of
    opening a socket."""
    from services.rcsb_downloader.server import main

    for name, value in harness.service_env().items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("sys.argv", ["server.py", "--cache-dir", str(tmp_path / "cache")])
    monkeypatch.setattr("waitress.serve", lambda app, host, port, threads, **kwargs: served.append(threads))
    main()


def _assert_names(error, variable: str, value: str) -> None:
    from common.config import ConfigError

    assert isinstance(error, ConfigError)
    assert isinstance(error, ValueError)
    assert error.variable == variable
    assert error.value == value
    assert isinstance(error.reason, str) and error.reason
    assert str(error) == f"{variable}={value!r}: {error.reason}"


@pytest.mark.parametrize("variable, value", BAD_VALUES)
def test_load_server_settings_refuses_each_bad_value_naming_variable_and_value(variable, value):
    """EC4: any value of the four kinds of server variable "that is not an integer inside its
    bounds" raises `ConfigError` naming the variable and the value."""
    from common.config import ConfigError, load_server_settings

    with pytest.raises(ConfigError) as caught:
        load_server_settings({variable: value})

    _assert_names(caught.value, variable, value)


@pytest.mark.parametrize("variable, value", BAD_VALUES)
def test_constructing_an_mcp_server_with_a_bad_value_raises_config_error(clean_env, tmp_path, variable, value):
    """EC4: "… make `MCPServer` construction raise `ConfigError` naming the variable and the
    value" — the service stops at startup, not on its first tool call. Checked at the service's
    startup (`main()`), where the server is built from the environment, so it holds whether the
    server loads its settings itself or is given them by `main()`."""
    from common.config import ConfigError

    clean_env.setenv(variable, value)
    served: list = []
    with pytest.raises(ConfigError) as caught:
        _start_service(clean_env, tmp_path, served)

    _assert_names(caught.value, variable, value)
    assert served == [], "the service started serving with a bad value"


@pytest.mark.parametrize("variable, value", [("MCP_SERVER_THREADS", "abc"), ("MAX_JOB_RUNTIME_SECONDS", "0"),
                                             ("MCP_HEALTH_RESERVE_THREADS", "x")])
def test_importing_mcp_base_with_a_bad_value_raises_nothing(variable, value):
    """EC4: "importing `common.mcp_base` with a bad value raises nothing" (a fresh interpreter, so
    the import really happens under the bad value)."""
    env = {**os.environ, variable: value, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(REPO)}
    completed = subprocess.run(
        [sys.executable, "-c", "import common.mcp_base"],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=120,
    )
    assert completed.returncode == 0, completed.stderr


def test_get_service_port_raises_config_error(clean_env):
    """EC4 / public interface: `get_service_port(name)` "now raises ConfigError".
    (`get_max_tool_runtime_seconds` is no longer checked: Stage 13 removes it, R3-24; a bad
    `MAX_JOB_RUNTIME_SECONDS` is checked through `load_server_settings` and the service's startup
    above.)"""
    from common.config import ConfigError, get_service_port

    clean_env.setenv("MOLDINA_RUNNER_PORT", "70000")
    with pytest.raises(ConfigError) as caught:
        get_service_port("moldina_runner")
    _assert_names(caught.value, "MOLDINA_RUNNER_PORT", "70000")


def test_the_bounds_are_the_stated_ones():
    """EC4 / design: "Bounds live in `config.py`: runtime 1–604800 s, tool threads 1–256, health
    reserve 1–64, ports 1–65535"."""
    import common.config as config

    assert config.MAX_TOOL_RUNTIME_BOUNDS == (1, 604800)
    assert config.MCP_SERVER_THREADS_BOUNDS == (1, 256)
    assert config.MCP_HEALTH_RESERVE_THREADS_BOUNDS == (1, 64)
    assert config.PORT_BOUNDS == (1, 65535)
    assert (config.MCP_SERVER_THREADS_DEFAULT, config.MCP_HEALTH_RESERVE_THREADS_DEFAULT) == (8, 4)


@pytest.mark.parametrize(
    "environ, expected",
    [
        ({}, (3600, 8, 4)),
        ({"MAX_JOB_RUNTIME_SECONDS": "1", "MCP_SERVER_THREADS": "1", "MCP_HEALTH_RESERVE_THREADS": "1"}, (1, 1, 1)),
        ({"MAX_JOB_RUNTIME_SECONDS": "604800", "MCP_SERVER_THREADS": "256",
          "MCP_HEALTH_RESERVE_THREADS": "64"}, (604800, 256, 64)),
        ({"MAX_JOB_RUNTIME_SECONDS": "120", "RCSB_DOWNLOADER_PORT": "1", "MOLDINA_RUNNER_PORT": "65535"},
         (120, 8, 4)),
    ],
    ids=["defaults", "lower-bounds", "upper-bounds", "valid-ports"],
)
def test_valid_values_are_accepted_inclusive_of_the_bounds(environ, expected):
    """EC4: "Valid values behave as today" — every bound is inclusive, the defaults are today's."""
    from common.config import load_server_settings

    settings = load_server_settings(environ)

    assert (settings.tool_runtime_seconds, settings.tool_threads, settings.health_reserve_threads) == expected
    assert settings.waitress_threads == expected[1] + expected[2]


def test_a_valid_environment_sizes_the_server_from_its_settings(clean_env, tmp_path):
    """EC4: valid values reach the server: the settings loaded from the environment carry them,
    a server built with those settings reports them in `MCPServer.settings` and gives waitress
    tool threads + health reserve, and a service started under that environment serves with that
    many threads (read at startup, not at import)."""
    from common.config import load_server_settings

    environ = {"MCP_SERVER_THREADS": "3", "MCP_HEALTH_RESERVE_THREADS": "2", "MAX_JOB_RUNTIME_SECONDS": "90"}
    calls: list = []
    clean_env.setattr("waitress.serve", lambda app, host, port, threads, **kwargs: calls.append(threads))

    settings = load_server_settings(environ)
    server = harness.probe_server([], tool_runtime_seconds=settings.tool_runtime_seconds,
                                  tool_threads=settings.tool_threads,
                                  health_reserve_threads=settings.health_reserve_threads)
    server.run()

    assert server.settings.tool_threads == 3
    assert server.settings.health_reserve_threads == 2
    assert server.settings.tool_runtime_seconds == 90
    assert calls == [5]

    for name, value in environ.items():
        clean_env.setenv(name, value)
    _start_service(clean_env, tmp_path, calls)

    assert calls == [5, 5]


def test_the_import_time_thread_constants_are_gone():
    """EC4 / design: the module constants that parsed at import (`MCP_SERVER_THREADS`,
    `MCP_HEALTH_RESERVE_THREADS`, `WAITRESS_THREADS`) are removed from `common.mcp_base`."""
    import common.mcp_base as mcp_base

    for name in ("MCP_SERVER_THREADS", "MCP_HEALTH_RESERVE_THREADS", "WAITRESS_THREADS"):
        assert not hasattr(mcp_base, name), name
