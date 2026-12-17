"""Tests for common.config — port/cache-dir defaults and env-var overrides."""
import pytest
from common import config
from common.config import (
    CACHE_DIR_DEFAULT,
    SERVICE_DEFAULT_PORTS,
    SERVICE_PORT_ENV_VARS,
    get_cache_dir,
    get_service_port,
)

ALL_SERVICES = list(SERVICE_DEFAULT_PORTS.keys())


class TestGetServicePort:
    def test_returns_default_when_env_unset(self, monkeypatch):
        for service, default_port in SERVICE_DEFAULT_PORTS.items():
            env_var = SERVICE_PORT_ENV_VARS[service]
            monkeypatch.delenv(env_var, raising=False)
            assert get_service_port(service) == default_port

    def test_respects_env_override(self, monkeypatch):
        service = "rcsb_downloader"
        env_var = SERVICE_PORT_ENV_VARS[service]
        monkeypatch.setenv(env_var, "9999")
        assert get_service_port(service) == 9999

    def test_env_override_is_int(self, monkeypatch):
        service = "ligand_preparer"
        env_var = SERVICE_PORT_ENV_VARS[service]
        monkeypatch.setenv(env_var, "12345")
        result = get_service_port(service)
        assert isinstance(result, int)
        assert result == 12345

    def test_raises_on_unknown_service(self):
        with pytest.raises(KeyError):
            get_service_port("nonexistent_service")

    @pytest.mark.parametrize("service", ALL_SERVICES)
    def test_default_ports_are_positive(self, service):
        assert SERVICE_DEFAULT_PORTS[service] > 0

    @pytest.mark.parametrize("service", ALL_SERVICES)
    def test_each_service_has_port_env_var(self, service):
        assert service in SERVICE_PORT_ENV_VARS

    def test_raises_with_context_on_non_integer_port(self, monkeypatch):
        env_var = SERVICE_PORT_ENV_VARS["rcsb_downloader"]
        monkeypatch.setenv(env_var, "not_a_port")
        with pytest.raises(ValueError, match="RCSB_DOWNLOADER_PORT"):
            get_service_port("rcsb_downloader")


class TestGetCacheDir:
    def test_returns_default_when_env_unset(self, monkeypatch):
        monkeypatch.delenv("CACHE_DIR", raising=False)
        assert get_cache_dir() == CACHE_DIR_DEFAULT

    def test_respects_env_override(self, monkeypatch):
        monkeypatch.setenv("CACHE_DIR", "/tmp/my_cache")
        assert get_cache_dir() == "/tmp/my_cache"

    def test_default_is_relative_path(self):
        assert not CACHE_DIR_DEFAULT.startswith("/")


class TestMaxCoDockLigands:
    def test_the_server_settings_carry_the_checked_cap(self):
        settings = config.load_server_settings({"MAX_CO_DOCK_LIGANDS": "6"})
        assert settings.co_dock_ligands == 6

    def test_the_server_settings_default_the_cap(self):
        assert config.load_server_settings({}).co_dock_ligands == config.MAX_CO_DOCK_LIGANDS_DEFAULT

    def test_a_bad_cap_in_the_environment_is_refused_when_read(self, monkeypatch):
        monkeypatch.setenv("MAX_CO_DOCK_LIGANDS", "99")
        with pytest.raises(config.ConfigError, match="MAX_CO_DOCK_LIGANDS"):
            config.get_max_co_dock_ligands()


class TestSharedSecret:
    @pytest.mark.parametrize("environ", [{}, {"MCP_SHARED_SECRET": ""}], ids=["unset", "empty"])
    def test_a_missing_secret_says_the_installer_writes_one(self, environ):
        with pytest.raises(config.ConfigError) as caught:
            config.load_shared_secret(environ)

        assert str(caught.value) == "MCP_SHARED_SECRET: not set; the installer writes one into .env"

    def test_a_short_secret_is_refused_without_showing_it(self):
        with pytest.raises(config.ConfigError) as caught:
            config.load_shared_secret({"MCP_SHARED_SECRET": "short-secret"})

        assert str(caught.value) == "MCP_SHARED_SECRET: shorter than 32 characters"
        assert caught.value.value is None


class TestConfigError:
    def test_it_keeps_the_variable_the_value_and_the_reason(self):
        error = config.ConfigError("MCP_SERVER_THREADS", "x", "not an integer")

        assert (error.variable, error.value, error.reason) == ("MCP_SERVER_THREADS", "x", "not an integer")
        assert str(error) == "MCP_SERVER_THREADS='x': not an integer"

    def test_a_secret_value_is_neither_kept_nor_shown(self):
        error = config.ConfigError("MCP_SHARED_SECRET", "hunter2", "too short", secret=True)

        assert error.value is None
        assert str(error) == "MCP_SHARED_SECRET: too short"


class TestServerSettings:
    def test_the_thread_counts_come_from_the_environment(self):
        settings = config.load_server_settings({"MCP_SERVER_THREADS": "3", "MCP_HEALTH_RESERVE_THREADS": "2"})

        assert (settings.tool_threads, settings.health_reserve_threads) == (3, 2)

    @pytest.mark.parametrize("variable, value", [
        ("RCSB_DOWNLOADER_PORT", "70000"), ("MCP_SERVER_THREADS", "257"), ("MCP_HEALTH_RESERVE_THREADS", "65"),
    ])
    def test_a_value_above_its_bound_is_refused_with_the_value_and_the_bounds(self, variable, value):
        with pytest.raises(config.ConfigError) as caught:
            config.load_server_settings({variable: value})

        assert (caught.value.variable, caught.value.value) == (variable, value)
        assert caught.value.reason.startswith("outside ")

    def test_the_upper_bound_itself_is_allowed(self):
        assert config.load_server_settings({"MCP_SERVER_THREADS": "256"}).tool_threads == 256

    def test_a_value_that_is_not_an_integer_is_refused_with_the_expected_range(self):
        with pytest.raises(config.ConfigError) as caught:
            config.load_server_settings({"MCP_SERVER_THREADS": "many"})

        assert (caught.value.value, caught.value.reason) == ("many", "not an integer (expected 1-256)")


# ---------------------------------------------------------------------------
# host_allowed: the Host header against an allowed set (port and case ignored)
# ---------------------------------------------------------------------------

import pytest as _pytest  # noqa: E402


@_pytest.mark.parametrize("header", ["localhost", "localhost:8001", "LocalHost:3000", "[::1]", "[::1]:8004",
                                     "rcsb-downloader:8001", " localhost "])
def test_an_allowed_host_in_any_form_is_allowed(header):
    from common.config import host_allowed

    assert host_allowed(header, frozenset({"localhost", "::1", "rcsb-downloader"}))


@_pytest.mark.parametrize("header", [None, "", ":8001", "evil.test", "localhost.evil.test", "localhost:80:80",
                                     "[::1", "::1", "[::1]x"])
def test_a_missing_malformed_or_foreign_host_is_refused(header):
    from common.config import host_allowed

    assert not host_allowed(header, frozenset({"localhost", "::1"}))


@pytest.mark.parametrize("service, name", [("rcsb_downloader", "rcsb-downloader"),
                                           ("ligand_preparer", "ligand-preparer"),
                                           ("protein_preparer", "protein-preparer"),
                                           ("moldina_runner", "moldina-runner")])
def test_server_settings_allow_the_named_services_compose_name_only(service, name):
    from common.config import SERVICE_HOST_NAMES, load_server_settings

    allowed = load_server_settings({}, service=service).allowed_hosts

    assert name in allowed
    assert not (set(SERVICE_HOST_NAMES.values()) - {name}) & allowed


def test_load_allowed_hosts_reads_the_process_environment_by_default(monkeypatch):
    from common.config import load_allowed_hosts

    monkeypatch.setenv("DOCKING_ALLOWED_HOSTS", "from-env.example")

    assert "from-env.example" in load_allowed_hosts(None)


def test_load_allowed_hosts_lower_cases_strips_and_drops_empty_items():
    from common.config import DEFAULT_ALLOWED_HOSTS, load_allowed_hosts

    allowed = load_allowed_hosts(None, {"DOCKING_ALLOWED_HOSTS": " A.Example ,, b.example ,"})

    assert allowed == frozenset({*DEFAULT_ALLOWED_HOSTS, "a.example", "b.example"})


def test_server_settings_take_the_allowed_hosts_from_the_given_environment(monkeypatch):
    from common.config import load_server_settings

    monkeypatch.delenv("DOCKING_ALLOWED_HOSTS", raising=False)

    assert "given.example" in load_server_settings({"DOCKING_ALLOWED_HOSTS": "given.example"}).allowed_hosts


def test_a_missing_host_header_is_refused_whatever_the_set_holds():
    from common.config import host_allowed

    assert host_allowed(None, frozenset({"xxxx", ""})) is False


@pytest.mark.parametrize("value", ["*", "*.example.org", "gui.example,*"])
def test_a_wildcard_in_the_allowed_hosts_is_a_config_error(value):
    from common.config import ConfigError, load_allowed_hosts

    with pytest.raises(ConfigError, match="DOCKING_ALLOWED_HOSTS.*wildcard"):
        load_allowed_hosts(None, {"DOCKING_ALLOWED_HOSTS": value})


def test_a_bracketed_ipv6_name_is_allowed_as_its_address():
    from common.config import host_allowed, load_allowed_hosts

    allowed = load_allowed_hosts("rcsb_downloader", {"DOCKING_ALLOWED_HOSTS": "[FD00::5]"})

    assert "fd00::5" in allowed
    assert host_allowed("[fd00::5]:8001", allowed) is True


def test_the_gui_patterns_list_each_ipv6_name_bracketed_as_starlette_compares_it():
    from common.config import gui_host_patterns

    assert gui_host_patterns(frozenset({"localhost", "::1", "fd00::5"})) == [
        "::1", "[::1]", "[fd00::5]", "fd00::5", "localhost"]


def test_without_the_variable_only_the_defaults_are_allowed():
    from common.config import DEFAULT_ALLOWED_HOSTS, load_allowed_hosts

    assert load_allowed_hosts(None, {}) == frozenset(DEFAULT_ALLOWED_HOSTS)


# ---------------------------------------------------------------------------
# MCP_PATH_ROOTS
# ---------------------------------------------------------------------------

def test_an_empty_path_roots_variable_means_the_defaults():
    settings = config.load_server_settings({"MCP_PATH_ROOTS": " "})

    assert settings.path_roots == config.DEFAULT_PATH_ROOTS


def test_path_roots_drop_empty_items_and_strip_spaces(tmp_path):
    first, second = str(tmp_path / "a"), str(tmp_path / "b")
    import os

    raw = f" {first} {os.pathsep}{os.pathsep}{second}"
    assert config.load_server_settings({"MCP_PATH_ROOTS": raw}).path_roots == (first, second)


def test_a_relative_path_root_stops_the_service_naming_the_variable():
    with pytest.raises(config.ConfigError) as caught:
        config.load_server_settings({"MCP_PATH_ROOTS": "relative/root"})

    assert caught.value.variable == "MCP_PATH_ROOTS"
    assert "absolute" in caught.value.reason


@pytest.mark.parametrize("raw", ["0", "1023", "1073741825"])
def test_a_body_limit_outside_its_bounds_stops_the_service(raw):
    with pytest.raises(config.ConfigError) as caught:
        config.load_server_settings({"MCP_MAX_REQUEST_BODY_BYTES": raw})

    assert caught.value.variable == "MCP_MAX_REQUEST_BODY_BYTES"


@pytest.mark.parametrize("raw, expected", [("1024", 1024), ("1073741824", 1073741824)])
def test_a_body_limit_at_its_bounds_is_taken(raw, expected):
    assert config.load_server_settings({"MCP_MAX_REQUEST_BODY_BYTES": raw}).max_request_body_bytes == expected


def test_a_relative_path_root_keeps_the_raw_value():
    with pytest.raises(config.ConfigError) as caught:
        config.load_server_settings({"MCP_PATH_ROOTS": "relative/root"})

    assert caught.value.value == "relative/root"


def test_the_ligand_folder_roots_read_only_the_given_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("DOCKING_LIGAND_FOLDER_ROOTS", str(tmp_path / "from_os"))
    first, second = tmp_path / "a", tmp_path / "b"

    assert config.load_ligand_folder_roots(tmp_path / "out", {}) == (tmp_path / "out",)
    assert config.load_ligand_folder_roots(
        tmp_path / "out", {"DOCKING_LIGAND_FOLDER_ROOTS": f" {first} ,, {second} "}
    ) == (tmp_path / "out", first, second)


def test_a_service_without_settings_variables_uses_the_defaults():
    settings = config.load_server_settings({})

    assert settings.max_request_body_bytes == 8 * 1024 * 1024
