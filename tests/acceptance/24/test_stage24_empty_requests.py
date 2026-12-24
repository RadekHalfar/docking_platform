"""Stage 24, EC3: one rule for a request with nothing in it, in all four services — a refusal
that names what is missing (R11-3 with R11-5; `.scratch/r11-findings/issues/03`,
`.scratch/stage12b-findings/issues/01`).

Host tier, through each real server around its stand-ins (`harness.stubbed_tool_server`), plus
the real runner around the stand-in binary for the dock that fails for every ligand.

    python3 -m pytest tests/acceptance/24/test_stage24_empty_requests.py -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage24_support import call, files_under, ligand_file, names_input, post, request_entries

from tests import harness

pytestmark = pytest.mark.acceptance

#: (service, tool, the argument left empty, the rest of the call) — EC3's four Tools.
EMPTY_CALLS = {
    "prepare_ligands": ("ligand_preparer", "prepare_ligands", "ligand_paths", {"ligand_paths": []}),
    "prepare_proteins": ("protein_preparer", "prepare_proteins", "protein_paths", {"protein_paths": []}),
    "convert_docked_poses": ("ligand_preparer", "convert_docked_poses", "pose_results", {"pose_results": []}),
    "download_structures": ("rcsb_downloader", "download_structures", "ligand_ids",
                            {"ligand_ids": [], "protein_id": None}),
}


def _client(tmp_path, service):
    return harness.stubbed_tool_server(service, tmp_path / service).app.test_client()


def _arguments(tmp_path, service, tool, rest):
    out = tmp_path / service / "job" / tool
    key = "save_dir" if tool == "download_structures" else "output_dir"
    return {**rest, key: str(out)}, out


@pytest.mark.parametrize("case", list(EMPTY_CALLS), ids=list(EMPTY_CALLS))
def test_a_request_with_nothing_in_it_is_failed_with_one_entry_naming_what_is_missing(tmp_path, case):
    """EC3: each of the four "answer `status: "failed"`" and "Each carries one entry naming the
    missing input, shaped as `prepare_ligands` does today (`tool: "request"`)"."""
    service, tool, argument, rest = EMPTY_CALLS[case]
    arguments, _out = _arguments(tmp_path, service, tool, rest)

    status, body = post(_client(tmp_path, service), call(tool, arguments))

    assert status == 200 and "error" not in body, body
    result = body["result"]
    assert result["status"] == "failed", result
    [entry] = request_entries(result)
    assert names_input(entry.get("error", ""), argument), entry


@pytest.mark.parametrize("case", list(EMPTY_CALLS), ids=list(EMPTY_CALLS))
def test_an_empty_request_reports_exactly_one_reason(tmp_path, case):
    """EC3: "one entry" — a `failed` that names nothing (the downloader today) and a pile of
    entries are both out."""
    service, tool, _argument, rest = EMPTY_CALLS[case]
    arguments, _out = _arguments(tmp_path, service, tool, rest)

    result = post(_client(tmp_path, service), call(tool, arguments))[1]["result"]

    entries = [entry for value in result.values() if isinstance(value, list)
               for entry in value if isinstance(entry, dict)]
    assert len(entries) == 1, entries
    assert entries[0].get("tool") == "request", entries


def test_an_empty_download_writes_no_metadata_file(tmp_path):
    """EC3: "The downloader writes no `ligands_download_meta.json`" (today it writes one beside
    a `failed` that names nothing)."""
    arguments, out = _arguments(tmp_path, "rcsb_downloader", "download_structures",
                               EMPTY_CALLS["download_structures"][3])

    body = post(_client(tmp_path, "rcsb_downloader"), call("download_structures", arguments))[1]

    assert body["result"]["status"] == "failed", body
    assert [name for name in files_under(out) if name.endswith("_meta.json")] == []


def test_a_download_of_blank_ligand_tokens_only_is_the_same_refusal(tmp_path):
    """EC3's "nothing to download": a list of blank tokens leaves nothing to fetch, so it is
    the same named refusal and not an empty success."""
    arguments, out = _arguments(tmp_path, "rcsb_downloader", "download_structures",
                               {"ligand_ids": ["  ", ""], "protein_id": None})

    body = post(_client(tmp_path, "rcsb_downloader"), call("download_structures", arguments))[1]

    assert body["result"]["status"] == "failed", body
    assert len(request_entries(body["result"])) == 1
    assert [name for name in files_under(out) if name.endswith("_meta.json")] == []


@pytest.mark.parametrize("case", ["prepare_ligands", "prepare_proteins"])
def test_an_empty_preparer_call_still_creates_its_output_dir(tmp_path, case):
    """Stage 13's frozen Docker check (`test_an_unauthenticated_tool_call_runs_nothing`) reads
    an empty `prepare_ligands` call by the folder it leaves behind, so the named refusal keeps
    creating `output_dir`."""
    service, tool, _argument, rest = EMPTY_CALLS[case]
    arguments, out = _arguments(tmp_path, service, tool, rest)

    post(_client(tmp_path, service), call(tool, arguments))

    assert out.is_dir(), f"{tool} no longer creates output_dir"


# ---------------------------------------------------------------------------
# EC3: the dock
# ---------------------------------------------------------------------------

def test_a_dock_with_no_ligands_is_refused_and_starts_no_process(tmp_path):
    """EC3: "`run_docking` with `ligand_paths: []` is refused with `-32000` and a message naming
    the empty `ligand_paths`, and starts no process." The dead `elif not ligand_paths` branch
    that reported `ok` is gone with it."""
    root = tmp_path / "moldina_runner"
    receptor = harness.receptor_with_atoms_at(root / "prepared" / "receptor.pdbqt",
                                              [(1.0, 2.0, 3.0)])
    out = root / "docking_results"

    status, body = post(_client(tmp_path, "moldina_runner"), call("run_docking", {
        "receptor_path": receptor.pdbqt, "ligand_paths": [], "output_dir": str(out),
        "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}))

    assert status == 200
    assert body["error"]["code"] == -32000, body
    assert names_input(body["error"]["message"], "ligand_paths"), body["error"]["message"]
    assert files_under(out) == []


def test_a_dock_whose_every_ligand_fails_keeps_its_message(tmp_path):
    """EC3: "A non-empty dock where every ligand fails keeps its message (`Moldina execution
    failed for all ligands: <id>: …`, Stage 16's frozen check)." Here the stand-in binary
    prints no Mode table, so the one ligand produces no poses."""
    from common.tool_errors import MCPToolError

    root = tmp_path / "runner"
    runner = harness.moldina_runner_printing(root, "")
    receptor = harness.receptor_with_atoms_at(root / "prepared" / "receptor.pdbqt",
                                              [(1.0, 2.0, 3.0)])

    with pytest.raises(MCPToolError) as raised:
        runner.run_moldina_docking(
            receptor_path=receptor.pdbqt,
            ligand_paths=[str(ligand_file(root / "prepared"))],
            output_dir=str(root / "docking_results"),
            center=(1.0, 2.0, 3.0), box_size=(20.0, 20.0, 20.0),
        )

    message = str(raised.value)
    assert message.startswith("Moldina execution failed for all ligands: LIG: "), message


def test_one_rule_shows_in_every_services_wording(tmp_path):
    """EC3: "one rule for an empty request in all four services" — every refusal carries the
    same `tool: "request"` entry shape and a reason, so a caller reads them the same way."""
    shapes = {}
    for case, (service, tool, _argument, rest) in EMPTY_CALLS.items():
        arguments, _out = _arguments(tmp_path, service, tool, rest)
        result = post(_client(tmp_path, service), call(tool, arguments))[1]["result"]
        [entry] = request_entries(result)
        shapes[case] = (result["status"], entry["tool"], bool((entry.get("error") or "").strip()))

    assert set(shapes.values()) == {("failed", "request", True)}, shapes
