"""Each service server serves through the collaborator it is given (its downloader, preparer or
runner), so a test can build the real server and handlers around a stand-in."""

from __future__ import annotations

import json

import pytest

from common.config import ServerSettings
from services.ligand_preparer.server import LigandPreparerServer
from services.moldina_runner.server import MoldinaRunnerServer
from services.protein_preparer.server import ProteinPreparerServer
from services.rcsb_downloader.server import RCSBDownloaderServer

SECRET = "collaborator-test-secret-" + "0" * 16


class Answering:
    """Answers any method call with `{"method": <name>, "kwargs": ...}`."""

    def __getattr__(self, name):
        return lambda **kwargs: {"method": name, "kwargs": sorted(kwargs)}


def _call(server, tool, arguments):
    server.setup_tools()
    reply = server.app.test_client().post(
        "/mcp", data=json.dumps({"jsonrpc": "2.0", "id": "c", "method": "tool_call",
                                 "params": {"name": tool, "arguments": arguments}}),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {SECRET}"})
    return reply.get_json()["result"]


@pytest.mark.parametrize("server_class, keyword, tool, arguments, method", [
    (RCSBDownloaderServer, "downloader", "download_structures", {"protein_id": "1ABC"}, "download_structures"),
    (RCSBDownloaderServer, "downloader", "search_ligands", {"name": "x"}, None),
    (LigandPreparerServer, "preparer", "prepare_ligands", {"ligand_paths": []}, "prepare_ligands"),
    (ProteinPreparerServer, "preparer", "prepare_proteins", {"protein_paths": [], "output_dir": "o"},
     "prepare_proteins"),
    (MoldinaRunnerServer, "runner", "run_docking",
     {"receptor_path": "r", "ligand_paths": [], "output_dir": "o", "center": [0, 0, 0],
      "box_size": [1, 1, 1]}, "run_moldina_docking"),
])
def test_a_given_collaborator_serves_the_tool(tmp_path, server_class, keyword, tool, arguments, method):
    server = server_class(port=0, host="127.0.0.1", cache_dir=str(tmp_path), settings=ServerSettings(),
                          shared_secret=SECRET, **{keyword: Answering()})

    result = _call(server, tool, arguments)

    if method is None:
        assert result["candidates"]["method"] == "search_ligands"
    else:
        assert result["method"] == method
