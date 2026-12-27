"""Stage 27, EC3 and EC5: the orchestrator mints a seed per run, and a saved bundle carries the
seed of the run it saved.

Host tier, no services: the Workflow runs through `harness.dock_requests`, which drives the real
orchestrator on `harness.fake_tools`, and the bundle through `harness.saved_bundle_metadata`.

    python3 -m pytest tests/acceptance/27/test_stage27_minted_seed.py -p no:cacheprovider
"""

from __future__ import annotations

import pytest
from stage27_support import APPLIED_FIELDS, SEED

from tests import harness

pytestmark = pytest.mark.acceptance

#: Three runs of one Job: enough to show the seed is minted per run rather than once per Job or
#: fixed in code, and few enough to stay a fast hermetic run.
RUNS = 3

APPLIED = {"exhaustiveness": 8, "population": 500, "num_modes": 15, "energy_range": 100.0}
PARAMETERS = {"protein_id": "1HSG", "ligand_ids": ["MK1"],
              "center": [1.0, 2.0, 3.0], "box_size": [20.0, 20.0, 20.0]}


# ---------------------------------------------------------------------------
# EC3 — a request without a seed still gets one
# ---------------------------------------------------------------------------

def test_every_dock_the_orchestrator_sends_names_a_seed(tmp_path):
    """EC3: "A request without a seed still gets one: the orchestrator mints it per run" — the
    Parameters name no seed, and every `run_docking` request carries one."""
    requests = harness.dock_requests(tmp_path, runs=RUNS, parameters=PARAMETERS)

    assert len(requests) == RUNS, [sorted(request) for request in requests]
    assert "seed" not in PARAMETERS
    for request in requests:
        assert "seed" in request, sorted(request)
        assert isinstance(request["seed"], int) and not isinstance(request["seed"], bool), request["seed"]


def test_two_runs_of_one_job_get_different_seeds(tmp_path):
    """EC3: "two runs of one Job get different seeds" — a seed minted once per Job, or held as a
    constant, would make the runs of one Job indistinguishable."""
    seeds = [request["seed"] for request in harness.dock_requests(tmp_path, runs=RUNS, parameters=PARAMETERS)]

    assert len(set(seeds)) == len(seeds), seeds


def test_no_run_is_sent_the_seed_that_means_the_binary_chooses(tmp_path):
    """EC3: "no run is sent `seed: 0`" — the stage's measurement: `--seed 0` is what the binary
    uses when nothing is passed, and it is not reproducible."""
    seeds = [request["seed"] for request in harness.dock_requests(tmp_path, runs=RUNS, parameters=PARAMETERS)]

    assert all(seed >= 1 for seed in seeds), seeds


def test_the_seed_is_not_a_parameter_of_the_job(tmp_path):
    """Scope (owner, 2026-12-27): "the seed is minted, not a Parameter" — it is in the dock
    request without being one of the Job's Parameters, which the front ends and the LLM readers
    offer (`tests/acceptance/23`, `tests/acceptance/26`)."""
    from services.llm_orchestrator import workflow_definition

    requests = harness.dock_requests(tmp_path, runs=1, parameters=PARAMETERS)

    assert "seed" in requests[0]
    assert "seed" not in workflow_definition.PARAMETERS
    assert "seed" not in workflow_definition.DEFAULT_PARAMETERS


# ---------------------------------------------------------------------------
# EC5 — the saved bundle
# ---------------------------------------------------------------------------

def test_a_saved_bundle_records_the_seed_of_the_run_it_saved(tmp_path):
    """EC5: "A saved bundle's `metadata.json` carries the seed of the run it saved" — the number
    the dock's result reported, beside `applied`."""
    metadata = harness.saved_bundle_metadata(tmp_path, parameters=PARAMETERS, applied=APPLIED, seed=SEED)

    assert metadata["seed"] == SEED, metadata
    assert set(metadata["applied"]) == APPLIED_FIELDS, metadata["applied"]


def test_a_bundle_of_a_run_that_recorded_no_seed_claims_none(tmp_path):
    """EC5's other half: a bundle of a dock whose result carries no seed (a Job docked before
    this stage) records no seed rather than inventing one."""
    metadata = harness.saved_bundle_metadata(tmp_path, parameters=PARAMETERS, applied=APPLIED, seed=None)

    assert metadata.get("seed") is None, metadata
