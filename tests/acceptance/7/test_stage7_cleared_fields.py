"""Stage 7, cleared fields (R0-7, R0-70): EC4 and EC5 at `ui/core`.

Hermetic: a plain `GuiSession`, recording bridges, a tmp `output_base`.

    python3 -m pytest tests/acceptance/7/test_stage7_cleared_fields.py -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage7_support import CAP, Factory, active_session, job_dirs, last_reply, new_state, rcsb_form, snapshot

from ui.core import form, run_control
from ui.core.form import apply_parsed_params
from ui.worker_cap import max_workers_for

pytestmark = pytest.mark.acceptance

#: (form key, value, the field label the error must name)
BAD_FIELDS = [
    ("param_center_y", "", "Center Y"),
    ("param_center_x", "ten", "Center X"),
    ("param_box_z", "", "Box Z"),
    ("param_box_x", "1,5", "Box X"),
    ("param_ph", "", "pH"),
    ("param_ph", "neutral", "pH"),
    ("param_exhaustiveness", "", "Exhaustiveness"),
    ("param_exhaustiveness", "8.5x", "Exhaustiveness"),
]


@pytest.fixture
def output_base(tmp_path):
    base = tmp_path / "out"
    base.mkdir()
    return base


@pytest.fixture
def factory():
    return Factory()


# ---------------------------------------------------------------------------
# An all-empty Docking box group
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("group", "keys"), [
    ("center", ("param_center_x", "param_center_y", "param_center_z")),
    ("box_size", ("param_box_x", "param_box_y", "param_box_z")),
])
def test_an_emptied_docking_box_group_is_removed_and_run_is_refused_naming_it(output_base, factory, group, keys):
    """EC4: "If all three Center fields (or all three Box size fields) are empty, `center` (or
    `box_size`) is removed from the Parameters, and Run is refused naming `center` (`box_size`) as
    missing." The earlier value (here from a chat message) is not kept."""
    state = new_state()
    rcsb_form(state)
    apply_parsed_params(state, {"center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]})
    for key in keys:
        state.form[key] = ""

    assert group not in form.collect_form_params(state)
    outcome = run_control.run_docking(state, output_base, factory)

    assert factory.started == []
    assert job_dirs(output_base) == []
    assert group not in state.params
    said = (outcome.error or "") + "\n" + last_reply(state)
    assert group in said


@pytest.mark.parametrize(("group", "keys"), [
    ("center", ("param_center_x", "param_center_y", "param_center_z")),
    ("box_size", ("param_box_x", "param_box_y", "param_box_z")),
])
def test_an_emptied_docking_box_group_in_a_redock_is_refused_and_writes_nothing(output_base, factory, group, keys):
    """EC4: the all-empty rule "holds for … the redock plan", and "A refusal starts no bridge, writes
    no checkpoint or draft … That includes an all-empty group in a redock: the plan checks for
    missing Parameters before it checkpoints"."""
    state = new_state()
    state_manager = active_session(state, output_base, factory)
    revisions = len(state_manager.list_revisions())
    made = len(factory.made)
    for key in keys:
        state.form[key] = ""

    outcome = run_control.run_docking(state, output_base, factory)

    assert len(factory.made) == made
    assert state.pending_rerun is None
    assert len(state_manager.list_revisions()) == revisions
    assert state_manager.load_draft_parameters() is None
    assert group not in state.params
    assert group in (outcome.error or "") + "\n" + last_reply(state)


# ---------------------------------------------------------------------------
# A partly filled or unparsable field
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("key", "value", "label"), BAD_FIELDS)
def test_collect_form_params_raises_a_form_error_naming_the_field(key, value, label):
    """EC4: a partly filled or unparsable Docking box field, or an empty or unparsable pH or
    Exhaustiveness field, is a `FormError` (a `ValueError`) naming the field's label."""
    from ui.core.form import FormError

    state = new_state()
    rcsb_form(state)
    state.form[key] = value

    with pytest.raises(FormError) as raised:
        form.collect_form_params(state)

    assert isinstance(raised.value, ValueError)
    assert raised.value.field == label
    assert str(raised.value).startswith(label)


@pytest.mark.parametrize(("key", "value", "label"), BAD_FIELDS)
def test_run_is_refused_naming_the_field_and_changes_nothing(output_base, factory, key, value, label):
    """EC4: Run returns an `Outcome.error` naming the field; "A refusal starts no bridge, writes no
    checkpoint or draft, and leaves `state.params` unchanged"."""
    state = new_state()
    rcsb_form(state)
    apply_parsed_params(state, {"center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0], "ph": 7.0,
                                "exhaustiveness": 16})
    before = snapshot(state)
    state.form[key] = value

    outcome = run_control.run_docking(state, output_base, factory)

    assert outcome.error and label in outcome.error
    assert factory.made == []
    assert job_dirs(output_base) == []
    assert state.params == before
    assert state.job_id is None and not state.interactive_session.has_active_job()


@pytest.mark.parametrize(("key", "value", "label"), BAD_FIELDS)
def test_a_redock_plan_is_refused_naming_the_field_and_changes_nothing(output_base, factory, key, value, label):
    """EC4: the same for the redock plan: no checkpoint, no staged plan, no bridge."""
    state = new_state()
    state_manager = active_session(state, output_base, factory)
    revisions = len(state_manager.list_revisions())
    started = len(factory.made)
    before = snapshot(state)
    state.form[key] = value

    outcome = run_control.run_docking(state, output_base, factory)

    assert outcome.error and label in outcome.error
    assert len(factory.made) == started
    assert state.pending_rerun is None
    assert len(state_manager.list_revisions()) == revisions
    assert state_manager.load_draft_parameters() is None
    assert state.params == before


@pytest.mark.parametrize(("key", "value", "label"), BAD_FIELDS)
def test_save_session_is_refused_naming_the_field_and_writes_no_draft(output_base, factory, key, value, label):
    """EC4: the same for Save Session: no draft, `state.params` unchanged."""
    state = new_state()
    state_manager = active_session(state, output_base, factory)
    revisions = len(state_manager.list_revisions())
    before = snapshot(state)
    state.form[key] = value

    outcome = run_control.save_session(state)

    assert outcome.error and label in outcome.error
    assert state_manager.load_draft_parameters() is None
    assert len(state_manager.list_revisions()) == revisions
    assert state.params == before


# ---------------------------------------------------------------------------
# EC5
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value", [None, ""])
def test_max_workers_tolerates_an_empty_workers_field(value):
    """EC5: "`max_workers(state)` with `param_max_workers` set to None or `""` returns the bound
    without raising"."""
    state = new_state()
    state.form["param_max_workers"] = value

    assert form.max_workers(state) == max_workers_for(CAP, form.effective_cpu(state))
