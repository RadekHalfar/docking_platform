"""Stage 2 acceptance — the Comparison view warns across preparation versions (EC5, CF-3).

GUI tier: pandas and NiceGUI live in the UI image only, so this module skips on the host
and runs with the GUI config:

    MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
      -e PYTHONPATH=/workspace mcp-docking-ui:<tag> \
      python -m pytest -c ui_nice/pytest.ini tests/acceptance/2/test_stage2_comparison_warning.py \
      -p no:cacheprovider --fail-on-skip
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("pandas")
pytest.importorskip("nicegui")

from tests.nicegui_harness import element  # noqa: E402
from ui.results import build_comparison_html  # noqa: E402

pytestmark = pytest.mark.acceptance

WARNING_MARK = "compare-version-warning"
#: Words that may only appear when the comparison really is across versions.
WARNING_SIGNS = ("warn", "⚠", "not comparable", "differ", "different")

V2 = {"version": 2, "method": "meeko_polymer", "charges": "amber"}
V1 = {"version": None, "method": "manual_rigid", "charges": None}


def comparison(*preparations, ligand="ATP"):
    """A comparison dict of one ligand across len(preparations) jobs."""
    jobs = [f"job_{index}" for index in range(len(preparations))]
    affinities = [[-8.4 - index for index in range(len(jobs))]]
    built = {
        "ligands": [ligand],
        "jobs": jobs,
        "algorithms": ["vina"] * len(jobs),
        "affinities": affinities,
        "best_per_ligand": {ligand: (jobs[-1], affinities[0][-1])},
    }
    if preparations != (None,):
        built["preparation"] = list(preparations)
    return built


# ---------------------------------------------------------------------------
# EC5 — the rendered banner
# ---------------------------------------------------------------------------

def test_the_banner_warns_when_rows_come_from_different_preparation_versions():
    """EC5: "the Comparison view warns when rows come from different versions"."""
    html = build_comparison_html(comparison(V2, V1))

    lowered = html.lower()
    assert "preparation" in lowered
    assert any(sign in lowered for sign in WARNING_SIGNS), html


@pytest.mark.parametrize(
    "built",
    [comparison(V2, V2), comparison(V1, V1), comparison(None)],
    ids=["both-version-2", "both-pre-stage", "no-preparation-data"],
)
def test_a_comparison_that_is_not_mixed_shows_no_warning(built):
    """EC5: no false alarm — two runs of one pipeline, and a comparison dict built
    without preparation data at all (the convention at `ui/results.py:92-93`)."""
    html = build_comparison_html(built)

    lowered = html.lower()
    assert not any(sign in lowered for sign in WARNING_SIGNS), html
    assert "<table" in html and "-8.40" in html


def test_the_banner_escapes_what_it_shows():
    """EC5/design: "mixed-preparation warning banner, escaped" — a method string from a
    job folder is data, never markup."""
    hostile = {"version": 1, "method": "<script>alert(1)</script>", "charges": None}

    html = build_comparison_html(comparison(V2, hostile))

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


# ---------------------------------------------------------------------------
# EC5 — the banner is really visible in the GUI
# ---------------------------------------------------------------------------

async def test_the_comparison_warning_is_visible_in_the_gui(user, page):
    """EC5: "shown in a GUI-tier test" — the banner is mounted and visible."""
    await user.open("/")
    page.state.comparison = comparison(V2, V1)
    page.results.sync()

    warning = element(user, WARNING_MARK)

    assert warning.visible
    shown = getattr(warning, "content", None) or getattr(warning, "text", "") or ""
    assert re.search(r"preparation", str(shown), re.I), shown
    assert element(user, "compare-table").visible


async def test_no_warning_is_mounted_for_a_uniform_comparison(user, page):
    """EC5: the GUI shows the banner only for a mixed comparison."""
    await user.open("/")
    page.state.comparison = comparison(V2, V2)
    page.results.sync()

    assert element(user, "compare-table").visible
    with pytest.raises(AssertionError):
        element(user, WARNING_MARK)
