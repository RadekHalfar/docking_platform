"""Builder tests for the tool-call port's helpers and its in-memory fake, beyond the Stage 13 contract
suite: the messages and defaults the suite leaves out."""
from __future__ import annotations

import pytest

from common.tool_fake import FakeToolServices
from common.tool_port import ToolCall, ToolRefusedError, ToolReplyError, check_service


def test_an_unknown_service_is_named_with_the_four_known_ones():
    with pytest.raises(ValueError) as caught:
        check_service("docker")

    assert str(caught.value) == ("unknown Tool service 'docker'; expected one of rcsb_downloader, "
                                 "ligand_preparer, protein_preparer, moldina_runner")


def test_a_recorded_call_keeps_its_nested_arguments_as_they_were_sent():
    arguments = {"ligands": [{"id": "AIN"}]}

    call = ToolCall.of("ligand_preparer", "prepare_ligands", arguments, 300)
    arguments["ligands"][0]["id"] = "changed"

    assert call.arguments == {"ligands": [{"id": "AIN"}]}


def test_the_fake_records_the_default_timeout_of_300s():
    tools = FakeToolServices({"search_ligands": lambda _a: {}})

    tools.call("rcsb_downloader", "search_ligands", {})

    assert tools.calls[0].timeout == 300


def test_the_fake_refuses_a_tool_without_a_handler_as_a_server_would():
    with pytest.raises(ToolRefusedError) as caught:
        FakeToolServices().call("rcsb_downloader", "search_ligands", {})

    assert (caught.value.code, caught.value.message, caught.value.http_status) == (
        -32601, "Tool not found: search_ligands", 200)


def test_the_fake_names_the_type_of_a_reply_that_is_no_object():
    tools = FakeToolServices({"search_ligands": lambda _a: ["AIN"]})

    with pytest.raises(ToolReplyError) as caught:
        tools.call("rcsb_downloader", "search_ligands", {})

    assert str(caught.value) == "search_ligands on rcsb_downloader answered with no object (a list)"


def test_the_fake_reports_every_service_healthy_by_default():
    assert FakeToolServices().healthy() == {"rcsb_downloader": True, "ligand_preparer": True,
                                            "protein_preparer": True, "moldina_runner": True}


def test_a_handler_that_changes_a_nested_value_does_not_change_the_recorded_call():
    """The port records the arguments as they were at call time, so a handler reaching into a
    nested list cannot rewrite what the test asserts the caller sent."""
    def handler(arguments):
        arguments["ligand_paths"].append("/injected.pdbqt")
        return {"status": "ok"}

    tools = FakeToolServices({"prepare_ligands": handler})
    tools.call("ligand_preparer", "prepare_ligands", {"ligand_paths": ["/a.pdbqt"]})

    assert tools.calls[0].arguments["ligand_paths"] == ["/a.pdbqt"]
