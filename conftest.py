# Playbook spec gate: skips spec tests of stages that have not started (.playbook/spec_gate.py).
# If your project already has a root conftest.py, copy these lines into it.
import importlib.util
from pathlib import Path


def _load_spec_gate():
    path = Path(__file__).parent / ".playbook" / "spec_gate.py"
    spec = importlib.util.spec_from_file_location("playbook_spec_gate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pytest_configure(config):
    config.pluginmanager.register(_load_spec_gate(), "playbook_spec_gate")
