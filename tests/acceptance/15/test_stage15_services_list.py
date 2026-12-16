"""Stage 15, EC3: the merge refuses a stale services list.

`check_services_list` on its own (the rule, its dependency closure, the download exemption,
unknown names, every list `compute_rerun_steps` returns), and `execute_workflow` over a Job that
already has results (refused before any Step runs and before anything in the Job folder changes)
and over a fresh Job (accepted). Hermetic: `harness.orchestrator` on `harness.fake_tools`.

The rule, from the stage file: a list over a Job with earlier results is refused when it names a
Step but leaves out a later Step that depends on it and holds an earlier result; dependency
`prepare_ligands` -> `dock`, `prepare_protein` -> `dock`, `dock` -> `visualize`, transitively; the
download Step is exempt.

    python3 -m pytest tests/acceptance/15/test_stage15_services_list.py -p no:cacheprovider
"""

from __future__ import annotations

import itertools
import threading

import pytest
from stage15_support import JOB, PARAMETERS, STEPS, World, run, snapshot

from tests import harness

pytestmark = pytest.mark.acceptance

ALL = tuple(STEPS)

#: (services, earlier results, the Steps that would go stale), hand-derived from the rule.
REFUSED = {
    "dock_without_visualize": (["dock"], ALL, {"visualize"}),
    "ligands_alone": (["prepare_ligands"], ALL, {"dock", "visualize"}),
    "protein_alone": (["prepare_protein"], ALL, {"dock", "visualize"}),
    "ligands_and_dock": (["prepare_ligands", "dock"], ALL, {"visualize"}),
    "download_and_protein": (["get_input_files", "prepare_protein"], ALL, {"dock", "visualize"}),
    "protein_and_visualize": (["prepare_protein", "visualize"], ALL, {"dock"}),
    "dock_with_only_visualize_earlier": (["dock"], ("visualize",), {"visualize"}),
    "ligands_with_only_visualize_earlier": (["prepare_ligands"], ("get_input_files", "visualize"), {"visualize"}),
}

#: (services, earlier results): lists the rule accepts.
ACCEPTED = {
    "every_step": (list(ALL), ALL),
    "redock": (["dock", "visualize"], ALL),
    "visualize_alone": (["visualize"], ALL),
    "download_alone_is_exempt": (["get_input_files"], ALL),
    "download_and_ligands_then_on": (["get_input_files", "prepare_ligands", "dock", "visualize"], ALL),
    "protein_then_on": (["prepare_protein", "dock", "visualize"], ALL),
    "dock_when_visualize_has_no_result": (["dock"], ("get_input_files", "prepare_ligands", "prepare_protein", "dock")),
    "ligands_when_nothing_later_has_a_result": (["prepare_ligands"], ("get_input_files", "prepare_ligands")),
}


def _rule():
    from services.llm_orchestrator.step_table import ServicesListError, check_services_list

    return check_services_list, ServicesListError


# ---------------------------------------------------------------------------
# The rule
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("case", list(REFUSED))
def test_a_list_that_would_leave_a_later_result_stale_is_refused(case):
    """EC3: refused "for a services list that names a Step but leaves out a later Step that
    depends on it and holds an earlier result"; `ServicesListError` carries the list and the
    stale Steps."""
    check_services_list, ServicesListError = _rule()
    services, earlier, stale = REFUSED[case]

    with pytest.raises(ServicesListError) as raised:
        check_services_list(services, earlier)

    assert isinstance(raised.value, ValueError)
    assert raised.value.services == tuple(services)
    assert isinstance(raised.value.stale, tuple) and set(raised.value.stale) == stale


@pytest.mark.parametrize("case", list(ACCEPTED))
def test_a_list_that_leaves_nothing_stale_is_accepted(case):
    check_services_list, _ = _rule()
    services, earlier = ACCEPTED[case]

    assert check_services_list(services, earlier) is None


def test_the_refusal_names_the_list_and_the_stale_steps():
    """EC3: "the message names the list and the Steps that would go stale"."""
    check_services_list, ServicesListError = _rule()

    with pytest.raises(ServicesListError) as raised:
        check_services_list(["get_input_files", "prepare_ligands"], ALL)

    message = str(raised.value)
    for name in ("get_input_files", "prepare_ligands", "dock", "visualize"):
        assert name in message, message


@pytest.mark.parametrize("earlier", [ALL, ()], ids=["job_with_results", "fresh_job"])
@pytest.mark.parametrize("services", [["fold"], ["dock", "visualize", "fold"], ["Dock", "visualize"]])
def test_a_name_not_in_the_table_is_refused_over_any_job(services, earlier):
    """EC3: "A name not in the table is refused over any Job, with or without earlier results"."""
    check_services_list, ServicesListError = _rule()
    unknown = [name for name in services if name not in ALL]

    with pytest.raises(ServicesListError) as raised:
        check_services_list(services, earlier)

    assert raised.value.services == tuple(services)
    for name in unknown:
        assert name in str(raised.value)


def test_the_rule_follows_the_tables_upstream_sets_transitively():
    """Public interface: `Step.upstream` is "the Steps whose earlier result it consumes, for EC3's
    rule", and `check_services_list` takes the table — a row added below `visualize` goes stale
    with it."""
    from services.llm_orchestrator.step_table import DEFAULT_STEPS, Step

    check_services_list, ServicesListError = _rule()
    table = (*DEFAULT_STEPS, Step(name="report", run=lambda _context: {}, upstream=frozenset({"visualize"})))
    earlier = (*ALL, "report")

    with pytest.raises(ServicesListError) as raised:
        check_services_list(["dock"], earlier, table)
    assert set(raised.value.stale) == {"visualize", "report"}

    with pytest.raises(ServicesListError) as raised:
        check_services_list(["dock", "visualize"], earlier, table)
    assert set(raised.value.stale) == {"report"}

    assert check_services_list(["dock", "visualize", "report"], earlier, table) is None
    assert check_services_list(["dock", "visualize"], ALL, table) is None


def _distinct_invalidations():
    from services.llm_orchestrator.workflow_definition import PARAM_INVALIDATION_MAP

    first_key = {}
    for key, steps in PARAM_INVALIDATION_MAP.items():
        first_key.setdefault(frozenset(steps), key)
    return sorted(first_key.values())


def test_every_list_compute_rerun_steps_returns_is_accepted_over_a_job_with_every_result():
    """EC3: "Every list that `compute_rerun_steps` returns, for every non-empty subset of the keys of
    `PARAM_INVALIDATION_MAP`, is accepted". `compute_rerun_steps` returns the Workflow-ordered union
    of the keys' invalidation sets, so the keys' subsets give exactly the unions of the subsets of
    the distinct sets: one key per distinct set, all their non-empty combinations. Checked with and
    without `original_services`, over a Job holding every Step's result (the strictest case)."""
    from services.llm_orchestrator.rerun_planner import compute_rerun_steps
    from services.llm_orchestrator.workflow_definition import PARAM_INVALIDATION_MAP

    check_services_list, _ = _rule()
    keys = _distinct_invalidations()
    assert {frozenset(PARAM_INVALIDATION_MAP[k]) for k in keys} == {frozenset(v) for v in PARAM_INVALIDATION_MAP.values()}

    checked = set()
    for size in range(1, len(keys) + 1):
        for chosen in itertools.combinations(keys, size):
            for original in (None, list(ALL)):
                services = compute_rerun_steps(set(chosen), original_services=original)
                check_services_list(services, ALL)
                checked.add(tuple(services))
    assert ("dock", "visualize") in checked and tuple(ALL) in checked


def test_any_list_of_known_steps_is_accepted_over_a_job_with_no_earlier_results():
    """EC3: "so is any list over a Job with no earlier results (the GUI's first run, the box
    picker's preparation run, an LLM-chosen list) whose names are all in the table" — every
    non-empty subset of the Steps, in Workflow order and reversed."""
    check_services_list, _ = _rule()

    for size in range(1, len(ALL) + 1):
        for chosen in itertools.combinations(ALL, size):
            assert check_services_list(list(chosen), ()) is None
            assert check_services_list(list(reversed(chosen)), []) is None


# ---------------------------------------------------------------------------
# Through execute_workflow
# ---------------------------------------------------------------------------

def _job_with_every_result(root):
    first = run(root, World())
    assert first.returned["status"] == "completed", first.returned["errors"]
    return first.state_manager


@pytest.mark.parametrize("services", [["dock"], ["prepare_ligands"], ["prepare_protein", "dock"], ["fold"]])
def test_execute_workflow_refuses_a_stale_list_before_any_step_and_before_the_job_folder_changes(
        tmp_path, services):
    """EC3: "`execute_workflow` raises `ServicesListError` (before any Step runs and before anything
    in the Job folder changes)"."""
    from services.llm_orchestrator.orchestrator import VERBOSITY_LOW

    _, ServicesListError = _rule()
    state_manager = _job_with_every_result(tmp_path)
    job = tmp_path / JOB
    before = snapshot(job)
    tools, messages = harness.fake_tools(World().handlers()), []
    orchestrator = harness.orchestrator(tmp_path, tools, verbosity=VERBOSITY_LOW, on_message=messages.append)

    with pytest.raises(ServicesListError) as raised:
        orchestrator.execute_workflow({"services": list(services), "parameters": dict(PARAMETERS)},
                                      job_id=JOB, state_manager=state_manager, cancel_event=threading.Event())

    assert raised.value.services == tuple(services)
    assert tools.calls == []
    assert messages == []
    assert snapshot(job) == before


def test_execute_workflow_refuses_a_stale_list_without_a_state_manager_too(tmp_path):
    """EC3: the Job's earlier results decide, whether or not the call brings a Revision history."""
    _, ServicesListError = _rule()
    _job_with_every_result(tmp_path)
    before = snapshot(tmp_path / JOB)
    tools = harness.fake_tools(World().handlers())

    with pytest.raises(ServicesListError):
        harness.orchestrator(tmp_path, tools, on_message=lambda _m: None).execute_workflow(
            {"services": ["dock"], "parameters": dict(PARAMETERS)}, job_id=JOB)

    assert tools.calls == [] and snapshot(tmp_path / JOB) == before


def _single_key_plans():
    from services.llm_orchestrator.rerun_planner import compute_rerun_steps

    return sorted({tuple(compute_rerun_steps({key})) for key in _distinct_invalidations()})


@pytest.mark.parametrize("plan", _single_key_plans(), ids="+".join)
def test_execute_workflow_runs_a_planned_rerun_over_a_job_with_every_result(tmp_path, plan):
    """EC3: a list `compute_rerun_steps` returns runs over a Job with results, and is merged."""
    state_manager = _job_with_every_result(tmp_path)

    outcome = run(tmp_path, World(), services=list(plan), state_manager=state_manager)

    assert outcome.returned["status"] == "completed", outcome.returned["errors"]
    assert outcome.on_disk["services_executed"] == STEPS
    assert state_manager.list_runs()[-1]["services_executed"] == list(plan)


@pytest.mark.parametrize("services", [["dock"], ["visualize", "dock"], ["get_input_files", "prepare_protein"],
                                      ["prepare_ligands"]])
def test_execute_workflow_accepts_any_list_over_a_fresh_job(tmp_path, services):
    """EC3: "any list over a Job with no earlier results ... whose names are all in the table" is
    accepted: the call returns a result (a Step whose inputs are missing fails the run, as before)
    and raises no `ServicesListError`."""
    outcome = run(tmp_path, World(), services=services)

    assert outcome.returned["status"] in ("completed", "failed")
    assert outcome.on_disk is not None and outcome.on_disk["job_id"] == JOB


def test_execute_workflow_refuses_an_unknown_name_over_a_fresh_job_before_anything_changes(tmp_path):
    """EC3: a name not in the table is refused "with or without earlier results", the same way:
    before any Step runs and before anything in the Job folder changes."""
    from stage15_support import new_state_manager

    _, ServicesListError = _rule()
    state_manager = new_state_manager(tmp_path, PARAMETERS)
    job = tmp_path / JOB
    before = snapshot(job)
    tools = harness.fake_tools(World().handlers())

    with pytest.raises(ServicesListError) as raised:
        harness.orchestrator(tmp_path, tools, on_message=lambda _m: None).execute_workflow(
            {"services": ["get_input_files", "fold"], "parameters": dict(PARAMETERS)},
            job_id=JOB, state_manager=state_manager)

    assert "fold" in str(raised.value)
    assert tools.calls == []
    assert snapshot(job) == before


@pytest.mark.parametrize("damage", ["missing", "corrupt"])
def test_a_missing_or_corrupt_results_file_counts_as_no_earlier_results(tmp_path, damage):
    """EC3: "A missing or corrupt `workflow_results.json` counts as no earlier results" — a list the
    rule would refuse over the first run's results (`["dock"]`, leaving visualize out) runs."""
    state_manager = _job_with_every_result(tmp_path)
    results_file = tmp_path / JOB / "workflow_results.json"
    if damage == "missing":
        results_file.unlink()
    else:
        results_file.write_text('{"status": "completed", "results": {"dock": ', encoding="utf-8")

    outcome = run(tmp_path, World(), services=["dock"], state_manager=state_manager)

    assert outcome.returned["status"] == "completed", outcome.returned["errors"]
    assert outcome.on_disk["services_executed"] == ["dock"]
    assert state_manager.list_runs()[-1]["services_executed"] == ["dock"]
