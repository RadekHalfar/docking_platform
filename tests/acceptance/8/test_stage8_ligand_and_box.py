"""Stage 8, ligand answers (R0-35) and the default Docking box (R0-48): EC7 and EC8.

Hermetic: the ligand search reaches an in-process Tool fake (`search_ligands`, through the
orchestrator `stage8_support.FakeOrchestrator` builds with `tests/harness/`), `input()` is
scripted, the protein file is the repository's `tests/fixtures/mini_protein.pdb`.

    python3 -m pytest tests/acceptance/8/test_stage8_ligand_and_box.py -p no:cacheprovider
"""

from __future__ import annotations

import re

import pytest
from stage8_support import (
    PARAMS,
    REPO,
    SERVICES,
    FakeOrchestrator,
    completed_job,
    parse_as,
    script,
)

import nlp_orchestrator as cli
from common.pdb_geometry import compute_protein_center_and_box
from services.llm_orchestrator import WorkflowParser, workflow_definition
from services.rcsb_downloader.structure_source import is_probable_component_id

pytestmark = pytest.mark.acceptance

MINI_PROTEIN = REPO / "tests" / "fixtures" / "mini_protein.pdb"
CANDIDATES = {
    "adenosine": [
        {"component_id": "ATP", "name": "ADENOSINE-5'-TRIPHOSPHATE", "score": 0.9},
        {"component_id": "ADP", "name": "ADENOSINE-5'-DIPHOSPHATE", "score": 0.8},
    ],
    "aspirin": [{"component_id": "AIN", "name": "ACETYLSALICYLIC ACID", "score": 1.0}],
}


@pytest.fixture
def orchestrator(tmp_path):
    return FakeOrchestrator(tmp_path, candidates=CANDIDATES)


# ---------------------------------------------------------------------------
# EC7: one ligand helper that rejects what is not a listed index or a component ID
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("answers, expected", [
    (["2"], "ADP"),
    (["atp"], "ATP"),
    (["A1I98"], "A1I98"),  # five characters: an id everywhere, the CLI included (R10-17)
    ([""], None),
])
def test_a_listed_index_a_component_id_or_a_blank_is_taken_at_once(monkeypatch, capsys, orchestrator,
                                                                   answers, expected):
    """EC7: the helper returns the chosen component ID, or None on a blank (cancel), after one
    question. A component ID is one to five letters or digits here as everywhere (R10-17)."""
    prompts = script(monkeypatch, *answers)

    assert cli._search_and_select_ligand_id(orchestrator, "adenosine") == expected
    assert len(prompts) == 1


@pytest.mark.parametrize("bad", ["adenosine triphosphate", "ATP!", "HEMES6"])
def test_an_answer_that_is_not_a_component_id_is_rejected_quoted_and_asked_again(monkeypatch, capsys,
                                                                                orchestrator, bad):
    """EC7: "An answer that is neither a listed index nor a plausible component ID ... is rejected
    with a message that quotes it, and the question is asked again." The defect this guards
    against (R0-35): the answer is upper-cased and returned as an ID. Which answers are IDs is
    the one shared rule's business (R10-17: 1-5 letters or digits in the CLI as everywhere), so
    each row here is an answer that rule refuses: a phrase, a character that is not alphanumeric,
    six characters."""
    assert not is_probable_component_id(bad)
    prompts = script(monkeypatch, bad, "1")

    assert cli._search_and_select_ligand_id(orchestrator, "adenosine") == "ATP"
    assert len(prompts) == 2 and prompts[0] == prompts[1]
    out = capsys.readouterr().out
    assert re.search(rf"['\"“‘]{re.escape(bad)}['\"”’]", out), out


@pytest.mark.parametrize("index", ["0", "3", "7"])
def test_an_out_of_range_index_is_rejected_and_asked_again(monkeypatch, capsys, orchestrator, index):
    """EC7: "an out-of-range index likewise"; then "a blank answer cancels"."""
    prompts = script(monkeypatch, index, "")

    assert cli._search_and_select_ligand_id(orchestrator, "adenosine") is None
    assert len(prompts) == 2


def test_search_ligand_uses_the_one_helper(monkeypatch, tmp_path, capsys):
    """EC7: "The ligand search-and-select code exists once (`_search_and_select_ligand_id`), and
    `_handle_search_ligand` calls it": with the helper replaced, the command stores what the
    helper chose and keeps its checkpoint and pending-key bookkeeping."""
    session, sm, orchestrator = completed_job(tmp_path, "job_20261205_000001_lig08")
    calls = []

    def helper(orch, query_name):
        calls.append((orch, query_name))
        return "HEM"

    monkeypatch.setattr(cli, "_search_and_select_ligand_id", helper)
    script(monkeypatch)

    assert cli._handle_search_ligand(orchestrator, session, "heme") is True
    assert calls == [(orchestrator, "heme")]
    assert sm.load_latest_parameters()["ligand_ids"] == ["HEM"]
    assert "ligand_ids" in session.pending_changed_params


def test_search_ligand_never_stores_free_text_as_a_component_id(monkeypatch, tmp_path, capsys):
    """EC7 through `search ligand`: free text is rejected and re-asked, then the listed index is
    stored. The defect this guards against (R0-35): "ADENOSINE TRIPHOSPHATE" is stored."""
    session, sm, _o = completed_job(tmp_path, "job_20261205_000002_lig08")
    orchestrator = FakeOrchestrator(tmp_path, candidates=CANDIDATES)
    script(monkeypatch, "adenosine triphosphate", "2")

    assert cli._handle_search_ligand(orchestrator, session, "adenosine") is True
    assert sm.load_latest_parameters()["ligand_ids"] == ["ADP"]


def test_search_ligand_cancelled_with_a_blank_changes_nothing(monkeypatch, tmp_path, capsys):
    """EC7: a blank answer cancels: no checkpoint, nothing pending."""
    session, sm, _o = completed_job(tmp_path, "job_20261205_000003_lig08")
    orchestrator = FakeOrchestrator(tmp_path, candidates=CANDIDATES)
    revision = sm.get_current_revision()
    script(monkeypatch, "")

    assert cli._handle_search_ligand(orchestrator, session, "adenosine") is False
    assert sm.get_current_revision() == revision
    assert session.pending_changed_params == set()


def test_ligand_names_given_during_clarification_are_resolved_before_the_run(monkeypatch, tmp_path, capsys,
                                                                            llm_client):
    """EC7: "Ligand names given during clarification go through the same resolver before the
    Workflow runs, so no name is stored as a component ID." Legacy clarification: the answer
    "ATP, aspirin" keeps ATP and resolves aspirin by search. The
    defect this guards against: "aspirin" is docked as an ID."""
    orchestrator = FakeOrchestrator(tmp_path, "completed", candidates=CANDIDATES)
    no_ligands = {k: v for k, v in PARAMS.items() if k != "ligand_ids"}
    parse_as(monkeypatch, {"Download 6lu7": {"services": list(SERVICES), "parameters": no_ligands}})
    script(monkeypatch, "ATP, aspirin", "1", "y")  # the ligand question; choose AIN; execute

    rc = cli.process_workflow("Download 6lu7, prepare and dock", llm_client, orchestrator, WorkflowParser(),
                              clarification_mode=cli.CLARIFICATION_MODE_LEGACY)

    assert rc == 0
    assert orchestrator.searches == ["aspirin"]
    assert [run["workflow"]["parameters"]["ligand_ids"] for run in orchestrator.runs] == [["ATP", "AIN"]]


# ---------------------------------------------------------------------------
# EC8: the legacy clarification's Docking box offer
# ---------------------------------------------------------------------------

def test_the_box_size_default_lives_in_the_workflow_definition():
    """EC8: "`DEFAULT_BOX_SIZE` from `services/llm_orchestrator/workflow_definition.py`", with
    the value `[25.0, 30.0, 35.0]`."""
    assert workflow_definition.DEFAULT_BOX_SIZE == [25.0, 30.0, 35.0]


def test_without_a_protein_file_no_centre_is_offered_and_the_size_is_the_config_default():
    """EC8: "The legacy clarification offers no default centre … Otherwise the box-size offer is
    `DEFAULT_BOX_SIZE`.\""""
    assert cli._docking_box_offer({"protein_id": "6lu7", "ligand_ids": ["ATP"]}) == (
        None, workflow_definition.DEFAULT_BOX_SIZE)


def test_the_box_size_offer_follows_the_checked_in_config(monkeypatch):
    """EC8: the offer is read from `workflow_definition`, not a copy of its own."""
    monkeypatch.setattr(workflow_definition, "DEFAULT_BOX_SIZE", [11.0, 12.0, 13.0])
    if hasattr(cli, "DEFAULT_BOX_SIZE"):
        monkeypatch.setattr(cli, "DEFAULT_BOX_SIZE", [11.0, 12.0, 13.0])

    assert cli._docking_box_offer({})[1] == [11.0, 12.0, 13.0]


def test_with_a_protein_file_the_offer_is_its_centre_and_covering_box():
    """EC8: "With a valid `--protein-file` (`.pdb`), it offers that file's centre and, for the box
    size, its covering box, both from `compute_protein_center_and_box`.\""""
    center, box = compute_protein_center_and_box(MINI_PROTEIN.read_text())

    assert cli._docking_box_offer({"protein_file": str(MINI_PROTEIN), "ligand_ids": ["ATP"]}) == (center, box)


@pytest.mark.parametrize("case", ["missing file", "no ATOM records", "not a .pdb"])
def test_an_unusable_protein_file_falls_back_to_no_centre(tmp_path, case):
    """EC8: "Otherwise" (no readable PDB): no centre, the configured size."""
    if case == "missing file":
        path = tmp_path / "gone.pdb"
    elif case == "no ATOM records":
        path = tmp_path / "empty.pdb"
        path.write_text("HEADER    NOTHING\nEND\n")
    else:
        path = tmp_path / "receptor.cif"
        path.write_text("data_x\n")

    assert cli._docking_box_offer({"protein_file": str(path)}) == (None, workflow_definition.DEFAULT_BOX_SIZE)


def _parser(**params):
    parser = WorkflowParser()
    parser.validate_workflow({"services": ["dock"], "parameters": params})
    return parser


def test_legacy_clarification_without_a_protein_file_asks_for_the_centre_as_numbers(monkeypatch, capsys):
    """EC8: "A centre must otherwise be typed as numbers": the first answer is the centre itself;
    the box size is offered as `DEFAULT_BOX_SIZE`. The defect this guards against (R0-48): "y"
    accepts a centre of [10, 20, 30]."""
    parser = _parser(protein_id="6lu7", ligand_ids=["ATP"])
    prompts = script(monkeypatch, "1,2,3", "y")

    cli._collect_missing_parameters(parser)

    params = parser.parsed_workflow["parameters"]
    assert params["center"] == [1.0, 2.0, 3.0]
    assert params["box_size"] == workflow_definition.DEFAULT_BOX_SIZE
    assert not any(re.search(r"10(\.0)?,\s*20(\.0)?,\s*30(\.0)?\]", p) for p in prompts), prompts


def test_legacy_clarification_with_a_protein_file_offers_its_centre_and_box(monkeypatch, capsys):
    """EC8: accepting both offers gives the protein file's centre and covering box."""
    center, box = compute_protein_center_and_box(MINI_PROTEIN.read_text())
    parser = _parser(protein_file=str(MINI_PROTEIN), ligand_ids=["ATP"])
    script(monkeypatch, "y", "y")

    cli._collect_missing_parameters(parser)

    params = parser.parsed_workflow["parameters"]
    assert params["center"] == center
    assert params["box_size"] == box


def test_legacy_clarification_offers_can_be_declined_for_typed_numbers(monkeypatch, capsys):
    """EC8: declining the protein file's offers asks for numbers."""
    parser = _parser(protein_file=str(MINI_PROTEIN), ligand_ids=["ATP"])
    script(monkeypatch, "n", "4,5,6", "n", "30,30,30")

    cli._collect_missing_parameters(parser)

    params = parser.parsed_workflow["parameters"]
    assert params["center"] == [4.0, 5.0, 6.0]
    assert params["box_size"] == [30.0, 30.0, 30.0]


def test_the_cli_holds_no_docking_box_default_of_its_own():
    """EC8: "`nlp_orchestrator.py` holds no Docking box default of its own (no `[10, 20, 30]`
    default)." Neither the centre nor the size appears as a bracketed list in its source (the
    `e.g., 10,20,30` examples in help texts are not defaults)."""
    source = (REPO / "nlp_orchestrator.py").read_text(encoding="utf-8")

    assert not re.search(r"\[\s*10(\.0)?\s*,\s*20(\.0)?\s*,\s*30(\.0)?\s*\]", source)
    assert not re.search(r"\[\s*25(\.0)?\s*,\s*30(\.0)?\s*,\s*35(\.0)?\s*\]", source)
