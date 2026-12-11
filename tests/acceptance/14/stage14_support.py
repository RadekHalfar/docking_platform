"""Shared pieces of Stage 14's spec tests (not a test module).

The seven contracts, the Tools each one covers, the Job-folder file each schema definition
describes, and small readers for the contract files: the pages under `docs/contracts/`, the
schemas and examples under `contracts/`. Schemas are read through `harness.contract_schema`.

Naming the checks rely on (the stage design, "Contract files"; the Tool and envelope parts are
the same rule applied to those contracts, see `docs/stages/14/acceptance.md`):

- every example is `contracts/<name>/examples/<def>.<case>.json` and is valid against
  `$defs[<def>]` of `contracts/<name>/<name>.v1.schema.json`;
- a Tool contract has `$defs[<tool>]` (the Tool's result, an object schema with `properties`)
  and `$defs[<tool>_request]` (its `arguments`);
- the envelope has `$defs["request"]` and `$defs["response"]`;
- the two file contracts have one definition per file, named in `JOB_FOLDER_FILES` and
  `BUNDLE_FILES` below.
"""

from __future__ import annotations

import copy
import fnmatch
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from tests import harness  # noqa: E402

CONTRACTS = ("mcp-envelope", "rcsb-downloader", "ligand-preparer", "protein-preparer",
             "moldina-runner", "job-folder", "saved-bundle")
TOOL_CONTRACTS = {
    "rcsb-downloader": ("search_ligands", "download_structures"),
    "ligand-preparer": ("prepare_ligands", "convert_docked_poses"),
    "protein-preparer": ("prepare_proteins",),
    "moldina-runner": ("run_docking",),
}
FILE_CONTRACTS = ("job-folder", "saved-bundle")
SERVICE_OF_CONTRACT = {
    "rcsb-downloader": "rcsb_downloader",
    "ligand-preparer": "ligand_preparer",
    "protein-preparer": "protein_preparer",
    "moldina-runner": "moldina_runner",
}
CONTRACT_OF_TOOL = {tool: name for name, tools in TOOL_CONTRACTS.items() for tool in tools}
SERVICE_OF_TOOL = {tool: SERVICE_OF_CONTRACT[name] for tool, name in CONTRACT_OF_TOOL.items()}
ALL_TOOLS = tuple(CONTRACT_OF_TOOL)
#: The Workflow Step that stores each Tool's reply (search_ligands belongs to no Step).
STEP_OF_TOOL = {
    "download_structures": "get_input_files",
    "prepare_ligands": "prepare_ligands",
    "prepare_proteins": "prepare_protein",
    "run_docking": "dock",
    "convert_docked_poses": "visualize",
}
WORKFLOW_TOOLS = tuple(STEP_OF_TOOL)
STEPS = ["get_input_files", "prepare_ligands", "prepare_protein", "dock", "visualize"]

#: Job-folder schema definition -> the file names (globs, relative to the Job folder) it
#: describes. The first seven are exit criterion 5's JSON files; the rest are the other JSON
#: files a real Job folder holds today (written by `WorkflowStateManager`, `rcsb-downloader`
#: and `ligand-preparer`), which the real-data example also validates.
JOB_FOLDER_FILES: Dict[str, Tuple[str, ...]] = {
    "workflow_manifest": ("workflow_manifest.json",),
    "checkpoint_parameters": ("checkpoints/rev_*_parameters.json",),
    "checkpoint_state": ("checkpoints/rev_*_state.json",),
    "workflow_results": ("workflow_results.json",),
    "run_record": ("run_record.json",),
    "docking_box": ("docking_box.json",),
    "docking_progress": ("docking_results/docking_progress_*.json", "docking_results/docking_progress.json"),
    "current_docking_run": ("docking_results/current_docking_run.json",),
    "workflow_parameters": ("workflow_parameters.json",),
    "draft_parameters": ("draft_parameters.json",),
    "workflow_state": ("workflow_state.json",),
    "download_meta": ("downloads/*_download_meta.json",),
    "preparation_meta": ("prepared/preparation_meta.json",),
}
#: Exit criterion 5's JSON files: their definitions must exist and have an example.
EC5_JOB_FOLDER_DEFS = ("workflow_manifest", "checkpoint_parameters", "checkpoint_state",
                       "workflow_results", "run_record", "docking_box", "docking_progress",
                       "current_docking_run")
#: Saved-bundle schema definition -> file (relative to `saved_results/<name>/`).
BUNDLE_FILES: Dict[str, Tuple[str, ...]] = {
    "metadata": ("metadata.json",),
    "docking_box": ("docking_box.json",),
}

#: The JSON-RPC codes the envelope answers with, and the HTTP status each one comes with
#: (Stage 13's design, "The envelope"; today's `common/mcp_base.py` for the unchanged ones).
ENVELOPE_STATUS = {
    -32004: {401},
    -32700: {400},
    -32600: {400},
    -32601: {404, 200},
    -32602: {200},
    -32603: {500},
    -32000: {200},
    -32003: {200},
}

#: The section headings the five pages had before this stage (2026-12-11): exit criterion 1
#: lets earlier sections change only additively, so each heading stays.
HEADINGS_BEFORE = {
    "job-folder": ["# Contract: job folder", "## Purpose", "## `run_record.json`", "### Semantics",
                   "## Per-ligand file names", "## Compatibility policy", "## Changelog"],
    "ligand-preparer": ["# Contract: ligand-preparer", "## Purpose", "## Operations or messages",
                        "### Batch result", "### Per-ligand entry", "## Semantics",
                        "### What the parameters do, and what they cannot do",
                        "### Charges and what they affect", "### Preparation version", "## Errors",
                        "## Security", "## Compatibility policy", "## Changelog", "## One real example"],
    "moldina-runner": ["# Contract: moldina-runner", "## Purpose", "## Operations or messages",
                       "### Co-docking (`co_dock`)", "### Result", "### Per-run files in `output_dir`",
                       "## Semantics", "## Errors", "## Security", "## Compatibility policy",
                       "## Changelog", "## One real example"],
    "protein-preparer": ["# Contract: protein-preparer", "## Purpose", "## Operations or messages",
                         "### Batch result", "### Per-receptor entry", "## Semantics",
                         "### What the parameters do, and what they cannot do",
                         "### Charges and what they affect", "### Preparation version", "## Errors",
                         "## Security", "## Compatibility policy", "## Changelog", "## One real example"],
    "rcsb-downloader": ["# Contract: rcsb-downloader", "## Purpose", "## Operations or messages",
                        "### `download_structures` result", "### `search_ligands`",
                        "### What counts as a downloaded file", "## Semantics", "## Errors",
                        "## Security", "## Compatibility policy", "## Changelog", "## One real example"],
}
#: Schemas and example files that existed before this stage; they keep their paths and names.
FILES_BEFORE = (
    "contracts/ligand-preparer/ligand-preparer.v1.schema.json",
    "contracts/ligand-preparer/examples/prepare_ligands.failed.json",
    "contracts/ligand-preparer/examples/prepare_ligands.ok.json",
    "contracts/ligand-preparer/examples/prepare_ligands.partial.json",
    "contracts/ligand-preparer/examples/prepare_ligands.provided.json",
    "contracts/protein-preparer/protein-preparer.v1.schema.json",
    "contracts/protein-preparer/examples/prepare_proteins.fallback.json",
    "contracts/protein-preparer/examples/prepare_proteins.ok.json",
    "tests/fixtures/contracts/ligand-preparer/PINNED_VERSION",
    "tests/fixtures/contracts/ligand-preparer/prepare_ligands.ok.json",
    "tests/fixtures/contracts/ligand-preparer/prepare_ligands.partial.json",
)

#: Placeholders of `docs/contracts/_template.md` that a written page no longer holds.
TEMPLATE_PLACEHOLDERS = ("# Contract: <name>", "<module>", "`contracts/<name>/", "<name>.v1.<ext>",
                         "YYYY-MM-DD", "<What this contract", "draft / active / deprecated",
                         "<OpenAPI 3.1", "<…>", "<formats, time zones, units>")

#: An unknown top-level key, added to a file to see that no reader changes its answer.
UNKNOWN_KEY = "zz_added_by_a_later_minor_version"
UNKNOWN_VALUE = {"note": "unknown to every reader of v1", "n": [1, 2, 3]}


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

def read(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


def page(name: str) -> str:
    return read(f"docs/contracts/{name}.md")


def headings(text: str) -> List[str]:
    return [line.rstrip() for line in text.splitlines() if re.match(r"^#{1,6} ", line)]


def sections(text: str) -> List[str]:
    """The page cut at every heading: each item is a heading and the text under it."""
    parts: List[str] = []
    current: List[str] = []
    for line in text.splitlines():
        if re.match(r"^#{1,6} ", line) and current:
            parts.append("\n".join(current))
            current = []
        current.append(line)
    if current:
        parts.append("\n".join(current))
    return parts


def section_named(text: str, heading_word: str) -> Optional[str]:
    """The first `##` section whose heading contains *heading_word* (case-insensitive), with its
    sub-sections."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines)
                  if re.match(r"^## ", line) and heading_word.lower() in line.lower()), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^## ", lines[i])), len(lines))
    return "\n".join(lines[start:end])


def header_table(text: str) -> Dict[str, str]:
    """The page's `| Field | Value |` rows, keyed by field."""
    rows: Dict[str, str] = {}
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 2 and cells[0] not in ("Field", "---"):
            rows.setdefault(cells[0], cells[1])
    return rows


def error_rows(text: str) -> Dict[int, set]:
    """`{code: {HTTP statuses named in its row}}` for every table row that starts with a
    JSON-RPC code (`| -32xxx |` or ``| `-32xxx` |``)."""
    rows: Dict[int, set] = {}
    for line in text.splitlines():
        match = re.match(r"^\|\s*`?(-32\d{3})`?\s*\|(.*)$", line.strip())
        if match:
            statuses = {int(s) for s in re.findall(r"(?<![\d-])([1-5]\d\d)(?!\d)", match.group(2))}
            rows.setdefault(int(match.group(1)), set()).update(statuses)
    return rows


# ---------------------------------------------------------------------------
# Schemas and examples
# ---------------------------------------------------------------------------

def schema(name: str) -> dict:
    return harness.contract_schema(name)


def examples(name: str) -> List[Path]:
    return sorted((REPO / "contracts" / name / "examples").glob("*.json"))


def def_of(example: Path) -> str:
    return example.name.split(".")[0]


def examples_of(name: str, definition: str) -> List[Path]:
    return [path for path in examples(name) if def_of(path) == definition]


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def example(name: str, definition: str, case: str) -> Any:
    return load(REPO / "contracts" / name / "examples" / f"{definition}.{case}.json")


def validator(name: str, definition: str):
    """A Draft 2020-12 validator of `$defs[definition]` of contract *name*'s v1 schema."""
    from jsonschema import Draft202012Validator

    whole = schema(name)
    assert definition in whole.get("$defs", {}), f"{name}: no $defs.{definition}"
    wrapper = {"$schema": "https://json-schema.org/draft/2020-12/schema",
               "$defs": whole["$defs"], "$ref": f"#/$defs/{definition}"}
    return Draft202012Validator(wrapper)


def problems(name: str, definition: str, document: Any) -> List[str]:
    errors = sorted(validator(name, definition).iter_errors(document), key=lambda e: list(e.absolute_path))
    return [f"/{'/'.join(str(p) for p in e.absolute_path)}: {e.message}" for e in errors]


def resolve(name: str, node: dict) -> dict:
    """*node* with a local `$ref` (`#/$defs/...`) followed, as many times as it takes."""
    whole = schema(name)
    seen = 0
    while isinstance(node, dict) and "$ref" in node and seen < 10:
        reference = node["$ref"]
        assert reference.startswith("#/$defs/"), reference
        node = whole["$defs"][reference[len("#/$defs/"):]]
        seen += 1
    return node


def result_properties(tool: str) -> set:
    """The top-level property names of a Tool's result definition."""
    name = CONTRACT_OF_TOOL[tool]
    definition = resolve(name, schema(name)["$defs"][tool])
    return set(definition.get("properties", {}))


def item_properties(name: str, definition: str, array_field: str) -> set:
    """The property names of the entries of *array_field* in `$defs[definition]`."""
    whole = resolve(name, schema(name)["$defs"][definition])
    items = resolve(name, resolve(name, whole["properties"][array_field]).get("items", {}))
    return set(items.get("properties", {}))


def assert_conforms(tool: str, result: dict) -> None:
    """A Tool's result is valid against `$defs[<tool>]`, and every top-level field it carries is
    declared there (the stage: "Every field the services emit today is declared")."""
    name = CONTRACT_OF_TOOL[tool]
    assert not problems(name, tool, result), (tool, problems(name, tool, result))
    assert set(result) <= result_properties(tool), (tool, sorted(set(result) - result_properties(tool)))


def with_unknown_key(document: dict) -> dict:
    changed = copy.deepcopy(document)
    changed[UNKNOWN_KEY] = copy.deepcopy(UNKNOWN_VALUE)
    return changed


def def_for_job_file(relative: str) -> Optional[str]:
    """The Job-folder definition whose globs match *relative* (posix, from the Job folder)."""
    for definition, globs in JOB_FOLDER_FILES.items():
        if any(fnmatch.fnmatchcase(relative, pattern) for pattern in globs):
            return definition
    return None


def json_files(folder: Path) -> Iterator[Tuple[str, Path]]:
    for path in sorted(folder.rglob("*.json")):
        relative = path.relative_to(folder).as_posix()
        if relative.startswith("saved_results/") or path.name.startswith("."):
            continue
        yield relative, path


# ---------------------------------------------------------------------------
# JSON-RPC over Flask's test client
# ---------------------------------------------------------------------------

def tool_call(tool: str, arguments: dict, request_id: str = "s14") -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "method": "tool_call",
            "params": {"name": tool, "arguments": arguments}}


def post(client, body: Any, *, headers: Optional[dict] = None, raw: bool = False):
    """POST *body* to `/mcp`; returns `(status, parsed JSON or None)`."""
    sent = {"Content-Type": "application/json", **(harness.auth_headers() if headers is None else headers)}
    data = body if raw else json.dumps(body)
    reply = client.post("/mcp", data=data, headers=sent)
    try:
        parsed = json.loads(reply.get_data(as_text=True))
    except ValueError:
        parsed = None
    return reply.status_code, parsed


def tools_list(client) -> Dict[str, dict]:
    status, body = post(client, {"jsonrpc": "2.0", "id": "l", "method": "tools/list"})
    assert status == 200 and "result" in body, (status, body)
    return {tool["name"]: tool for tool in body["result"]["tools"]}
