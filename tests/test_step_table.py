"""The step table: the services-list rule (`check_services_list`) over small hand-made tables.

    python3 -m pytest tests/test_step_table.py -p no:cacheprovider
"""

from __future__ import annotations

import pytest

from services.llm_orchestrator.step_table import ServicesListError, Step, check_services_list


def _row(name, upstream=(), **kwargs):
    return Step(name=name, run=lambda _context: {}, upstream=frozenset(upstream), **kwargs)


#: a -> b -> c, and d independent.
CHAIN = (_row("a"), _row("b", {"a"}), _row("c", {"b"}), _row("d"))


def test_a_list_leaving_out_a_dependent_with_an_earlier_result_is_refused():
    with pytest.raises(ServicesListError) as raised:
        check_services_list(["a", "b"], {"a", "b", "c"}, CHAIN)

    assert raised.value.services == ("a", "b")
    assert raised.value.stale == ("c",)


def test_a_dependent_without_an_earlier_result_does_not_go_stale():
    assert check_services_list(["a"], {"a", "d"}, CHAIN) is None


def test_staleness_follows_dependents_transitively_in_table_order():
    with pytest.raises(ServicesListError) as raised:
        check_services_list(["a"], {"c", "b"}, CHAIN)

    assert raised.value.stale == ("b", "c")


def test_a_row_whose_rerun_keeps_its_dependents_makes_nothing_stale():
    table = (_row("a", rerun_keeps_dependents=True), *CHAIN[1:])

    assert check_services_list(["a"], {"a", "b", "c"}, table) is None


def test_an_unknown_name_is_refused_even_over_a_fresh_job():
    with pytest.raises(ServicesListError) as raised:
        check_services_list(["a", "A"], set(), CHAIN)

    assert raised.value.stale == ()
    assert "'A'" in str(raised.value)


def test_the_unknown_name_message_names_only_the_unknown_names():
    with pytest.raises(ServicesListError) as raised:
        check_services_list(["x", "a", "y"], set(), CHAIN)

    assert str(raised.value) == "services ['x', 'a', 'y'] name no Step of the Workflow: 'x', 'y'"


def test_the_stale_message_names_the_stale_steps_in_table_order():
    with pytest.raises(ServicesListError) as raised:
        check_services_list(["a"], {"b", "c"}, CHAIN)

    assert str(raised.value) == "services ['a'] would leave the earlier results of b, c stale; list them too"


def test_an_upstream_name_outside_the_table_makes_nothing_stale():
    table = (_row("a"), _row("b", {"a", "elsewhere"}))

    assert check_services_list(["a", "b"], {"a", "b"}, table) is None


def test_summarise_sets_the_closing_line_and_the_log_detail():
    from pathlib import Path

    from services.llm_orchestrator.step_table import StepContext

    context = StepContext(job_dir=Path("."), parameters={}, results={}, tools=None)
    context.summarise("Done", "done in detail")

    assert (context.summary, context.log_detail) == ("Done", "done in detail")
