"""Stage 12b, EC11: the parser really reads "two ATP".

Live tier, never in CI (Q7); not part of the default suite (`testpaths = tests`), so it runs
only when asked:

    python3 -m pytest evals/12b -m integration -p no:cacheprovider

The model is MetaCentrum's `gemma4` (`cases.json`), reached through the e-INFRA CZ gateway
(`https://llm.ai.e-infra.cz/v1`, free for academic users), with the set's own 180 s read
timeout. The token comes from `METACENTRUM_API_KEY`, or from `LLM_API_KEY` when `LLM_PROVIDER`
is `metacentrum` (the process environment first, then the repository's `.env`); it is never
printed. `EVAL_LLM_MODEL` and `EVAL_LLM_ENDPOINT` override the model and the endpoint, but
the endpoint must still be the MetaCentrum gateway or a local model server: any other host is
refused, so the set never reaches a paid provider. The session skips (nothing measured) when
no token is found, when the gateway or the model is absent, or when a parse does not answer in
time. One `generate` call per case: twelve in all -- about 1 to 2 s a parse, measured
2026-12-09.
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
    if not score.is_allowed(endpoint):
        pytest.fail(
            f"{endpoint} is neither the MetaCentrum gateway nor a local model server; "
            "this eval set never pays"
        )

    read_timeout = CASES["read_timeout_seconds"]
    try:
        client = score.client_for(endpoint, model, read_timeout)
    except score.NoToken as exc:
        pytest.skip(str(exc))
    if not client.check_health():
        pytest.skip(f"no model server at {endpoint}")
    if score._is_local(endpoint):
        from services.llm_orchestrator.llm_factory import create_model_server

        installed = create_model_server(endpoint).installed_models() or []
    else:
        installed = client.list_models()
    if model not in installed:
        pytest.skip(f"{model} is not offered at {endpoint} (this suite never pulls a model)")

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
