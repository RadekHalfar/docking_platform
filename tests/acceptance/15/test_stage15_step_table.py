"""Stage 15: the step table and the one loop that runs it (EC2, EC4, EC5).

Hermetic: `execute_workflow` on the orchestrator from `harness.orchestrator`, its Tool calls going
to `harness.fake_tools` with the characterisation's scripted replies (`char15_support.World`);
the source checks read `services/llm_orchestrator/orchestrator.py` with `ast`.

    python3 -m pytest tests/acceptance/15/test_stage15_step_table.py -p no:cacheprovider
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import threading
from pathlib import Path

import pytest
from stage15_support import (
    JOB,
    ORCHESTRATOR,
    PACKAGE,
    STEPS,
    World,
    checkpoints,
    defined_names,
    method,
    modules_defining,
    run,
    runs,
    string_constants,
    tree,
)

pytestmark = pytest.mark.acceptance

SIXTH = "sixth"
SIXTH_RESULT = {"status": "ok", "sixth_ran": True}


def _table_with_a_sixth_row(world: World, seen: list):
    """The default table plus a sixth row whose work only records that it ran (and what it got)."""
    from services.llm_orchestrator.step_table import DEFAULT_STEPS, Step

    def sixth(context):
        world.events.append(SIXTH)
        seen.append(context)
        return dict(SIXTH_RESULT)

    return (*DEFAULT_STEPS, Step(name=SIXTH, run=sixth, upstream=frozenset({"visualize"})))


# ---------------------------------------------------------------------------
# EC2: one Stop guard
# ---------------------------------------------------------------------------

def test_a_stop_during_the_fifth_step_keeps_a_sixth_row_from_running(tmp_path):
    """EC2: "With the Stop requested during the fifth Step, the sixth row's work is not called and
    the run ends `cancelled`"."""
    world, seen, stop = World(), [], threading.Event()
    world.before["convert_docked_poses"] = stop.set
    table = _table_with_a_sixth_row(world, seen)

    outcome = run(tmp_path, world, services=[*STEPS, SIXTH], steps=table, cancel_event=stop)

    assert seen == [] and SIXTH not in world.events
    assert outcome.returned["status"] == "cancelled", outcome.returned["errors"]
    assert outcome.on_disk["status"] == "cancelled"
    assert outcome.on_disk["services_executed"] == STEPS
    assert SIXTH not in outcome.on_disk["results"]
    assert [step for _, _, step in checkpoints(outcome.state_manager)][-1] == "visualize"
    assert runs(outcome.state_manager) == [("cancelled", [*STEPS, SIXTH], STEPS)]


def test_without_a_stop_a_sixth_row_runs_after_visualize_and_is_recorded(tmp_path):
    """EC2: "with no Stop, the sixth row runs after `visualize`, its result appears under its name
    in `workflow_results.json`, its name is in `services_executed`, and a checkpoint for it is
    written"."""
    world, seen = World(), []
    table = _table_with_a_sixth_row(world, seen)

    outcome = run(tmp_path, world, services=[*STEPS, SIXTH], steps=table)

    assert outcome.returned["status"] == "completed", outcome.returned["errors"]
    assert world.events[-2:] == ["convert_docked_poses", SIXTH] and world.events.count(SIXTH) == 1
    assert outcome.on_disk["results"][SIXTH]["sixth_ran"] is True
    assert outcome.on_disk["services_executed"] == [*STEPS, SIXTH]
    revisions = checkpoints(outcome.state_manager)
    assert revisions[-1][1:] == ("state_update", SIXTH), revisions
    assert [step for _, kind, step in revisions if kind == "state_update"] == [*STEPS, SIXTH]
    assert runs(outcome.state_manager) == [("completed", [*STEPS, SIXTH], [*STEPS, SIXTH])]


def test_a_rows_work_gets_the_job_folder_the_parameters_this_runs_results_and_the_tools(tmp_path):
    """Public interface, `StepContext`: `job_dir`, `parameters` (reloaded before the Step),
    `results` (this run's so far, by Step name) and `tools`."""
    world, seen = World(), []
    table = _table_with_a_sixth_row(world, seen)

    outcome = run(tmp_path, world, services=[*STEPS, SIXTH], steps=table)

    (context,) = seen
    assert Path(context.job_dir).resolve() == (tmp_path / JOB).resolve()
    assert context.parameters["protein_id"] == "1HSG" and context.parameters["ligand_ids"] == ["MK1", "ATP"]
    assert set(context.results) == set(STEPS)
    assert context.results["visualize"]["reply"] == "convert_docked_poses#1"
    assert context.results["dock"]["reply"] == "run_docking#1"
    assert context.tools is outcome.tools


def test_a_rows_work_sees_parameters_changed_since_the_run_began(tmp_path):
    """Public interface: `parameters` are "reloaded before the Step"."""
    world, seen = World(), []
    table = _table_with_a_sixth_row(world, seen)
    from stage15_support import PARAMETERS, new_state_manager

    state_manager = new_state_manager(tmp_path, PARAMETERS)
    world.before["convert_docked_poses"] = lambda: state_manager.save_parameters_checkpoint(
        {**PARAMETERS, "exhaustiveness": 32}, source="test")

    run(tmp_path, world, services=[*STEPS, SIXTH], steps=table, state_manager=state_manager)

    (context,) = seen
    assert context.parameters["exhaustiveness"] == 32


# ---------------------------------------------------------------------------
# EC4: a small runner; the rows carry the Steps' work
# ---------------------------------------------------------------------------

def test_default_steps_are_five_rows_named_as_the_workflow_steps_in_order():
    """EC4 and the public interface: "`DEFAULT_STEPS`: five rows whose names equal
    `WORKFLOW_STEPS`, in that order"."""
    from services.llm_orchestrator.step_table import DEFAULT_STEPS, Step
    from services.llm_orchestrator.workflow_definition import WORKFLOW_STEPS

    assert isinstance(DEFAULT_STEPS, tuple)
    assert [row.name for row in DEFAULT_STEPS] == list(WORKFLOW_STEPS)
    for row in DEFAULT_STEPS:
        assert isinstance(row, Step) and callable(row.run) and isinstance(row.upstream, frozenset)
    with pytest.raises(dataclasses.FrozenInstanceError):
        DEFAULT_STEPS[0].name = "renamed"


def test_the_five_rows_carry_the_steps_work(tmp_path):
    """EC4: "the five rows of `DEFAULT_STEPS` carry the Steps' work" — with each row's work wrapped,
    every Step's Tool call is made inside its own row's work, once, in Workflow order."""
    from services.llm_orchestrator.step_table import DEFAULT_STEPS

    world, inside = World(), []

    def wrapped(row):
        def work(context):
            before = len(world.events)
            result = row.run(context)
            inside.append((row.name, world.events[before:]))
            return result
        return dataclasses.replace(row, run=work)

    outcome = run(tmp_path, world, steps=tuple(wrapped(row) for row in DEFAULT_STEPS))

    assert outcome.returned["status"] == "completed", outcome.returned["errors"]
    assert inside == [("get_input_files", ["download_structures"]), ("prepare_ligands", ["prepare_ligands"]),
                      ("prepare_protein", ["prepare_proteins"]), ("dock", ["run_docking"]),
                      ("visualize", ["convert_docked_poses"])]


def test_execute_workflow_keeps_its_signature():
    """EC4: "`execute_workflow` (signature unchanged)"."""
    from services.llm_orchestrator.orchestrator import WorkflowOrchestrator

    parameters = inspect.signature(WorkflowOrchestrator.execute_workflow).parameters
    assert [(p.name, p.default) for p in parameters.values()] == [
        ("self", inspect.Parameter.empty), ("workflow", inspect.Parameter.empty), ("job_id", None),
        ("state_manager", None), ("job_name", ""), ("cancel_event", None)]


def test_the_orchestrator_takes_a_step_table_defaulting_to_the_five_rows():
    """Public interface: `WorkflowOrchestrator(..., steps: Sequence[Step] = DEFAULT_STEPS)`."""
    from services.llm_orchestrator.orchestrator import WorkflowOrchestrator
    from services.llm_orchestrator.step_table import DEFAULT_STEPS

    parameter = inspect.signature(WorkflowOrchestrator).parameters["steps"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
    assert parameter.default is DEFAULT_STEPS


def test_execute_workflow_is_under_100_lines():
    """EC4: "is under 100 lines (counted by `ast`)" — from its `def` line to its last line."""
    node = method(ORCHESTRATOR, "WorkflowOrchestrator", "execute_workflow")

    assert node.end_lineno - node.lineno + 1 < 100, node.end_lineno - node.lineno + 1


def test_execute_workflow_names_no_step():
    """EC4: "contains no Step name as a string literal"."""
    from services.llm_orchestrator.workflow_definition import WORKFLOW_STEPS

    node = method(ORCHESTRATOR, "WorkflowOrchestrator", "execute_workflow")

    named = [(line, value) for line, value in string_constants(node) if value in WORKFLOW_STEPS]
    assert named == [], named


# ---------------------------------------------------------------------------
# EC5: R3-23's moves
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["_report_step", "_skipped_ligand_lines", "_copy_local_inputs"])
def test_the_retired_helpers_are_gone_from_the_orchestrator(name):
    """EC5: "`_report_step`, `_skipped_ligand_lines` and `_copy_local_inputs` no longer exist in
    `orchestrator.py`"."""
    import services.llm_orchestrator.orchestrator as orchestrator

    assert name not in defined_names(ORCHESTRATOR)
    assert not hasattr(orchestrator, name)
    assert not hasattr(orchestrator.WorkflowOrchestrator, name)


def test_the_input_renames_are_derived_beside_the_allocation_code():
    """EC5: "the `renamed_from` key is written only beside `allocate_ligand_inputs`" — spelled only
    in the module that defines `allocate_ligand_inputs`, outside the orchestrator class; the only
    other module that spells the key is its reader, `step_outcome`."""
    (allocation,) = modules_defining("allocate_ligand_inputs")
    builders = []
    for path in sorted(PACKAGE.glob("*.py")):
        if path.name == "step_outcome.py":
            continue
        module = tree(path)
        spelled = [line for line, value in string_constants(module) if value == "renamed_from"]
        if not spelled:
            continue
        builders.append(path.name)
        assert path == allocation, f"{path.name} spells renamed_from at {spelled}"
        for node in module.body:
            if isinstance(node, ast.ClassDef) and node.name == "WorkflowOrchestrator":
                inside = [line for line, value in string_constants(node) if value == "renamed_from"]
                assert inside == [], f"WorkflowOrchestrator builds renames at {inside}"
    assert set(builders) <= {allocation.name}, builders
