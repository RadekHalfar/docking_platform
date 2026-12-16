"""Shared pieces of Stage 16's acceptance checks (not a test module).

`send(app, ...)` puts one request through a service's WSGI app (`server.app` of a server the
harness builds) with exactly the `Host` header a test names, or with none: Flask's test client
always sends `Host: localhost`, so a missing header needs the WSGI environ built by hand.
Werkzeug still sets `SERVER_NAME=localhost` there, which is what a check that reads the header
itself, rather than Werkzeug's fallback, must not be fooled by.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

from tests import harness

REPO = Path(__file__).resolve().parents[3]

#: Service name -> (compose name, container port).
SERVICES: Dict[str, tuple] = {
    "rcsb_downloader": ("rcsb-downloader", 8001),
    "ligand_preparer": ("ligand-preparer", 8002),
    "protein_preparer": ("protein-preparer", 8003),
    "moldina_runner": ("moldina-runner", 8004),
}
SERVICE_NAMES = tuple(SERVICES)
COMPOSE_NAMES = tuple(name for name, _ in SERVICES.values())

#: The loopback names every service and the GUI allow (EC4).
DEFAULT_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
ALLOWED_HOSTS_ENV = "DOCKING_ALLOWED_HOSTS"
SECRET_ENV = "MCP_SHARED_SECRET"
SETTINGS_FILE_ENV = "DOCKING_PLATFORM_SETTINGS_FILE"

#: A stored LLM key that is easy to find anywhere it leaks to; obviously not a real key.
STORED_KEY = "sk-stage16-stored-" + "q7" * 12
NEW_KEY = "sk-stage16-new-" + "z4" * 12

#: `Tool execution failed: internal error (ref <8 hex>)` (EC7).
INTERNAL_ERROR = re.compile(r"Tool execution failed: internal error \(ref ([0-9a-f]{8})\)")

MISSING = object()

LISTING = {"jsonrpc": "2.0", "id": "h16", "method": "tools/list"}


@dataclass
class Reply:
    status: int
    text: str

    def json(self) -> Any:
        return json.loads(self.text)


def send(app, method: str, path: str, *, host: Any = MISSING, body: Optional[Any] = None,
         auth: bool = True) -> Reply:
    """One request to *app* with `Host: <host>` (*host* `MISSING`: no Host header at all)."""
    from werkzeug.test import EnvironBuilder, run_wsgi_app

    headers = {"Content-Type": "application/json", **(harness.auth_headers() if auth else {})}
    data = None if body is None else (body if isinstance(body, str) else json.dumps(body))
    environ = EnvironBuilder(path=path, method=method, headers=headers, data=data).get_environ()
    if host is MISSING:
        environ.pop("HTTP_HOST", None)
    else:
        environ["HTTP_HOST"] = host
    app_iter, status, _headers = run_wsgi_app(app, environ, buffered=True)
    try:
        text = b"".join(app_iter).decode("utf-8", errors="replace")
    finally:
        close = getattr(app_iter, "close", None)
        if close is not None:
            close()
    return Reply(int(status.split()[0]), text)


def tool_call(name: str, arguments: Dict[str, Any], request_id: str = "c16") -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "method": "tool_call",
            "params": {"name": name, "arguments": arguments}}


# --- docker-compose.yml ------------------------------------------------------------------------

def compose_services(path: Path = REPO / "docker-compose.yml") -> Dict[str, dict]:
    """The services of a compose file, merge keys resolved."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))["services"]


def environment(service: dict) -> Dict[str, Optional[str]]:
    environment = service.get("environment") or {}
    if isinstance(environment, list):
        return dict(item.split("=", 1) if "=" in item else (item, None) for item in environment)
    return dict(environment)


@dataclass(frozen=True)
class Mount:
    source: str
    target: str
    read_only: bool


def mounts(service: dict) -> list:
    """A service's volumes, short (`src:dst[:ro]`) or long (`type: bind`) syntax."""
    found = []
    for entry in service.get("volumes") or []:
        if isinstance(entry, dict):
            found.append(Mount(str(entry.get("source", "")), str(entry.get("target", "")),
                               bool(entry.get("read_only", False))))
            continue
        parts = str(entry).split(":")
        source, target = parts[0], parts[1] if len(parts) > 1 else parts[0]
        options = parts[2].split(",") if len(parts) > 2 else []
        found.append(Mount(source, target, "ro" in options))
    return found


def is_host_path(source: str) -> bool:
    """A bind mount of a host path (as opposed to a named volume)."""
    return source.startswith((".", "/", "~")) or re.match(r"^[A-Za-z]:[\\/]", source) is not None


def host_path(source: str) -> Path:
    return (REPO / source).resolve()
