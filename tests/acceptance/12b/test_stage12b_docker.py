"""Stage 12b over the wire: `co_dock` survives the JSON-RPC envelope and EC4's cap refusal
arrives as `-32000` from a real `moldina-runner` container.

Opt-in Docker tier (a throwaway stack, never the owner's):

    DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/acceptance/12b/test_stage12b_docker.py \
      -m docker -p no:cacheprovider

The dock itself is the `image` tier (`test_stage12b_real_dock.py`): what this file checks is
the request field, the tool schema and the refusal, none of which need a prepared ligand.
The calls go out through `harness.stack_call` (the raw JSON-RPC reply, errors returned) and the
raw `tools/list` request carries `harness.stack_headers` (the stack's secret once Stage 13 lands).
"""

from __future__ import annotations

import json
import urllib.request

import pytest

from tests import harness

pytestmark = [pytest.mark.docker, pytest.mark.acceptance]

# Every path of one call lies in that call's own work folder under the shared output root
# (none of the files need to exist): a path outside one work folder is refused as -32602 before
# the handler runs, and these checks are about the refusals the handler makes.
CAP_JOB = "/app/orchestrator_output/job_co_dock"
REPEAT_JOB = "/app/orchestrator_output/job_co_dock_2"
FIVE = [f"{CAP_JOB}/prepared/L{index}.pdbqt" for index in range(5)]
BOX = {"center": [1.0, 2.0, 3.0], "box_size": [24.0, 24.0, 24.0]}


def _call(stack, arguments: dict) -> dict:
    """The raw JSON-RPC answer to one `run_docking` call to the stack's `moldina-runner`."""
    return harness.stack_call(stack, "moldina_runner", "run_docking", arguments, timeout=120)


def _tools_list(stack) -> dict:
    payload = json.dumps({"jsonrpc": "2.0", "id": "1", "method": "tools/list", "params": {}}).encode()
    request = urllib.request.Request(
        f"{stack.url('moldina-runner')}/mcp", data=payload,
        headers={"Content-Type": "application/json", **harness.stack_headers(stack)},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def test_the_tool_schema_in_a_running_service_offers_co_dock(throwaway_stack):
    """EC10 over the wire: a caller reading `tools/list` finds the new field."""
    listed = _tools_list(throwaway_stack)

    text = json.dumps(listed)
    assert "co_dock" in text, text[:2000]


def test_the_cap_refusal_crosses_the_envelope_as_32000(throwaway_stack):
    """EC4: "refused as `-32000` before any file is written, naming the count and the limit"."""
    answer = _call(
        throwaway_stack,
        {"receptor_path": f"{CAP_JOB}/prepared/receptor.pdbqt", "ligand_paths": FIVE,
         "output_dir": f"{CAP_JOB}/docking_results",
         "co_dock": True, **BOX},
    )

    error = answer.get("error")
    assert error, f"the call was not refused: {answer}"
    assert error["code"] == -32000
    assert "5" in error["message"] and "4" in error["message"]
    assert "MAX_CO_DOCK_LIGANDS" in error["message"]


def test_a_repeated_path_is_refused_without_co_dock_and_accepted_with_it(throwaway_stack):
    """EC2 over the wire: the two answers differ only in `co_dock`. Neither call can dock
    (the paths do not exist), so each is refused -- but for different reasons, and the
    repeated-stem refusal must be the one that happens only without `co_dock`."""
    repeated = [f"{REPEAT_JOB}/prepared/ATP.pdbqt", f"{REPEAT_JOB}/prepared/ATP.pdbqt"]
    request = {"receptor_path": f"{REPEAT_JOB}/prepared/receptor.pdbqt", "ligand_paths": repeated,
               "output_dir": f"{REPEAT_JOB}/docking_results", **BOX}

    without = _call(throwaway_stack, dict(request))
    with_it = _call(throwaway_stack, {**request, "co_dock": True})

    first = without.get("error", {}).get("message", "")
    second = with_it.get("error", {}).get("message", "")
    assert "duplicate ligand stem" in first.lower(), first
    assert "duplicate ligand stem" not in second.lower(), second
