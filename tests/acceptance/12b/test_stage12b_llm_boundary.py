"""Stage 12b, the LLM boundary: the shape gate for `co_dock` and the prompt rules the live
eval set (`evals/12b/`) measures. EC11's own measurement is that eval set; these checks are
its hermetic half -- that a reply carrying `co_dock` survives the boundary, and that the
prompts actually ask for it.

    python3 -m pytest tests/acceptance/12b/test_stage12b_llm_boundary.py -p no:cacheprovider
"""

from __future__ import annotations

import json

import pytest
from stage12b_support import REPO

from services.llm_orchestrator import workflow_llm_parser as parser

pytestmark = pytest.mark.acceptance

PARSER_FILE = REPO / "services" / "llm_orchestrator" / "workflow_llm_parser.py"


def _client(*replies):
    from services.llm_orchestrator.llm_fake import FakeLLMClient

    return FakeLLMClient(list(replies))


def _reply(**parameters) -> str:
    return json.dumps({"services": ["get_input_files", "dock"], "parameters": parameters})


# ---------------------------------------------------------------------------
# The shape gate
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value", [True, False])
def test_a_boolean_co_dock_is_kept(value):
    """Design: "the workflow JSON gains an optional `"co_dock": true|false`; the shape gate
    type-checks it as a boolean"."""
    parsed = parser.parse_workflow_with_llm(
        _client(_reply(protein_id="6LU7", ligand_ids=["ATP", "ATP"], co_dock=value)),
        "dock 6lu7 with two ATP",
    )

    assert parsed["parameters"]["co_dock"] is value
    assert parsed["parameters"]["ligand_ids"] == ["ATP", "ATP"]


@pytest.mark.parametrize("value", ["true", "yes", 1, 0, [], {}, "", None, "co_dock"])
def test_anything_but_a_boolean_is_dropped(value):
    """Design: "and drops anything else, as it does for the other scalars" -- the run then
    docks as a screening run rather than guessing."""
    parsed = parser.parse_workflow_with_llm(
        _client(_reply(protein_id="6LU7", ligand_ids=["ATP"], co_dock=value)),
        "dock 6lu7 with ATP",
    )

    assert "co_dock" not in parsed["parameters"]
    assert parsed["parameters"]["ligand_ids"] == ["ATP"]


def test_a_follow_up_can_switch_co_dock_on():
    """EC2 through the chat: a later message that asks for copies carries `co_dock` too."""
    reply = json.dumps({"services_add": [], "parameters": {"ligand_ids": ["ATP", "ATP"], "co_dock": True}})

    updates = parser.parse_followup_with_llm(
        _client(reply), "make that two ATP, docked together",
        {"protein_id": "6LU7", "ligand_ids": ["ATP"]}, ["get_input_files", "dock"],
    )

    assert updates["parameters"]["co_dock"] is True
    assert updates["parameters"]["ligand_ids"] == ["ATP", "ATP"]


@pytest.mark.parametrize("value", [True, False])
def test_a_session_command_can_switch_co_dock_on_and_off(value):
    """EC2: the rule follows the Parameter, so a command must be able to set and clear it."""
    reply = json.dumps({"parameter_updates": {"co_dock": value, "ligand_ids": ["ATP", "ATP"]}})

    updates = parser.extract_updates_from_command_with_llm(_client(reply), "co-dock the two ATP")

    assert updates["co_dock"] is value


# ---------------------------------------------------------------------------
# The prompts
# ---------------------------------------------------------------------------

# The four prompts slice 4 names: workflow, follow-up, command extraction, session intent.
FOUR_PROMPTS = (
    "SYSTEM_PROMPT",
    "_FOLLOWUP_SYSTEM_PROMPT",
    "_EXTRACT_PARAM_UPDATES_FROM_COMMAND_SYSTEM",
    "_INTENT_CLASSIFIER_SYSTEM",
)


@pytest.mark.parametrize("name", FOUR_PROMPTS)
def test_every_prompt_that_reads_parameters_asks_about_co_dock(name):
    """Design: "the prompt ... adds: set `co_dock` true when the request names copies of a
    ligand or asks for ligands together or in one box; leave it false for a list of different
    ligands, for a folder, and for screening" -- in all four prompts (slice 4)."""
    prompt = getattr(parser, name)

    assert isinstance(prompt, str) and "co_dock" in prompt, name


def test_the_command_extractor_lists_co_dock_among_its_fields():
    """EC2 and EC8: a Session command can only change a field the extractor allows."""
    source = PARSER_FILE.read_text(encoding="utf-8")
    [allowed] = [line for line in source.splitlines() if "Allowed fields:" in line]

    assert "co_dock" in allowed or "co_dock" in source.split("Allowed fields:")[1][:400]


def test_the_prompts_keep_the_multiplicity_rule():
    """EC11 rests on both halves: the prompt still asks for `["ATP","ATP"]`."""
    source = PARSER_FILE.read_text(encoding="utf-8")

    assert "multiplicity" in source.lower()
    assert '"ATP", "ATP"' in source or '"ATP","ATP"' in source


def test_the_prompt_says_a_folder_is_never_co_docked():
    """EC3 and the source rule: the model must not ask for something the gate refuses."""
    workflow_prompt = parser.SYSTEM_PROMPT.lower()

    assert "folder" in workflow_prompt and "co_dock" in workflow_prompt
    rules = workflow_prompt[workflow_prompt.index("co_dock"):]
    assert "together" in rules or "copies" in rules or "one box" in rules


# ---------------------------------------------------------------------------
# The eval set is committed and well formed (EC11's cases)
# ---------------------------------------------------------------------------

def test_the_eval_set_holds_twelve_graded_phrasings_and_its_threshold():
    """EC11: "at least 10 of the 12 committed phrasings yield both the right multiplicity in
    `ligand_ids` and the right `co_dock`"."""
    cases = json.loads((REPO / "evals" / "12b" / "cases.json").read_text(encoding="utf-8"))

    assert cases["threshold"] == 10 and len(cases["cases"]) == 12
    # EC11 names the model: MetaCentrum's `gemma4` through the e-INFRA CZ gateway (free for
    # academic users), by the owner's decision of 2026-12-09 -- it scored 12/12 where the local
    # `gemma3:1b` scored 9/12. The set carries its own read timeout so a slow answer cannot skip it.
    assert cases["model"] == "gemma4"
    assert cases["endpoint"] == "https://llm.ai.e-infra.cz/v1"
    assert cases["read_timeout_seconds"] == 180
    for case in cases["cases"]:
        assert case["request"] and isinstance(case["co_dock"], bool)
        assert isinstance(case["ligand_ids"], list)
        assert {"id", "request", "ligand_ids", "co_dock"} <= set(case)
    asked = [case for case in cases["cases"] if case["co_dock"]]
    assert 4 <= len(asked) <= 8, "both answers are represented"


def test_the_eval_scorer_grades_a_reply_on_both_halves():
    """EC11: a case passes only when the multiplicity *and* `co_dock` are right -- checked
    here on hand-written replies, so the scorer itself is not taken on trust."""
    import sys

    sys.path.insert(0, str(REPO / "evals" / "12b"))
    import score  # the eval set's scoring script

    case = {"id": "two-atp", "request": "dock 6lu7 with two ATP",
            "ligand_ids": ["ATP", "ATP"], "co_dock": True}

    assert score.grade(case, {"ligand_ids": ["ATP", "ATP"], "co_dock": True})["passed"] is True
    assert score.grade(case, {"ligand_ids": ["atp", "ATP"], "co_dock": True})["passed"] is True
    assert score.grade(case, {"ligand_ids": ["ATP"], "co_dock": True})["passed"] is False
    assert score.grade(case, {"ligand_ids": ["ATP", "ATP"], "co_dock": False})["passed"] is False
    assert score.grade(case, {"ligand_ids": ["ATP", "ATP"]})["passed"] is False
    assert score.passed(
        [{"passed": True}] * 10 + [{"passed": False}] * 2, threshold=10
    ) is True
    assert score.passed([{"passed": True}] * 9 + [{"passed": False}] * 3, threshold=10) is False
    # A parse that never answered is not a verdict on the prompt: the run is inconclusive.
    timed_out = score.grade(case, {}, "LLMTransportError: read timed out")
    assert timed_out["passed"] is False and score.errored([timed_out]) == [timed_out]
    assert score.errored([score.grade(case, {"ligand_ids": ["ATP"], "co_dock": True})]) == []


def test_the_eval_client_reads_the_sets_own_timeout_and_refuses_a_paid_endpoint():
    """EC11 and Q7: the eval gets "its own read timeout of 180 s so a cold model load cannot
    skip it", and never reaches a provider that charges (no network here: building a client
    sends nothing)."""
    import sys

    sys.path.insert(0, str(REPO / "evals" / "12b"))
    import score

    client = score.client_for("http://localhost:11434", "gemma3:1b", 180)

    assert client.timeout == 180
    assert score.client_for("http://localhost:11434", "gemma3:1b").timeout == 180
    with pytest.raises(ValueError, match="never pays"):
        score.client_for("https://api.openai.com", "gpt-4o-mini", 180)


def test_the_eval_set_is_not_part_of_the_default_suite():
    """Q7: the eval set runs only when asked ("never in CI")."""
    config = (REPO / "pytest.ini").read_text(encoding="utf-8")
    eval_tests = sorted(p.name for p in (REPO / "evals" / "12b").glob("test_*.py"))

    assert "testpaths = tests" in config and eval_tests
    for name in eval_tests:
        source = (REPO / "evals" / "12b" / name).read_text(encoding="utf-8")
        assert "pytest.mark.integration" in source
