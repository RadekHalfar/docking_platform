"""Stage 10, what the front ends may name, define and import: EC2, EC8, EC9, EC10. Comments and
docstrings do not count.

    python3 -m pytest tests/acceptance/10/test_stage10_source.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import configparser

import pytest
from stage10_support import REPO

pytestmark = pytest.mark.acceptance

CLI = REPO / "nlp_orchestrator.py"
FRONT_ENDS = [CLI, *sorted((REPO / "ui").rglob("*.py")), *sorted((REPO / "ui_nice").rglob("*.py"))]

RULES = ["compute_rerun_steps", "missing_required_params", "compute_changed_params", "save_parameters_checkpoint",
         "restore_revision", "steps_to_redo", "save_results_bundle", "generate_job_id", "discard_unstarted_job"]

CLI_MAY_DEFINE = set("""
    VerbosityFilter configure_cli_logging _reconfigure_streams _print_interactive_help _change_parameters
    _handle_update_parameters _handle_set_protein_geometry _unrecognised_algorithm_message
    _handle_set_docking_algorithm _rerun_pending _hint_rerun _handle_search_ligand _is_probable_chem_comp_id
    _search_and_select_ligand_id _auto_resolve_named_ligands_for_workflow _execute_partial_rerun
    _print_outcome_notes _print_run_outcome _handle_show_history _handle_undo_revision _print_save_refusal
    _handle_save_results _dispatch_intent _run_command_chain _run_interactive_loop _format_comparison_table
    _run_compare_command _run_cleanup_jobs_command main _local_input_problems _check_health _ask_yes_no
    _parse_coordinate_triplet _print_clarification_state _collect_missing_parameters_hybrid _docking_box_offer
    _collect_missing_parameters _end_unstarted_new process_workflow
""".split())


def _tree(path):
    return ast.parse(path.read_text(encoding="utf-8"))


def _name(path):
    return path.relative_to(REPO).as_posix()


def _names(tree):
    """Every name the code uses, reads off an object, or imports."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            yield node.id
        elif isinstance(node, ast.Attribute):
            yield node.attr
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            yield from (alias.name.rpartition(".")[2] for alias in node.names)


def _naming(name, allowed=()):
    return [_name(p) for p in FRONT_ENDS if name in set(_names(_tree(p))) and _name(p) not in allowed]


def test_the_front_ends_are_where_these_checks_look():
    assert len(FRONT_ENDS) > 20


@pytest.mark.parametrize("rule", RULES)
def test_no_front_end_names_a_rule_of_the_session_module(rule):
    """EC2: "`nlp_orchestrator.py`, `ui/` and `ui_nice/` do not name any of"."""
    assert _naming(rule, allowed=["ui/core/box_picker.py"] if rule == "generate_job_id" else ()) == []


@pytest.mark.parametrize("field", ["pending_changed_params", "last_results"])
def test_no_front_end_assigns_the_sessions_state(field):
    """EC2: "and none assigns `pending_changed_params` or `last_results`"."""
    assigned = []
    for path in FRONT_ENDS:
        for node in ast.walk(_tree(path)):
            stored = isinstance(node, ast.Attribute) and node.attr == field and isinstance(node.ctx, ast.Store)
            set_by_name = (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "setattr"
                           and len(node.args) > 1 and getattr(node.args[1], "value", None) == field)
            if stored or set_by_name:
                assigned.append(f"{_name(path)}:{node.lineno}")
    assert assigned == []


def test_both_front_ends_read_geometry_through_the_one_reader():
    """EC8: "through `common.pdb_geometry.read_protein_geometry`; neither calls
    `compute_protein_center_and_box`"."""
    assert _naming("compute_protein_center_and_box") == []
    imported = [_name(path) for path in (CLI, REPO / "ui" / "core" / "box_picker.py")
                for node in ast.walk(_tree(path)) if isinstance(node, ast.ImportFrom)
                and node.module == "common.pdb_geometry" and "read_protein_geometry" in [a.name for a in node.names]]
    assert imported == ["nlp_orchestrator.py", "ui/core/box_picker.py"]


def test_the_cli_defines_only_what_the_design_lists():
    """EC9: "defines no function or class outside the list in "Public interface""."""
    tree = _tree(CLI)
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    methods = {id(n) for c in ast.walk(tree) if isinstance(c, ast.ClassDef) for n in c.body}
    defined = {n.name for n in ast.walk(tree) if isinstance(n, kinds) and id(n) not in methods}

    assert defined - CLI_MAY_DEFINE == set()


def test_the_cli_has_at_most_1760_lines():
    """EC9."""
    assert len(CLI.read_text(encoding="utf-8").splitlines()) <= 1760


def test_the_cli_imports_no_private_name_but_the_two_allowed():
    """EC9, R3-27: "imports no underscore name but"."""
    private = {alias.name for node in ast.walk(_tree(CLI)) if isinstance(node, (ast.Import, ast.ImportFrom))
               for alias in node.names
               if any(part.startswith("_") for part in alias.name.split("."))
               and getattr(node, "module", None) != "__future__"}
    assert private <= {"_llm_split_command_sequence", "_deterministic_intent"}


def test_the_ratchet_holds_no_exception_but_the_four():
    """EC10: any subset of the four, as later stages remove them."""
    config = configparser.ConfigParser()
    assert config.read(REPO / ".importlinter", encoding="utf-8"), ".importlinter was not read"
    exceptions = {line.strip() for section in config.sections()
                  for line in config.get(section, "ignore_imports", fallback="").splitlines()
                  if "->" in line and not line.strip().startswith("#")}

    assert exceptions - {
        "ui.ollama_models -> services.llm_orchestrator.llm_adapters",
        "ui_nice.chat_drawer -> services.llm_orchestrator.workflow_llm_parser",
        "ui_nice.results_tab -> services.llm_orchestrator.interactive_session",
        "ui_nice.settings_dialog -> services.llm_orchestrator",
    } == set()


def test_the_gui_imports_neither_the_comparator_nor_the_planner():
    """EC10: "`ui_nice` imports neither module", nor their functions round the back."""
    offenders = []
    for path in sorted((REPO / "ui_nice").rglob("*.py")):
        for node in ast.walk(_tree(path)):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("services"):
                names = [(node.module or ""), *(f"{node.module}.{alias.name}" for alias in node.names)]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            else:
                continue
            offenders += [f"{_name(path)}: {n}" for n in names if n.rpartition(".")[2] in (
                "job_comparator", "rerun_planner", "compare_jobs", "describe_rerun_plan")]
    assert offenders == []


def test_ui_core_re_exports_the_two_functions():
    """Public interface: "Re-exports for `ui_nice`"."""
    from services.llm_orchestrator.job_comparator import compare_jobs
    from services.llm_orchestrator.rerun_planner import describe_rerun_plan
    from ui.core import run_control, sessions

    assert sessions.compare_jobs is compare_jobs and run_control.describe_rerun_plan is describe_rerun_plan
