"""Pure data-processing helpers for the results panel (no GUI framework dependency)."""
from __future__ import annotations

import html as _html
import logging
from typing import Any, Dict

from common.docking_algorithm import docking_algorithm_label
from services.llm_orchestrator.job_comparator import preparation_warning as comparison_preparation_warning
from services.llm_orchestrator.job_comparator import scope_warning as comparison_scope_warning

logger = logging.getLogger(__name__)


def prepare_affinity_data(dock_results: list) -> list[tuple[str, float]] | None:
    """Extract and sort (ligand_id, affinity) pairs from dock results.

    Returns None when there are no entries with a valid numeric affinity.
    Sorted most-negative (best binding) first.
    """
    valid = []
    for r in dock_results:
        if not isinstance(r, dict):
            logger.warning("Affinity chart: skipping a dock result that is not an object: %r", r)
            continue
        ligand_id, affinity = r.get("ligand_id"), r.get("best_affinity")
        if affinity is None:
            continue
        if not isinstance(ligand_id, str) or not isinstance(affinity, (int, float)) or isinstance(affinity, bool):
            logger.warning(
                "Affinity chart: skipping dock result ligand_id=%r best_affinity=%r", ligand_id, affinity
            )
            continue
        valid.append((ligand_id, affinity))
    if not valid:
        return None
    return sorted(valid, key=lambda x: x[1])


def make_affinity_chart_figure(dock_results: list):
    """Build a Plotly Figure from dock results. Returns None if no valid data.

    Requires plotly — only available in the UI image, not the base image.
    """
    data = prepare_affinity_data(dock_results)
    if data is None:
        return None

    import plotly.graph_objects as go

    labels, values = zip(*data)
    fig = go.Figure(
        go.Bar(
            x=list(values),
            y=list(labels),
            orientation="h",
            marker_color="steelblue",
        )
    )
    fig.update_layout(
        title="Binding Affinity (kcal/mol)",
        xaxis_title="Affinity (kcal/mol)",
        height=max(200, len(labels) * 40 + 80),
        margin=dict(l=10, r=10, t=40, b=40),
    )
    return fig


def build_comparison_dataframe(comparison: Dict[str, Any]):
    """Build a ligand x job affinity table from job_comparator.compare_jobs() output.

    Requires pandas — only available in the UI image, not the base image.
    """
    import pandas as pd

    return pd.DataFrame(
        comparison["affinities"],
        index=comparison["ligands"],
        columns=comparison["jobs"],
    )


def build_comparison_html(comparison: Dict[str, Any], *, with_warning: bool = True) -> str:
    """Render a ligand x job affinity table as a self-contained HTML string.

    With ``with_warning`` (the default) a cross-preparation caveat is a banner above the
    table, so the HTML stands on its own. A page that mounts the caveat as its own element
    passes ``False``, so the user does not read the same warning twice.

    Built as raw HTML/inline-CSS (the GUI shows it with ``ui.html``) rather
    than a styled grid: a canvas-drawn dataframe grid can render
    highlighted cells as black text on a black background in dark mode. Plain HTML follows normal DOM/CSS and inherits the page's
    theme, so only
    the highlighted "best" cells need an explicit (theme-independent)
    background + text color; all other cells are left unstyled and inherit
    the correct default color for whichever theme is active.
    """
    df = build_comparison_dataframe(comparison)
    best_per_ligand = comparison.get("best_per_ligand", {})

    border = "border-bottom:1px solid rgba(128,128,128,0.4);"
    header_cells = "".join(
        f"<th style='text-align:left;padding:4px 10px;{border}'>{_html.escape(str(col))}</th>"
        for col in df.columns
    )
    rows = [
        f"<tr><th style='text-align:left;padding:4px 10px;{border}'>Ligand</th>{header_cells}</tr>"
    ]
    # One algorithm per job column, so a row rather than a column; absent
    # from comparison dicts built without algorithm data.
    algorithms = comparison.get("algorithms")
    if algorithms:
        algorithm_cells = "".join(
            f"<td style='padding:4px 10px;font-style:italic;{border}'>"
            f"{_html.escape(docking_algorithm_label(alg))}</td>"
            for alg in algorithms
        )
        rows.append(
            f"<tr><th style='text-align:left;padding:4px 10px;{border}'>Algorithm</th>{algorithm_cells}</tr>"
        )

    for ligand in df.index:
        best_job = best_per_ligand.get(ligand, (None, None))[0]
        cells = [f"<td style='padding:4px 10px;font-weight:600;{border}'>{_html.escape(str(ligand))}</td>"]
        for job in df.columns:
            val = df.loc[ligand, job]
            is_valid = val is not None and val == val  # excludes None and NaN
            text = f"{val:.2f}" if is_valid else "N/A"
            style = f"padding:4px 10px;{border}"
            if is_valid and job == best_job:
                style += "background-color:#90ee90;color:#111;font-weight:700;"
            cells.append(f"<td style='{style}'>{_html.escape(text)}</td>")
        rows.append(f"<tr>{''.join(cells)}</tr>")

    # A cross-preparation caveat belongs above the numbers it qualifies, not beside them.
    # Amber, explicit on both colours so it reads in either theme (same reason as the
    # "best" cell below).
    # An assembly's affinity is not a ligand's (co-docking): the same kind of caveat.
    warnings = (
        [w for w in (comparison_preparation_warning(comparison), comparison_scope_warning(comparison)) if w]
        if with_warning else []
    )
    banner = "".join(
        "<div style='margin-bottom:8px;padding:6px 10px;border-radius:4px;"
        "background-color:#fff3cd;color:#664d03;font-size:0.85rem;'>"
        f"{_html.escape(warning)}</div>"
        for warning in warnings
    )

    return (
        "<div style='overflow-x:auto;'>"
        f"{banner}"
        "<table style='border-collapse:collapse;width:100%;font-size:0.9rem;'>"
        f"{''.join(rows)}"
        "</table></div>"
    )
