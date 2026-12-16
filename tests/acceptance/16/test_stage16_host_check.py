"""Stage 16, EC4 (services' half): a request whose `Host` is not in the service's allowed set is
refused with HTTP 400 and JSON-RPC -32600 (`Host not allowed`), on `/mcp` and `/health`, before
the shared-secret check and without running anything; a missing `Host` likewise.

Host tier: every request goes through the WSGI app of a server the harness builds
(`harness.tool_server(..., allowed_hosts=...)`, `harness.probe_server`); no socket. The GUI's half
is `test_stage16_gui.py` (GUI tier); the stack's half `test_stage16_docker.py`.

    python3 -m pytest tests/acceptance/16/test_stage16_host_check.py -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage16_support import (
    ALLOWED_HOSTS_ENV,
    DEFAULT_HOSTS,
    LISTING,
    MISSING,
    SERVICE_NAMES,
    SERVICES,
    send,
    tool_call,
)

from tests import harness

pytestmark = pytest.mark.acceptance

EXTRA = "docking.example"


def _config():
    import common.config

    return common.config


def _server(service, tmp_path, environ=None):
    allowed = _config().load_allowed_hosts(service, {} if environ is None else environ)
    return harness.tool_server(service, tmp_path, allowed_hosts=allowed)


def _refused(reply) -> None:
    assert reply.status == 400, (reply.status, reply.text)
    body = reply.json()
    assert body["error"]["code"] == -32600, body
    assert "Host not allowed" in body["error"]["message"], body
    assert "Traceback" not in reply.text


# ---------------------------------------------------------------------------
# The allowed set (common/config.py)
# ---------------------------------------------------------------------------

def test_the_default_allowed_hosts_are_the_three_loopback_names():
    """Public interface: `DEFAULT_ALLOWED_HOSTS = ("localhost", "127.0.0.1", "::1")`."""
    assert tuple(_config().DEFAULT_ALLOWED_HOSTS) == ("localhost", "127.0.0.1", "::1")


def test_each_service_has_its_compose_name():
    """Public interface: `SERVICE_HOST_NAMES` (service name -> compose name), EC4's four names."""
    assert dict(_config().SERVICE_HOST_NAMES) == {name: compose for name, (compose, _) in SERVICES.items()}


@pytest.mark.parametrize("service", SERVICE_NAMES)
def test_a_services_allowed_set_is_loopback_plus_its_compose_name(service):
    """EC4: "The allowed set is `localhost`, `127.0.0.1`, `::1`, the service's compose name"."""
    allowed = _config().load_allowed_hosts(service, {})

    assert isinstance(allowed, frozenset)
    assert allowed == DEFAULT_HOSTS | {SERVICES[service][0]}


@pytest.mark.parametrize("service", SERVICE_NAMES)
def test_docking_allowed_hosts_adds_comma_separated_names(service):
    """EC4: "… and the comma-separated names in `DOCKING_ALLOWED_HOSTS`"."""
    allowed = _config().load_allowed_hosts(service, {ALLOWED_HOSTS_ENV: "a.example,b.example"})

    assert allowed == DEFAULT_HOSTS | {SERVICES[service][0], "a.example", "b.example"}


def test_the_guis_allowed_set_has_no_service_name():
    """EC4: NiceGUI allows "`localhost`, `127.0.0.1`, `::1` and `DOCKING_ALLOWED_HOSTS`" (`None` = the GUI)."""
    config = _config()

    assert config.load_allowed_hosts(None, {}) == DEFAULT_HOSTS
    assert config.load_allowed_hosts(None, {ALLOWED_HOSTS_ENV: "gui.example"}) == DEFAULT_HOSTS | {"gui.example"}


@pytest.mark.parametrize("value", ["", ",", "a.example,", " , a.example"], ids=["empty", "comma", "trailing", "blank-item"])
def test_an_empty_item_never_allows_an_empty_host(value):
    """Edge: an empty name in `DOCKING_ALLOWED_HOSTS` must not let a request without a Host in."""
    allowed = _config().load_allowed_hosts("rcsb_downloader", {ALLOWED_HOSTS_ENV: value})

    assert "" not in allowed and all(name.strip() for name in allowed), allowed


def test_the_allowed_set_defaults_to_the_process_environment(monkeypatch):
    monkeypatch.setenv(ALLOWED_HOSTS_ENV, "env.example")

    assert "env.example" in _config().load_allowed_hosts("moldina_runner")
    assert "env.example" in _config().load_allowed_hosts(None)


# ---------------------------------------------------------------------------
# The refusal, per service
# ---------------------------------------------------------------------------

FOREIGN = ["evil.test", "evil.test:8001", "localhost.evil.test", "127.0.0.1.nip.io", "", MISSING]
FOREIGN_IDS = ["foreign", "foreign-with-port", "suffix", "rebound-ip-name", "empty", "missing"]


@pytest.mark.parametrize("host", FOREIGN, ids=FOREIGN_IDS)
@pytest.mark.parametrize("service", SERVICE_NAMES)
def test_a_foreign_or_missing_host_is_400_and_32600_on_mcp(tmp_path, service, host):
    """EC4 on `/mcp`, with a valid secret."""
    app = _server(service, tmp_path).app

    _refused(send(app, "POST", "/mcp", host=host, body=LISTING))


@pytest.mark.parametrize("host", FOREIGN, ids=FOREIGN_IDS)
@pytest.mark.parametrize("service", SERVICE_NAMES)
def test_a_foreign_or_missing_host_is_400_and_32600_on_health(tmp_path, service, host):
    """EC4 on `/health`."""
    app = _server(service, tmp_path).app

    _refused(send(app, "GET", "/health", host=host, auth=False))


@pytest.mark.parametrize("service", SERVICE_NAMES)
def test_another_services_compose_name_is_foreign(tmp_path, service):
    """EC4: each service allows *its own* compose name, not its neighbours'."""
    app = _server(service, tmp_path).app
    others = [compose for name, (compose, _) in SERVICES.items() if name != service]

    for other in others:
        _refused(send(app, "GET", "/health", host=other, auth=False))


@pytest.mark.parametrize("service", SERVICE_NAMES)
def test_the_host_check_comes_before_the_secret_check(tmp_path, service):
    """EC4: "… before the shared-secret check": a foreign Host without the secret is 400, not 401."""
    app = _server(service, tmp_path).app

    _refused(send(app, "POST", "/mcp", host="evil.test", body=LISTING, auth=False))
    assert send(app, "POST", "/mcp", host="localhost", body=LISTING, auth=False).status == 401


def test_a_refused_request_runs_nothing(tmp_path):
    """EC4: "… without running anything": a Tool call with the secret from a foreign Host."""
    from common.mcp_base import MCPTool

    ran = []
    server = harness.probe_server([MCPTool("record", "Records its call", [], lambda: ran.append(1) or {})],
                                  allowed_hosts=_config().load_allowed_hosts(None, {}))

    _refused(send(server.app, "POST", "/mcp", host="evil.test", body=tool_call("record", {})))
    assert ran == []

    ok = send(server.app, "POST", "/mcp", host="localhost", body=tool_call("record", {}))
    assert ok.status == 200 and ok.json().get("result") == {}, ok.text
    assert ran == [1]


def _allowed_hosts_for(service):
    compose, port = SERVICES[service]
    return [
        "localhost", f"localhost:{port}", f"LOCALHOST:{port}", "127.0.0.1", f"127.0.0.1:{port}",
        "[::1]", f"[::1]:{port}", compose, f"{compose}:{port}", compose.upper(), EXTRA, f"{EXTRA}:{port}",
    ]


@pytest.mark.parametrize("service", SERVICE_NAMES)
def test_every_allowed_form_of_host_is_answered(tmp_path, service):
    """EC4: "(port ignored, case ignored)"; IPv6 loopback arrives bracketed (`[::1]:8001`)."""
    app = _server(service, tmp_path, {"DOCKING_ALLOWED_HOSTS": EXTRA}).app

    for host in _allowed_hosts_for(service):
        health = send(app, "GET", "/health", host=host, auth=False)
        assert health.status == 200, (host, health.text)
        assert health.json() == {"status": "ok", "service": service}, (host, health.text)
        listing = send(app, "POST", "/mcp", host=host, body=LISTING)
        assert listing.status == 200 and "result" in listing.json(), (host, listing.text)


def test_a_server_built_with_default_settings_still_refuses_a_foreign_host():
    """EC4 / design "the Host check runs first, on every route": no server is left open by
    default settings, and the loopback name every client and healthcheck uses is answered."""
    app = harness.probe_server([]).app

    _refused(send(app, "GET", "/health", host="evil.test", auth=False))
    assert send(app, "GET", "/health", host="localhost:8001", auth=False).status == 200


def test_server_settings_carry_the_allowed_hosts():
    """Public interface: `ServerSettings` gains `allowed_hosts: frozenset[str]`."""
    config = _config()
    allowed = config.load_allowed_hosts("ligand_preparer", {})

    assert config.ServerSettings(allowed_hosts=allowed).allowed_hosts == allowed
