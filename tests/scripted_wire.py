"""The scripted HTTP transport of the tool-call port's contract suite
(`tests/contract/13/tool_wire.py`), for builder tests: `Wire(monkeypatch)` answers `requests`
without a socket. Loaded from that file so both use one transport."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_PATH = Path(__file__).resolve().parent / "contract" / "13" / "tool_wire.py"
_spec = importlib.util.spec_from_file_location("tool_wire", _PATH)
_module = sys.modules.get("tool_wire") or importlib.util.module_from_spec(_spec)
if "tool_wire" not in sys.modules:
    sys.modules["tool_wire"] = _module
    _spec.loader.exec_module(_module)

Wire = _module.Wire
Sent = _module.Sent
answer = _module.answer
rpc_error = _module.rpc_error
rpc_result = _module.rpc_result
read_timeout = _module.read_timeout
