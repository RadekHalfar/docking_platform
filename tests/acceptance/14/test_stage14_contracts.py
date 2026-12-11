"""Stage 14, the contract files: EC1 (seven contracts, each with page, schema and examples, the
checker green, nothing earlier renamed), EC5 (the Job folder and the saved bundle, whole), EC8
(authentication is a major change) and EC9 (the docs agree).

Host tier, files only (plus the contract checker in a subprocess and one probe server through
Flask's test client for EC8).

    python3 -m pytest tests/acceptance/14/test_stage14_contracts.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time

import pytest
from stage14_support import (
    BUNDLE_FILES,
    CONTRACTS,
    EC5_JOB_FOLDER_DEFS,
    ENVELOPE_STATUS,
    FILE_CONTRACTS,
    FILES_BEFORE,
    HEADINGS_BEFORE,
    REPO,
    TEMPLATE_PLACEHOLDERS,
    TOOL_CONTRACTS,
    def_of,
    error_rows,
    examples,
    examples_of,
    header_table,
    headings,
    load,
    page,
    post,
    problems,
    read,
    schema,
    section_named,
    sections,
    tool_call,
)

from tests import harness

pytestmark = pytest.mark.acceptance


# ---------------------------------------------------------------------------
# EC1 — seven contracts
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", CONTRACTS)
def test_each_contract_page_names_producer_consumers_format_version_location_and_policy(name):
    """EC1: "`docs/contracts/` holds [the seven pages], each naming producer, consumers, format,
    version, location and compatibility policy, with no `_template.md` placeholder left"."""
    text = page(name)
    table = header_table(text)

    assert text.startswith("# Contract: "), text[:60]
    assert re.fullmatch(r"\d+\.\d+\.\d+", table.get("Version", "")), table.get("Version")
    assert table.get("Status", "").lower().startswith("active"), table.get("Status")
    for field in ("Producer (owner)", "Consumers", "Format"):
        assert table.get(field) and "<" not in table[field], (field, table.get(field))
    assert f"contracts/{name}/{name}.v1.schema.json" in table.get("Machine-readable definition", ""), table
    assert f"contracts/{name}/examples/" in table.get("Examples", ""), table
    policy = section_named(text, "Compatibility policy")
    assert policy and len(policy.split()) > 20, f"{name}: no compatibility policy section"
    for placeholder in TEMPLATE_PLACEHOLDERS:
        assert placeholder not in text, (name, placeholder)


@pytest.mark.parametrize("name", CONTRACTS)
def test_each_contract_has_a_v1_schema_whose_examples_validate_against_their_definition(name):
    """EC1: "Each has a machine-readable folder `contracts/<name>/` with `<name>.v1.schema.json`";
    the design: each example is `<def>.<case>.json` and is checked against that definition."""
    from jsonschema import Draft202012Validator

    whole = schema(name)
    Draft202012Validator.check_schema(whole)
    assert (REPO / "contracts" / name / f"{name}.v1.schema.json").is_file()
    found = examples(name)
    assert found, f"contracts/{name}/examples/ is empty"
    for path in found:
        assert def_of(path) in whole.get("$defs", {}), f"{path.name}: no $defs.{def_of(path)}"
        assert not problems(name, def_of(path), load(path)), (path.name, problems(name, def_of(path), load(path)))


@pytest.mark.parametrize("name", sorted(TOOL_CONTRACTS))
def test_each_tool_has_a_request_example_and_an_ok_reply_example(name):
    """EC1: "at least one request and one response … example under `examples/`" — for every
    Tool of the contract: `<tool>_request.<case>.json` and `<tool>.ok.json`."""
    for tool in TOOL_CONTRACTS[name]:
        assert examples_of(name, f"{tool}_request"), f"{name}: no request example for {tool}"
        assert (REPO / "contracts" / name / "examples" / f"{tool}.ok.json").is_file(), f"{name}: no {tool}.ok.json"


def test_the_envelope_has_request_and_response_examples_including_an_error():
    """EC1 for `mcp-envelope`: at least one request and one response example; a response
    example shows the authentication refusal (-32004) Stage 13 added."""
    requests = [load(p) for p in examples_of("mcp-envelope", "request")]
    responses = [load(p) for p in examples_of("mcp-envelope", "response")]

    assert any(r.get("method") == "tool_call" for r in requests), requests
    assert any("result" in r for r in responses), responses
    assert any((r.get("error") or {}).get("code") == -32004 for r in responses), responses


@pytest.mark.parametrize("name,definitions", [("job-folder", EC5_JOB_FOLDER_DEFS),
                                              ("saved-bundle", tuple(BUNDLE_FILES))])
def test_each_file_of_the_file_contracts_has_a_definition_and_an_example(name, definitions):
    """EC1 ("or, for the two file contracts, one file") and EC5: one schema definition per JSON
    file, each with at least one example file."""
    whole = schema(name)
    for definition in definitions:
        assert definition in whole.get("$defs", {}), f"{name}: no $defs.{definition}"
        assert examples_of(name, definition), f"{name}: no example for {definition}"


def test_the_contract_checker_passes_on_this_repository():
    """EC1: "`python3 tools/check_contracts.py` passes"."""
    proc = subprocess.run([sys.executable, str(REPO / "tools" / "check_contracts.py")], cwd=REPO,
                          capture_output=True, text=True, timeout=300, check=False)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    for name in CONTRACTS:
        assert (REPO / "contracts" / name).is_dir(), name


def test_the_checker_validates_an_example_against_the_definition_its_name_names(tmp_path):
    """The design: "`tools/check_contracts.py` learns that naming" — an example valid against
    the schema as a whole but not against the definition its name names is a failure."""
    folder = tmp_path / "contracts" / "probe"
    (folder / "examples").mkdir(parents=True)
    probe = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": {
            "alpha": {"type": "object", "required": ["a"], "properties": {"a": {"type": "integer"}}},
            "beta": {"type": "object", "required": ["b"], "properties": {"b": {"type": "string"}}},
        },
        "anyOf": [{"$ref": "#/$defs/alpha"}, {"$ref": "#/$defs/beta"}],
    }
    (folder / "probe.v1.schema.json").write_text(json.dumps(probe), encoding="utf-8")
    (folder / "examples" / "alpha.good.json").write_text(json.dumps({"a": 1}), encoding="utf-8")
    (folder / "examples" / "beta.good.json").write_text(json.dumps({"b": "x"}), encoding="utf-8")
    run = lambda: subprocess.run([sys.executable, str(REPO / "tools" / "check_contracts.py"), str(tmp_path)],  # noqa: E731
                                 cwd=REPO, capture_output=True, text=True, timeout=120, check=False)

    assert run().returncode == 0, run().stdout
    (folder / "examples" / "alpha.wrong.json").write_text(json.dumps({"b": "valid for beta only"}), encoding="utf-8")
    proc = run()
    assert proc.returncode == 1, proc.stdout
    assert "alpha.wrong.json" in proc.stdout, proc.stdout
    assert "beta.good.json" not in proc.stdout and "alpha.good.json" not in proc.stdout, proc.stdout


def test_earlier_pages_schemas_and_examples_keep_their_paths_names_and_sections():
    """EC1: "The existing pages, schemas and example files keep their paths and names; earlier
    sections change only additively" — every heading the five pages had stays, in order."""
    for path in FILES_BEFORE:
        assert (REPO / path).is_file(), path
    for name, before in HEADINGS_BEFORE.items():
        now = headings(page(name))
        positions = [now.index(heading) if heading in now else -1 for heading in before]
        assert -1 not in positions, (name, [h for h, p in zip(before, positions, strict=True) if p == -1])
        assert positions == sorted(positions), (name, "sections reordered")


def test_r2_48_the_note_and_multi_molecule_fields_are_declared():
    """Scope (R2-48): "`note` and the multi-molecule fields `ligand-preparer` emits are declared
    in its schema"."""
    from stage14_support import item_properties

    declared = item_properties("ligand-preparer", "prepare_ligands", "prepared_ligands")
    for field in ("note", "source_file", "molecule_index", "molecule_count", "sdf_title"):
        assert field in declared, field


def test_the_required_result_fields_of_earlier_stages_are_required():
    """Scope: "the required result fields earlier stages added (`preparation_version`,
    `charges`, `ph_applied`, the terminal progress state, the run record)"."""
    from stage14_support import resolve

    def required(name, definition):
        return set(resolve(name, schema(name)["$defs"][definition]).get("required", []))

    def entry_required(name, definition, field):
        whole = resolve(name, schema(name)["$defs"][definition])
        return set(resolve(name, resolve(name, whole["properties"][field]).get("items", {})).get("required", []))

    assert "preparation_version" in required("ligand-preparer", "prepare_ligands")
    assert {"charges", "ph_applied", "preparation_version"} <= entry_required("ligand-preparer", "prepare_ligands", "prepared_ligands")
    assert "preparation_version" in required("protein-preparer", "prepare_proteins")
    assert {"charges", "ph_applied", "preparation_version"} <= entry_required("protein-preparer", "prepare_proteins", "prepared_proteins")
    assert {"status", "run_id"} <= required("moldina-runner", "run_docking")
    assert {"version", "job_id", "runs"} <= required("job-folder", "run_record")
    progress = json.dumps(schema("job-folder")["$defs"]["docking_progress"])
    for state in ("completed", "failed", "stopped"):
        assert f'"{state}"' in progress, f"the progress schema does not name the terminal state {state}"


# ---------------------------------------------------------------------------
# EC5 — the Job folder and the saved bundle, whole
# ---------------------------------------------------------------------------

JSON_ITEMS = ("workflow_manifest.json", "checkpoints/", "workflow_results.json", "run_record.json",
              "docking_box.json", "docking_progress_<run_id>.json", "current_docking_run.json")
TEXT_ITEMS = ("job.log", "center_<run_id>.txt", "parameters_<run_id>.txt", "STOP_REQUESTED_<run_id>",
              "_moldina_output.log")
FALLBACKS = ("center.txt", "parameters.txt", "docking_progress.json", "STOP_REQUESTED")


def _sections_naming(text: str, item: str):
    return [part for part in sections(text) if item in part]


@pytest.mark.parametrize("item", JSON_ITEMS + TEXT_ITEMS)
def test_the_job_folder_page_gives_each_file_its_writer_and_readers(item):
    """EC5: each file "with its writer, its readers, its mount-path mapping and a schema (JSON
    files) or a format statement (text files)" — some section of `job-folder.md` names the file
    together with "Writer" and "Reader", and "schema" (JSON) or "format" (text)."""
    text = page("job-folder")
    found = _sections_naming(text, item)
    assert found, f"job-folder.md does not name {item}"
    kind = "schema" if item in JSON_ITEMS else "format"
    assert any(re.search(r"\bwriters?\b", part, re.I) and re.search(r"\breaders?\b", part, re.I)
               and kind in part.lower() for part in found), (item, kind)


def test_the_job_folder_page_names_the_fixed_name_fallbacks_and_the_mount_paths():
    """EC5: "… and the fixed-name fallbacks older Jobs have", "`docking_box.json` (Jobs from
    before Stage 10)", "its mount-path mapping"."""
    text = page("job-folder")
    for name in FALLBACKS:
        assert name in text, name
    assert "common/path_utils" in text
    assert "/app/orchestrator_output" in text and "/workspace/orchestrator_output" in text
    box = _sections_naming(text, "docking_box.json")
    assert any(re.search(r"older|before|legacy", part, re.I) for part in box), "docking_box.json is not marked as older Jobs' file"
    for module in ("moldina", "orchestrator"):
        assert module in text.lower(), module


def test_the_job_folder_page_names_each_schema_definition():
    """The design: one schema per file in `$defs`, keyed by the file's name; the page points at
    each definition so a reader finds it."""
    text = page("job-folder")
    for definition in EC5_JOB_FOLDER_DEFS:
        assert definition in text, definition


def test_the_saved_bundle_page_covers_metadata_box_poses_and_the_results_snapshot():
    """EC5: "`saved-bundle.md` covers `metadata.json`, `docking_box.json`, the poses and the
    results snapshot"."""
    text = page("saved-bundle")
    for item in ("metadata.json", "docking_box.json", "saved_results/"):
        assert item in text, item
    assert re.search(r"\bposes?\b", text, re.I) and "visualization/" in text and "docking_results/" in text
    assert re.search(r"results snapshot|snapshot of the results", text, re.I)
    assert "preparation_version" in text
    assert re.search(r"warn", text, re.I), "the plan's policy: readers warn rather than fail on an older bundle"


# ---------------------------------------------------------------------------
# EC8 — authentication is a major change
# ---------------------------------------------------------------------------

def test_the_envelope_page_states_the_bearer_requirement_and_the_open_health_endpoint():
    """EC8: "`mcp-envelope.md` states the `Authorization: Bearer` requirement, `/health` being
    open"."""
    text = page("mcp-envelope")
    assert "Authorization: Bearer" in text
    assert "MCP_SHARED_SECRET" in text
    health = [line for line in text.splitlines() if "/health" in line]
    assert any(re.search(r"\bopen\b|without|unauthenticated|no (secret|authentication|authorization)", line, re.I)
               for line in health), health
    assert "tool_call" in text and "tools/list" in text
    assert "tools/call" not in text


def test_the_envelope_page_lists_every_error_code_with_its_http_status():
    """EC8: "every error code with its HTTP status"."""
    rows = error_rows(page("mcp-envelope"))
    for code, statuses in ENVELOPE_STATUS.items():
        assert code in rows, f"no row for {code}"
        assert statuses <= rows[code], (code, rows[code], statuses)


def test_the_envelope_page_agrees_with_what_a_server_answers():
    """EC8 checked against the producer: each refusal a server gives (probe server, Flask's test
    client) has its (code, HTTP status) pair in the page's table."""
    from common.mcp_base import MCPTool
    from common.schemas import MCPToolParameter

    def fail(**_):
        raise RuntimeError("refused on purpose")

    def slow(**_):
        time.sleep(3)
        return {}

    tools = [MCPTool("needs_x", "d", [MCPToolParameter(name="x", type="string", description="x", required=True)],
                     lambda **a: {"x": a["x"]}),
             MCPTool("fails", "d", [], fail), MCPTool("slow", "d", [], slow)]
    client = harness.probe_server(tools, tool_runtime_seconds=1).app.test_client()
    seen = [
        post(client, {"jsonrpc": "2.0", "id": "1", "method": "tools/list"}, headers={}),
        post(client, '{"jsonrpc": "2.0", "id": ', raw=True),
        post(client, [1, 2]),
        post(client, {"jsonrpc": "2.0", "id": "1", "method": "no_such_method"}),
        post(client, tool_call("no_such_tool", {})),
        post(client, tool_call("needs_x", {})),
        post(client, tool_call("fails", {})),
        post(client, tool_call("slow", {})),
    ]
    pairs = {(body["error"]["code"], status) for status, body in seen}
    rows = error_rows(page("mcp-envelope"))

    assert {code for code, _ in pairs} == {-32004, -32700, -32600, -32601, -32602, -32000, -32003}, pairs
    for code, status in pairs:
        assert status in rows.get(code, set()), (code, status, rows.get(code))


def test_adding_or_removing_authentication_is_a_major_version_needing_a_compatibility_review():
    """EC8: "adding or removing the authentication requirement is a major version needing a
    compatibility review"."""
    policy = section_named(page("mcp-envelope"), "Compatibility policy") or ""
    sentences = re.split(r"(?<=[.;])\s+|\n- ", policy)
    assert any(re.search(r"authenticat", s, re.I) and re.search(r"\bmajor\b", s, re.I)
               and re.search(r"compatibility review", s, re.I) for s in sentences), policy


# ---------------------------------------------------------------------------
# EC9 — the docs agree
# ---------------------------------------------------------------------------

def test_the_architecture_page_links_all_seven_contracts():
    """EC9: "`docs/architecture.md` links all seven contracts"."""
    text = read("docs/architecture.md")
    for name in CONTRACTS:
        assert re.search(rf"\]\((\./)?contracts/{re.escape(name)}\.md\)", text), name


def test_the_api_page_matches_the_envelope_contract():
    """EC9: "`docs/API.md`'s method name, header and error table equal `mcp-envelope.md`'s"."""
    api = read("docs/API.md")
    envelope = page("mcp-envelope")

    assert '"method": "tool_call"' in api and "tools/call" not in api
    assert "Authorization: Bearer" in api
    assert error_rows(api) == error_rows(envelope), (error_rows(api), error_rows(envelope))
    assert "contracts/mcp-envelope.md" in api


def test_plan_part_2_names_the_method_tool_call():
    """EC9: "plan Part 2 names the method `tool_call`"."""
    plan = read("docs/plan.md")
    part2 = plan[plan.index("# Part 2"):plan.index("# Part 3")]
    envelope_rows = [line for line in part2.splitlines() if "mcp-envelope.md" in line]

    assert envelope_rows, "Part 2 has no envelope row"
    assert all("tool_call" in row and "tools/call" not in row for row in envelope_rows), envelope_rows
    for name in CONTRACTS:
        assert f"docs/contracts/{name}.md" in part2, name


@pytest.mark.parametrize("name", FILE_CONTRACTS)
def test_the_file_contract_pages_state_that_readers_tolerate_unknown_keys(name):
    """EC6 as policy: "Additive keys only; every reader tolerates unknown keys"."""
    policy = section_named(page(name), "Compatibility policy") or ""
    assert re.search(r"unknown keys?", policy, re.I), policy
