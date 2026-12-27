"""Stage 27, EC8: a complex whose measurement raises is named in the validation report, the
report always has an `errors` key, and the tier's "does not cover" failure shows the container's
output.

Host tier, no Docker and no services: `tools/redocking_run.py`'s `main()` runs over a stand-in
`measure` (the one seam a hermetic check has — everything else in that script is an HTTP call to
the four services), and the tier's own reader is asked about a report that covers nothing.

    python3 -m pytest tests/acceptance/27/test_stage27_validation_report.py -p no:cacheprovider
"""

from __future__ import annotations

import json

import pytest
from stage27_support import (
    baseline_ids,
    call_failures,
    measured_stub,
    run_launcher,
    validation_fixture,
)

pytestmark = pytest.mark.acceptance

FAILURES = sorted(call_failures())
#: A distinctive tail of the measuring container's output, which the tier's failure must show.
OUTPUT_TAIL = "chem-runner died after 1HSG: Killed (exit 137)"


def _raising(error: Exception):
    def measure(complex_entry, tier_repeats):
        raise error
    return measure


# ---------------------------------------------------------------------------
# EC8 — every complex that could not be measured is named, with its type
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind", FAILURES)
def test_a_complex_whose_measurement_raises_is_named_in_the_reports_errors(monkeypatch, tmp_path, kind):
    """EC8: "A complex whose measurement raises anything is named in the validation report's
    `errors` with its exception type" — today the `except` tuple catches `MeasurementFailed`,
    `RedockingSetupError`, `LookupError` and `OSError` only, so a failed Tool call ends the run
    with no report at all."""
    outcome = run_launcher(monkeypatch, tmp_path, _raising(call_failures()[kind]))

    assert outcome["raised"] is None, f"the launcher let {kind} escape: {outcome['raised']!r}"
    report = outcome["report"]
    assert report is not None, "the launcher wrote no report"
    blob = json.dumps(report["errors"])
    for pdb_id in baseline_ids():
        assert pdb_id in blob, (pdb_id, report["errors"])
    assert kind in blob, report["errors"]
    assert outcome["exit"] == 1, outcome["exit"]


@pytest.mark.parametrize("kind", FAILURES)
def test_each_complex_entry_says_why_it_was_not_measured(monkeypatch, tmp_path, kind):
    """EC8 with Stage 5's frozen `test_every_complex_was_measured`, which reads each entry's
    `error`: the report still covers every complex, each with its own reason."""
    outcome = run_launcher(monkeypatch, tmp_path, _raising(call_failures()[kind]))

    report = outcome["report"]
    assert report is not None, "the launcher wrote no report"
    assert [str(entry["pdb_id"]).upper() for entry in report["complexes"]] == baseline_ids()
    for entry in report["complexes"]:
        assert kind in str(entry.get("error")), entry


def test_the_report_always_has_an_errors_key(monkeypatch, tmp_path):
    """EC8: "the report must always have an `errors` key". A measurement that raises something
    the launcher does not catch still leaves the report it had written so far, and a reader of
    that report finds `errors` — today the key is set only after the last complex."""
    seen: list = []

    def measure(complex_entry, tier_repeats):
        pdb_id = str(complex_entry["pdb_id"]).upper()
        seen.append(pdb_id)
        if len(seen) == 1:
            return measured_stub(pdb_id)
        raise ZeroDivisionError("something nobody predicted")

    outcome = run_launcher(monkeypatch, tmp_path, measure)

    report = outcome["report"]
    assert report is not None, "the launcher wrote no report before it fell over"
    assert "errors" in report, sorted(report)
    assert isinstance(report["errors"], list), report["errors"]


def test_a_run_in_which_nothing_failed_still_reports_an_empty_errors_list(monkeypatch, tmp_path):
    """EC8: the key is there whether or not anything failed, so a reader never branches on its
    absence."""
    outcome = run_launcher(monkeypatch, tmp_path,
                           lambda entry, repeats: measured_stub(str(entry["pdb_id"]).upper()))

    assert outcome["report"]["errors"] == [], outcome["report"]["errors"]
    assert outcome["exit"] == 0, outcome["exit"]


# ---------------------------------------------------------------------------
# EC8 — the tier's own failure message
# ---------------------------------------------------------------------------

def test_the_tier_shows_the_containers_output_when_the_report_does_not_cover_a_complex(tmp_path):
    """EC8: "the fixture's 'does not cover' failure shows the container's output tail" — today
    the message holds the report only, so a container that was killed mid-run says nothing about
    why."""
    fixture = validation_fixture()
    measured = {
        "report": {"complexes": [], "errors": []},
        "baseline": {"complexes": [{"pdb_id": pdb_id} for pdb_id in baseline_ids()]},
        "output": "=== 1HSG\n" + OUTPUT_TAIL + "\n",
        "returncode": 137,
    }

    with pytest.raises(AssertionError) as failure:
        fixture._entry(measured, baseline_ids()[0])

    assert OUTPUT_TAIL in str(failure.value), str(failure.value)
    assert baseline_ids()[0] in str(failure.value), str(failure.value)
