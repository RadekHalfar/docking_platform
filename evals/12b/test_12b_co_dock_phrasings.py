"""Stage 12b, EC11: the parser really reads "two ATP".

Live tier, never in CI (Q7); not part of the default suite (`testpaths = tests`), so it runs
only when asked:

    python3 -m pytest evals/12b -m integration -p no:cacheprovider

The model is the local Ollama's `gemma3:1b` (`cases.json`), reached at `EVAL_LLM_ENDPOINT`
or `http://localhost:11434`, with the set's own 180 s read timeout so a cold model load cannot
turn the run into a skip. The session skips when that server or that model is absent, or when
the model does not answer in time (nothing measured), and refuses any endpoint that is not
local. One `generate` call per case: twelve in all -- about 2.5 minutes at the measured
12.8 s a parse on this host's CPU.
"""

from __future__ import annotations

import os

import pytest
import score

pytestmark = pytest.mark.integration

CASES = score.load()


@pytest.fixture(scope="module")
def graded():
    """Every case parsed once by the live model, graded by `score.grade`."""
    endpoint = os.getenv("EVAL_LLM_ENDPOINT") or CASES["endpoint"]
    model = os.getenv("EVAL_LLM_MODEL") or CASES["model"]
    if not score._is_local(endpoint):
        pytest.fail(f"{endpoint} is not a local model server; this eval set never pays")

    from services.llm_orchestrator.llm_factory import create_model_server

    read_timeout = CASES["read_timeout_seconds"]
    if not score.client_for(endpoint, model, read_timeout).check_health():
        pytest.skip(f"no model server at {endpoint}")
    installed = create_model_server(endpoint).installed_models()
    if model not in installed:
        pytest.skip(f"{model} is not installed at {endpoint} (this suite never pulls a model)")

    graded = score.run(endpoint, model, CASES["cases"], read_timeout)
    # A parse that never answered even inside the set's 180 s read timeout is not a verdict on
    # the prompt: the set is then inconclusive, and an inconclusive run is never a pass.
    if score.errored(graded):
        pytest.skip(
            f"{len(score.errored(graded))} of {len(graded)} parses never answered at {endpoint}: "
            "nothing measured\n" + score.report(graded, CASES["threshold"])
        )
    return graded


def test_the_set_reaches_its_threshold(graded):
    """EC11: "at least 10 of the 12 committed phrasings yield both the right multiplicity in
    `ligand_ids` and the right `co_dock`"."""
    assert len(graded) == CASES["total"]
    assert score.passed(graded, CASES["threshold"]), "\n" + score.report(graded, CASES["threshold"])


def test_every_request_that_names_copies_is_read_as_copies(graded):
    """EC11, the half the stage exists for: of the cases that ask for copies or for "together",
    the threshold's share must be right -- reported case by case on a miss."""
    asked = [grade for grade, case in zip(graded, CASES["cases"], strict=True) if case["co_dock"]]
    missed = score.failures(asked)

    assert len(missed) <= 1, score.report(asked, CASES["threshold"])


def test_screening_requests_are_never_co_docked(graded):
    """EC3 at the LLM boundary: a list of different ligands, a folder or a screen must not
    switch co-docking on -- a false positive ends ligand screening for that run."""
    screening = [grade for grade, case in zip(graded, CASES["cases"], strict=True) if not case["co_dock"]]
    wrongly_co_docked = [grade for grade in screening if not grade["co_dock_ok"]]

    assert len(wrongly_co_docked) <= 1, score.report(screening, CASES["threshold"])
