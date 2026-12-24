"""Stage 23: who owns a run and the Session rules (EC3, R9-8, R10-21, R10-34), floats and component ids
(EC6, R10-15, R10-17), the GUI's words (EC7, R10-18, source half), uploads (EC8, R10-20, server
half), the smells (EC9, R9-30, R9-33, R9-36) and the relaxed R10 criterion (EC10, R10-14).

Source checks read the parsed code, so comments and docstrings do not count.

    python3 -m pytest tests/acceptance/23/test_stage23_structure.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import configparser
import json
import re
import tomllib
from pathlib import Path

import pytest
from stage23_support import (
    DRIVERS,
    REPO,
    cli,
    docstring_nodes,
    job_folders,
    product_files,
    rel,
    saved_parameters,
    tree,
    updates_reply,
    workflow_reply,
)

pytestmark = pytest.mark.acceptance

CLI = REPO / "nlp_orchestrator.py"
PACKAGE = REPO / "services" / "llm_orchestrator"


def _names(module: ast.Module) -> set:
    """Every name the code uses or reads off an object, and every string constant."""
    found = set()
    for node in ast.walk(module):
        if isinstance(node, ast.Name):
            found.add(node.id)
        elif isinstance(node, ast.Attribute):
            found.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            found.update(alias.name.rpartition(".")[2] for alias in node.names)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.add(node.value)
    return found


# ---------------------------------------------------------------------------
# EC3: one module owns a run; the CLI holds no Session rule
# ---------------------------------------------------------------------------

def _callers(method: str) -> list:
    """The product files that call *method* (as `x.<method>(...)` or `<method>(...)`)."""
    found = []
    for path in product_files():
        for node in ast.walk(tree(path)):
            if isinstance(node, ast.Call) and (getattr(node.func, "attr", None) == method
                                               or getattr(node.func, "id", None) == method):
                found.append(rel(path))
                break
    return found


@pytest.mark.parametrize("step", ["begin_run", "merge_results", "end_run"])
def test_a_runs_begin_merge_and_end_each_live_in_one_place(step):
    """EC3: "`execute_workflow`'s begin, merge and end ... each live in one place in M2"."""
    callers = _callers(step)
    assert len(callers) <= 1 and all(c.startswith("services/llm_orchestrator/") for c in callers), callers


def test_the_save_gate_is_defined_once():
    """EC3: "... and the save gate each live in one place in M2"."""
    defined = [f"{rel(p)}:{n.lineno}" for p in product_files() for n in ast.walk(tree(p))
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "save_block"]
    assert len(defined) == 1 and defined[0].startswith("services/llm_orchestrator/"), defined


def _cli_component_id_rule(module: ast.Module) -> list:
    found = [f"def {n.name}" for n in ast.walk(module) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
             and re.search(r"comp(onent)?_id", n.name)]
    found += [f"max_length= at line {n.lineno}" for n in ast.walk(module)
              if isinstance(n, ast.Call) and any(k.arg == "max_length" for k in n.keywords)]
    return found


#: Each Session rule R10-21 found in the CLI, and what the CLI's source would show of it.
CLI_RULES = {
    "the rerun fallback (CORE_PARAMS)": lambda m: sorted({"CORE_PARAMS"} & _names(m)),
    "services_planned assembled by hand": lambda m: sorted({"services_planned"} & _names(m)),
    "last_results assembled by hand": lambda m: [f"last_results= at line {n.lineno}" for n in ast.walk(m)
                                                 if isinstance(n, ast.Call) and any(k.arg == "last_results" for k in n.keywords)],
    "the component-id rule": _cli_component_id_rule,
    "the folder and files precheck": lambda m: sorted({"validate_local_file", "validate_local_folder",
                                                       "LOCAL_FILE_EXTENSIONS"} & _names(m)),
}


@pytest.mark.parametrize("rule", CLI_RULES)
def test_the_cli_holds_no_session_rule(rule):
    """EC3: "The CLI's `services_planned`/`last_results` assembly, rerun fallback, component-id rule,
    update validation and folder precheck are gone from `nlp_orchestrator.py`"; "A check that names
    those rules replaces Stage 10's proxy (R10-34)". Update validation: the next test."""
    assert CLI_RULES[rule](tree(CLI)) == []


def test_an_update_the_parser_refuses_is_refused_by_the_cli_too(monkeypatch, tmp_path, capsys):
    """EC3, update validation in the Session module: a CLI Session command whose value the shared
    validation refuses (a box of zero size) writes nothing, as the GUI's form refuses it."""
    request = "Dock 6lu7 with ATP, center 1 2 3, box 20 20 20"
    code, _client, _tools = cli(
        monkeypatch, tmp_path / "out", "--interactive",
        replies=[workflow_reply(protein_id="6LU7", ligand_ids=["ATP"], center=[1, 2, 3], box_size=[20, 20, 20]),
                 updates_reply(box_size=[0, 0, 0])],
        answers=[f"new {request}", "n", "set the box size to 0 0 0", "end"])

    assert code == 0, capsys.readouterr().out
    assert saved_parameters(tmp_path / "out")["box_size"] == [20.0, 20.0, 20.0]


# ---------------------------------------------------------------------------
# EC6: floats and component ids
# ---------------------------------------------------------------------------

def _boxes(job: Path) -> list:
    """`(where, center, box_size)` of every Parameters checkpoint and the parameters file."""
    from services.llm_orchestrator import WorkflowStateManager

    sm = WorkflowStateManager(job)
    found = []
    for revision in range(1, sm.get_current_revision() + 1):
        parameters = sm.load_checkpoint(revision)["parameters"]
        if parameters is not None:
            found.append((f"revision {revision}", parameters.get("center"), parameters.get("box_size")))
    on_disk = json.loads((job / "workflow_parameters.json").read_text(encoding="utf-8"))["parameters"]
    found.append(("workflow_parameters.json", on_disk.get("center"), on_disk.get("box_size")))
    return found


def _three_floats(value) -> bool:
    return isinstance(value, list) and len(value) == 3 and all(type(v) is float for v in value)


def test_the_same_box_saved_from_both_front_ends_gives_the_same_files(monkeypatch, tmp_path):
    """EC6: "The same Parameters saved from the GUI and from the CLI give byte-identical
    `docking_box.json` and equal `box_size`/`center` in every checkpoint and in `metadata.json`"
    (R10-15: the CLI wrote the LLM's ints). `docking_box.json` names its Job, so the CLI's Job id is
    read as the GUI's before the bytes are compared."""
    request = "Dock 6lu7 with ATP, center 1 2 3, box 20 20 20"
    code, _client, _tools = cli(
        monkeypatch, tmp_path / "cli", "--interactive",
        replies=[workflow_reply(protein_id="6LU7", ligand_ids=["ATP"], center=[1, 2, 3], box_size=[20, 20, 20])],
        answers=[f"new {request}", "y", "save results as same", "end"])
    assert code == 0
    [cli_job] = job_folders(tmp_path / "cli")

    gui = DRIVERS["gui"](tmp_path / "gui", monkeypatch)
    gui.start()
    assert gui.save("same")[0] is True
    gui_job = gui.job_dir

    for job in (cli_job, gui_job):
        for where, center, box_size in _boxes(job):
            if center is not None or box_size is not None:
                assert _three_floats(center) and _three_floats(box_size), (job.name, where, center, box_size)
    cli_bytes = (cli_job / "saved_results" / "same" / "docking_box.json").read_bytes()
    gui_bytes = (gui_job / "saved_results" / "same" / "docking_box.json").read_bytes()
    assert cli_bytes.replace(cli_job.name.encode(), gui_job.name.encode()) == gui_bytes
    metadata = [json.loads((job / "saved_results" / "same" / "metadata.json").read_text(encoding="utf-8"))["parameters"]
                for job in (cli_job, gui_job)]
    assert [json.dumps([m["center"], m["box_size"]]) for m in metadata] == [json.dumps([[1.0, 2.0, 3.0], [20.0, 20.0, 20.0]])] * 2


def test_a_five_character_component_id_is_taken_at_the_ligand_question(tmp_path, monkeypatch):
    """EC6: "A five-character component id typed at the CLI's ligand question is taken as an id"
    (R10-17, `.scratch/stage17-findings/issues/01`). The "n" declines the rerun offered after the
    choice (today "A1I98" is refused, so the "n" is read as the id `N` and the offer finds no answer)."""
    front = DRIVERS["cli"](tmp_path / "out", monkeypatch)
    front.start()

    front.dispatch({"intent": "search_ligand", "name": "heme"}, "search ligand heme", "A1I98", "n")

    assert front.sm.load_latest_parameters()["ligand_ids"] == ["A1I98"]


def test_a_five_character_component_id_in_a_request_is_not_searched_for(monkeypatch, tmp_path):
    """EC6 with R10-17: a request naming a five-character id fetches it as an id (no name search)."""
    request = "Dock 6lu7 with A1I98, center 1 2 3, box 20 20 20"
    code, _client, tools = cli(
        monkeypatch, tmp_path / "out", request,
        replies=[workflow_reply(protein_id="6LU7", ligand_ids=["A1I98"], center=[1, 2, 3], box_size=[20, 20, 20])],
        answers=["n"])

    assert "search_ligands" not in tools.calls, tools.calls
    assert saved_parameters(tmp_path / "out")["ligand_ids"] == ["A1I98"]


# ---------------------------------------------------------------------------
# EC7: the GUI calls a stored Job a Job
# ---------------------------------------------------------------------------

#: Strings in which "session" is the glossary's Session (the conversation); each entry is a whole
#: string as written in the code. None today: the pages never name the conversation.
CONVERSATION = frozenset()
_WORD = re.compile(r"\bsessions?\b", re.IGNORECASE)
_IDENTIFIER = re.compile(r"^[a-z0-9_\-.:/{}%]+$")
#: Calls whose string arguments are not shown to a user: element markers and styling, logging, a
#: background task's name.
_NOT_SHOWN = {"mark", "classes", "props", "style", "debug", "info", "warning", "error", "exception", "critical",
              "log", "create"}
GUI_FILES = [*sorted((REPO / "ui").rglob("*.py")), *sorted((REPO / "ui_nice").rglob("*.py"))]


def _hidden(module: ast.Module) -> set:
    """The ids of the string constants in the arguments of a call of `_NOT_SHOWN` (not in the
    element it is called on: `ui.label("...").mark("...")` shows the label)."""
    hidden = set()
    for node in ast.walk(module):
        if isinstance(node, ast.Call) and (getattr(node.func, "attr", None) or getattr(node.func, "id", None)) in _NOT_SHOWN:
            for argument in [*node.args, *(k.value for k in node.keywords)]:
                hidden.update(id(n) for n in ast.walk(argument) if isinstance(n, ast.Constant))
    return hidden


def _session_strings() -> list:
    found = []
    for path in GUI_FILES:
        module = tree(path)
        hidden = _hidden(module)
        skip = docstring_nodes(module)
        for node in ast.walk(module):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip
                    and id(node) not in hidden and _WORD.search(node.value)
                    and not _IDENTIFIER.match(node.value) and node.value not in CONVERSATION):
                found.append(f"{rel(path)}:{node.lineno} {node.value!r}")
    for path in sorted((REPO / "ui_nice").rglob("*.js")):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"(['\"`])((?:\\.|(?!\1).)*)\1", text):
            value = match.group(2)
            if _WORD.search(value) and not _IDENTIFIER.match(value) and value not in CONVERSATION:
                found.append(f"{rel(path)}:{text.count(chr(10), 0, match.start()) + 1} {value!r}")
    return found


def test_no_user_visible_gui_string_calls_a_job_a_session():
    """EC7: "No user-visible string in `ui/`, `ui/core/` or `ui_nice/` calls a Job a "session". The
    check lists the strings, with an allow-list for the glossary's **Session** (the conversation)."
    `GuiSession` keeps its name (an identifier, not a string)."""
    found = _session_strings()
    assert found == [], "\n".join(found)


def test_the_word_check_sees_the_gui_strings():
    """The check above reads every GUI file, and the class keeps its name."""
    from ui.core.state import GuiSession

    assert len(GUI_FILES) > 20 and GuiSession.__name__ == "GuiSession"


# ---------------------------------------------------------------------------
# EC8: uploads, server side
# ---------------------------------------------------------------------------

def _limits():
    from ui.core.uploads import upload_limits

    return upload_limits()


def _names_limit(message: str, limit: int) -> bool:
    """Whether *message* gives *limit*, as a number of bytes or in KB, MB or MiB."""
    forms = {str(limit), f"{limit / 2**20:g}", f"{limit / 10**6:g}", f"{limit / 2**10:g}", f"{limit / 10**3:g}",
             f"{limit:,}"}
    return any(re.search(rf"(?<![\d.]){re.escape(form)}(?![\d])", message) for form in forms)


def test_the_limits_are_positive_whole_numbers():
    """Public interface: the limits "live in `ui/core/upload_limits.json`, or a section of an existing
    checked-in config the detailed design names"."""
    limits = _limits()
    assert isinstance(limits.max_file_size, int) and limits.max_file_size > 0
    assert isinstance(limits.max_files, int) and limits.max_files > 0


def test_a_file_over_the_size_limit_is_refused_naming_the_limit_and_writing_nothing(tmp_path):
    """EC8: "`save_upload` refuses a file over the configured size ..., with a message naming the
    limit and writing nothing"; public interface: "refuses with `UploadRefused`". A file of exactly
    the limit is saved."""
    from ui.core.uploads import UploadRefused, save_upload

    limit = _limits().max_file_size
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()

    with pytest.raises(UploadRefused) as refused:
        save_upload("big.pdb", b"\0" * (limit + 1), upload_dir)

    assert _names_limit(str(refused.value), limit), str(refused.value)
    assert list(upload_dir.rglob("*")) == []
    assert save_upload("fits.pdb", b"\0" * limit, upload_dir).stat().st_size == limit


def test_a_batch_over_the_count_limit_is_refused_naming_the_limit_and_writing_nothing(tmp_path):
    """EC8: "... and an upload batch over the configured count, with a message naming the limit and
    writing nothing". The batch form is `save_uploads(files, upload_dir)` (see acceptance.md, Gaps).
    A batch of exactly the limit is saved."""
    from ui.core.uploads import UploadRefused, save_uploads

    count = _limits().max_files
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    files = [(f"ligand_{i}.sdf", b"x\n") for i in range(count + 1)]

    with pytest.raises(UploadRefused) as refused:
        save_uploads(files, upload_dir)

    assert re.search(rf"(?<!\d){count}(?!\d)", str(refused.value)), str(refused.value)
    assert list(upload_dir.rglob("*")) == []
    assert len(save_uploads(files[:count], upload_dir)) == count


def test_one_file_over_the_size_limit_refuses_its_whole_batch(tmp_path):
    """EC8 edge: a batch with one file over the size writes none of the others."""
    from ui.core.uploads import UploadRefused, save_uploads

    limit = _limits().max_file_size
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()

    with pytest.raises(UploadRefused):
        save_uploads([("small.sdf", b"x\n"), ("big.sdf", b"\0" * (limit + 1))], upload_dir)

    assert list(upload_dir.rglob("*")) == []


# ---------------------------------------------------------------------------
# EC9: the smells
# ---------------------------------------------------------------------------

def _enums() -> dict:
    """Every Enum class in M2 and `common/`: `"<file>:<class>" -> its string values`."""
    found = {}
    for path in [*sorted(PACKAGE.rglob("*.py")), *sorted((REPO / "common").rglob("*.py"))]:
        for node in ast.walk(tree(path)):
            if isinstance(node, ast.ClassDef) and any(getattr(b, "id", getattr(b, "attr", "")).endswith("Enum")
                                                      for b in node.bases):
                values = {s.value.value for s in node.body if isinstance(s, ast.Assign)
                          and isinstance(s.value, ast.Constant) and isinstance(s.value.value, str)}
                found[f"{rel(path)}:{node.name}"] = values
    return found


ENUM_VALUES = {
    "run status": {"running", "completed", "failed", "cancelled"},
    "Intent names": {"new_workflow", "search_ligand", "update_parameters", "set_protein_geometry",
                     "set_docking_algorithm", "rerun_steps", "show_state", "show_history", "undo_revision",
                     "save_results", "end_session", "help", "unknown"},
    "save scopes": {"all", "docking", "visualization"},
}


@pytest.mark.parametrize("what", ENUM_VALUES)
def test_run_status_intent_names_and_save_scopes_are_enums(what):
    """EC9: "Run status, Intent names and save scopes are enums"."""
    holding = [name for name, values in _enums().items() if values >= ENUM_VALUES[what]]
    assert holding, f"no Enum in services/llm_orchestrator or common holds {sorted(ENUM_VALUES[what])}"


def test_intent_recognition_gives_enum_members():
    """EC9: Intent names and save scopes as enums "instead of raw strings" where they are read."""
    from enum import Enum

    from services.llm_orchestrator import deterministic_intent

    assert isinstance(deterministic_intent("state")["intent"], Enum)
    saved = deterministic_intent("save results as trial")
    assert isinstance(saved["intent"], Enum) and isinstance(saved["scope"], Enum)
    assert (saved["intent"], saved["scope"]) == ("save_results", "all")


def _untyped_state_managers(path) -> list:
    found = []
    for node in ast.walk(tree(path)):
        annotation = None
        if isinstance(node, ast.arg) and node.arg == "state_manager":
            annotation = node.annotation
        elif isinstance(node, ast.AnnAssign) and getattr(node.target, "id", getattr(node.target, "attr", None)) == "state_manager":
            annotation = node.annotation
        else:
            continue
        if annotation is None or any(isinstance(n, ast.Name) and n.id == "Any" or isinstance(n, ast.Attribute) and n.attr == "Any"
                                     for n in ast.walk(annotation)):
            found.append(f"{rel(path)}:{node.lineno}")
    return found


def test_state_manager_is_typed_and_the_isinstance_gate_is_gone():
    """EC9: "`state_manager` is typed and the `isinstance` gate is gone" (R9-30:
    `state_manager: Optional[Any]` with an `isinstance` gate that skips the run record)."""
    untyped = [f for path in sorted(PACKAGE.rglob("*.py")) for f in _untyped_state_managers(path)]
    gates = [f"{rel(path)}:{n.lineno}" for path in sorted(PACKAGE.rglob("*.py")) for n in ast.walk(tree(path))
             if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "isinstance" and len(n.args) == 2
             and "WorkflowStateManager" in ast.unparse(n.args[1])]
    assert (untyped, gates) == ([], [])


def test_the_workflow_parser_writes_no_revision():
    """EC9: "`WorkflowParser` writes no Revision" (R9-33)."""
    writes = {"save_parameters_checkpoint", "save_execution_state_checkpoint", "restore_revision",
              "save_draft_parameters", "_commit_revision"}
    assert sorted(writes & _names(tree(PACKAGE / "workflow_parser.py"))) == []


def test_the_package_exports_no_adapter_class():
    """EC9: "The package `__init__` exports no adapter class" (R9-36)."""
    import services.llm_orchestrator as package

    adapters = [n.name for n in ast.walk(tree(PACKAGE / "llm_adapters.py")) if isinstance(n, ast.ClassDef)
                and n.name.endswith("Adapter")]
    assert len(adapters) >= 5
    exported = [name for name in adapters if name in getattr(package, "__all__", ()) or hasattr(package, name)]
    assert exported == []


def test_mypy_stays_at_zero_and_import_linter_at_no_exception():
    """EC9: "mypy stays at 0, and import-linter at 0 exceptions" (a limit that may only shrink:
    at most 0). The mypy run itself: acceptance.md's manual row and the CI `types` job."""
    baselines = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["stage-baselines"]
    assert baselines["mypy_errors"] <= 0
    config = configparser.ConfigParser()
    assert config.read(REPO / ".importlinter", encoding="utf-8")
    exceptions = [line.strip() for section in config.sections()
                  for line in config.get(section, "ignore_imports", fallback="").splitlines()
                  if "->" in line and not line.strip().startswith("#")]
    assert exceptions == []


# ---------------------------------------------------------------------------
# EC10: R10-14's relaxed criterion
# ---------------------------------------------------------------------------

def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).lower()


def _section(text: str, heading: str) -> str:
    match = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    assert match, heading
    return match.group(1)


def test_the_r10_gate_states_the_relaxed_criterion():
    """EC10: "R10's stage file and the M3 gate text state the relaxed criterion" ("identical inputs
    and identical derived files"); the gate's real-data criterion no longer asks for identical
    bundle contents."""
    text = (REPO / "docs" / "stages" / "R10" / "stage.md").read_text(encoding="utf-8")

    assert "identical inputs and identical derived files" in _flat(text)
    assert "identical saved bundle contents" not in _flat(_section(text, "Real-data example"))
    assert "identical inputs and identical derived files" in _flat(_section(text, "Real-data example"))


def test_the_plan_has_a_future_work_row_for_a_recorded_docking_seed():
    """EC10: "The plan's Future Work has a row for a recorded docking seed"."""
    text = (REPO / "docs" / "plan.md").read_text(encoding="utf-8")
    future = re.search(r"^# Future Work\s*$(.*?)(?=^# |\Z)", text, re.MULTILINE | re.DOTALL)
    assert future, "no Future Work section"
    rows = [line for line in future.group(1).splitlines() if line.startswith("|")]

    assert [row for row in rows if "seed" in row.lower() and ("r10-14" in row.lower() or "record" in row.lower())]
