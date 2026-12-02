"""The Comparison view's cross-preparation warning (`ui.results`).

Host tier: `comparison_preparation_warning` is pure text, so it needs neither pandas nor
NiceGUI. Its rendering into the table and into the GUI is checked in the GUI tier
(`tests/acceptance/2/test_stage2_comparison_warning.py`).

The warning exists because the receptor fix changed every affinity the platform produces
(CF-3): two runs prepared by different pipelines may not be read side by side as if their
numbers meant the same thing.
"""
from __future__ import annotations

import pytest

from ui.results import comparison_preparation_warning

V2 = {"version": 2, "method": "meeko_polymer", "charges": "amber"}
PRE = {"version": None, "method": "manual_rigid", "charges": None}
FALLBACK = {"version": 2, "method": "manual_rigid", "charges": "none"}


def _comparison(*preparation, jobs=None):
    built = {"jobs": jobs or [f"job_{i}" for i in range(len(preparation))]}
    if preparation != (None,):
        built["preparation"] = list(preparation)
    return built


class TestNoWarning:
    @pytest.mark.parametrize(
        "built",
        [
            _comparison(V2, V2),
            _comparison(PRE, PRE),
            _comparison(V2),
            _comparison(None),
            {},
        ],
        ids=["both-v2", "both-pre-stage", "single-job", "no-preparation-key", "empty"],
    )
    def test_a_uniform_or_unknown_comparison_is_not_warned_about(self, built):
        assert comparison_preparation_warning(built) is None

    def test_three_identical_runs_are_not_warned_about(self):
        assert comparison_preparation_warning(_comparison(V2, V2, V2)) is None


class TestWarning:
    def test_a_pre_stage_run_beside_a_post_stage_run_is_warned_about(self):
        warning = comparison_preparation_warning(_comparison(V2, PRE))

        assert warning is not None
        assert "preparation" in warning.lower()
        assert "not comparable" in warning.lower()

    def test_the_warning_names_each_job_and_what_prepared_it(self):
        warning = comparison_preparation_warning(
            _comparison(V2, PRE, jobs=["today", "last march"])
        )

        assert "today" in warning
        assert "last march" in warning
        assert "meeko_polymer" in warning
        assert "manual_rigid" in warning

    def test_two_version_two_runs_still_differ_when_one_fell_back(self):
        """Same version, but one receptor has no real charges, so the numbers differ in
        kind rather than in degree."""
        warning = comparison_preparation_warning(_comparison(V2, FALLBACK))

        assert warning is not None
        assert "manual_rigid" in warning

    def test_a_missing_entry_is_described_rather_than_crashing(self):
        warning = comparison_preparation_warning(_comparison(V2, None))

        assert warning is not None

    def test_the_warning_is_plain_text_for_the_caller_to_escape(self):
        """`build_comparison_html` escapes it; the GUI label escapes it itself. The
        function must not pre-escape, or the GUI would show entities."""
        warning = comparison_preparation_warning(
            _comparison(V2, {"version": 1, "method": "<b>x</b>", "charges": None})
        )

        assert "<b>x</b>" in warning
        assert "&lt;" not in warning


class TestTheExactText:
    """Mutation testing showed the substring assertions above let the wording drift: the
    words a reader relies on are pinned here in full."""

    def test_the_whole_sentence_for_a_mixed_pair(self):
        warning = comparison_preparation_warning(
            _comparison(V2, PRE, jobs=["today", "march"])
        )

        assert warning == (
            "\u26a0 These runs used different receptor preparations, so their affinities "
            "are not comparable: today — version 2 (meeko_polymer, amber); "
            "march — before versioning (manual_rigid, no charges)."
        )

    def test_a_fallback_run_is_described_as_having_no_charges(self):
        warning = comparison_preparation_warning(_comparison(V2, FALLBACK, jobs=["a", "b"]))

        assert "b — version 2 (manual_rigid, none)" in warning

    def test_a_missing_entry_is_described_as_unknown(self):
        warning = comparison_preparation_warning(_comparison(V2, None, jobs=["a", "b"]))

        assert "b — before versioning (unknown method, no charges)" in warning

    def test_jobs_are_paired_with_their_own_preparation_in_order(self):
        warning = comparison_preparation_warning(_comparison(PRE, V2, jobs=["first", "second"]))

        assert warning.index("first — before versioning") < warning.index("second — version 2")
