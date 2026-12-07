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
LIGAND_V2 = {"version": 2, "method": "meeko", "charges": "gasteiger",
             "ph_method": "dimorphite-dl"}
LIGAND_PRE = {"version": None, "method": "meeko", "charges": None, "ph_method": None}


def with_ligand(receptor, ligand):
    """One `preparation` entry: the receptor's keys flat, the ligand's nested."""
    return {**receptor, "ligand": ligand}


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
            "⚠ These runs used different receptor preparations, so their affinities "
            "are not comparable: today — receptor version 2 (meeko_polymer, amber); "
            "march — receptor before versioning (manual_rigid, no charges)."
        )

    def test_a_fallback_run_is_described_as_having_no_charges(self):
        warning = comparison_preparation_warning(_comparison(V2, FALLBACK, jobs=["a", "b"]))

        assert "b — receptor version 2 (manual_rigid, none)" in warning

    def test_a_missing_entry_is_described_as_unknown(self):
        warning = comparison_preparation_warning(_comparison(V2, None, jobs=["a", "b"]))

        assert "b — receptor before versioning (unknown method, no charges)" in warning

    def test_jobs_are_paired_with_their_own_preparation_in_order(self):
        warning = comparison_preparation_warning(_comparison(PRE, V2, jobs=["first", "second"]))

        assert warning.index("first — receptor before versioning") < warning.index(
            "second — receptor version 2"
        )


class TestTheSideThatDiffers:
    """The warning names the side, because "the ligands were protonated differently" and
    "the receptor was built differently" send a reader to different places. A comparison
    built before this stage carries no `ligand` key at all, so the receptor case must keep
    reading exactly as it did."""

    def test_a_ligand_only_difference_names_the_ligand_and_not_the_receptor(self):
        warning = comparison_preparation_warning(
            _comparison(with_ligand(V2, LIGAND_V2), with_ligand(V2, LIGAND_PRE),
                        jobs=["today", "march"])
        )

        assert warning == (
            "⚠ These runs used different ligand preparations, so their affinities "
            "are not comparable: today — ligand version 2 (meeko, gasteiger, "
            "dimorphite-dl); march — ligand before versioning (meeko, no charges)."
        )

    def test_the_ph_method_is_part_of_what_the_ligand_side_reports(self):
        """The same ligand at pH 2.0 and at pH 7.4 docks as two different molecules, so a
        run that applied no pH is not comparable with one that did."""
        no_ph = dict(LIGAND_V2, ph_method=None)
        warning = comparison_preparation_warning(
            _comparison(with_ligand(V2, LIGAND_V2), with_ligand(V2, no_ph), jobs=["a", "b"])
        )

        assert warning
        assert "a — ligand version 2 (meeko, gasteiger, dimorphite-dl)" in warning
        assert "b — ligand version 2 (meeko, gasteiger)" in warning

    def test_both_sides_differing_names_both(self):
        warning = comparison_preparation_warning(
            _comparison(with_ligand(V2, LIGAND_V2), with_ligand(PRE, LIGAND_PRE),
                        jobs=["a", "b"])
        )

        assert "different receptor and ligand preparations" in warning
        assert "a — receptor version 2 (meeko_polymer, amber), ligand version 2" in warning

    def test_two_runs_of_this_pipeline_are_not_warned_about(self):
        entry = with_ligand(V2, LIGAND_V2)

        assert comparison_preparation_warning(_comparison(entry, dict(entry))) is None

    def test_a_comparison_with_no_ligand_side_at_all_is_still_uniform(self):
        """Every comparison built before this stage: the lookup must not read a missing
        ligand key as a difference."""
        assert comparison_preparation_warning(_comparison(V2, dict(V2))) is None


class TestSurvivorsMutationTestingFound:
    """Mutation testing at the close of Stage 3 found four survivors in this module's two
    lookups; each one is a path no test reached."""

    def test_a_ligand_value_that_is_not_a_dict_is_no_difference(self):
        """`_ligand_side`'s `isinstance` guard, which a mutant could drop and keep every
        test green. A `preparation` entry is data off a job folder on disk, so `ligand`
        can be any JSON value; two entries that differ only in a malformed one must not
        fabricate a ligand warning, because neither names a preparation."""
        first = {**V2, "ligand": "v2"}
        second = {**V2, "ligand": "pre"}

        assert comparison_preparation_warning(_comparison(first, second)) is None

    def test_jobs_are_named_job_one_and_job_two_when_the_comparison_has_no_names(self):
        """The `jobs` fallback: three mutants of its index arithmetic survived, because
        every test passed a `jobs` list. `build_comparison_dataframe` requires the key, but
        this function is called with hand-built dicts (`tests/test_ui_comparison.py`), so
        the fallback is reachable and has to number from 1, as a reader would count."""
        built = _comparison(V2, PRE)
        del built["jobs"]

        warning = comparison_preparation_warning(built)

        assert "job 1 — receptor version 2" in warning, warning
        assert "job 2 — receptor before versioning" in warning, warning
        assert "job 0" not in warning and "job 3" not in warning, warning

    def test_the_whole_warning(self):
        acid = with_ligand({**V2, "ph": 6.5}, {**LIGAND_V2, "ph": 6.5})
        none = with_ligand(V2, LIGAND_PRE)

        assert comparison_preparation_warning(_comparison(acid, none, jobs=["acid", "old"])) == (
            "⚠ These runs used different receptor and ligand preparations, so their affinities are not comparable: "
            "acid — receptor version 2 (meeko_polymer, amber, pH 6.5), "
            "ligand version 2 (meeko, gasteiger, dimorphite-dl, pH 6.5); "
            "old — receptor version 2 (meeko_polymer, amber), ligand before versioning (meeko, no charges)."
        )
