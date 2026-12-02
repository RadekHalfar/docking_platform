"""The batch status rule of `prepare_proteins` (`services.protein_preparer.batch_status`).

Pure aggregation, so it runs on the host tier. The seam exists because the old rule was
`"ok" if len(results) > 0`, which reported `status: ok` for a batch where 9 of 10 receptors
failed, and reported success for a receptor that fell back to the hand-written writer.
"""
from __future__ import annotations

from services.protein_preparer import batch_status

POLYMER = {"conversion_method": "meeko_polymer"}
FALLBACK = {"conversion_method": "manual_rigid"}
AN_ERROR = {"protein": "/in/x.pdb", "error": "boom"}


class TestEverythingWorked:
    def test_one_receptor_on_the_polymer_path_is_ok(self):
        assert batch_status([POLYMER], [], total=1) == "ok"

    def test_every_receptor_on_the_polymer_path_is_ok(self):
        assert batch_status([POLYMER] * 10, [], total=10) == "ok"


class TestPartial:
    def test_nine_of_ten_failed_is_partial_not_ok(self):
        assert batch_status([POLYMER], [AN_ERROR] * 9, total=10) == "partial"

    def test_one_of_ten_failed_is_partial(self):
        assert batch_status([POLYMER] * 9, [AN_ERROR], total=10) == "partial"

    def test_a_single_fallback_makes_the_whole_batch_partial(self):
        """The batch did not deliver the trustworthy receptor it was asked for (Q1)."""
        assert batch_status([FALLBACK], [], total=1) == "partial"

    def test_a_fallback_among_successes_still_makes_it_partial(self):
        assert batch_status([POLYMER, FALLBACK, POLYMER], [], total=3) == "partial"


class TestFailed:
    def test_nothing_prepared_is_failed(self):
        assert batch_status([], [AN_ERROR], total=1) == "failed"

    def test_every_receptor_failing_is_failed(self):
        assert batch_status([], [AN_ERROR] * 4, total=4) == "failed"

    def test_zero_work_is_failed_not_success_on_nothing(self):
        assert batch_status([], [], total=0) == "failed"


class TestTheRuleIsNeverSilentlyOk:
    def test_no_combination_with_a_failure_or_a_fallback_reports_ok(self):
        for prepared, errors, total in (
            ([POLYMER], [AN_ERROR], 2),
            ([FALLBACK], [], 1),
            ([FALLBACK], [AN_ERROR], 2),
            ([], [], 0),
            ([], [AN_ERROR], 1),
        ):
            assert batch_status(prepared, errors, total=total) != "ok"
