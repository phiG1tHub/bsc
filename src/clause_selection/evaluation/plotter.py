#!/usr/bin/env python3
"""Interactive Plotly evaluation for run_config results or a comparison CSV."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Sequence

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

SOLVED_STATUSES = {
    "Theorem",
    "Unsatisfiable",
    "Satisfiable",
    "CounterSatisfiable",
    "ContradictoryAxioms",
    "TautologousConclusion",
}


METRICS = (
    ("runtime_seconds", "runtime", "Runtime", "seconds"),
    ("sup_num_of_loops", "processed_clauses", "Given-clause loops", "loops"),
    ("proof_clause_count", "proof_size", "Proof size", "proof clauses"),
)


def run_source(spec: str) -> tuple[str, Path]:
    label, separator, path = spec.partition("=")
    if not separator:
        path = spec
    if not path.strip() or (separator and not label.strip()):
        raise ValueError(f"Expected --run [LABEL=]PATH, got {spec!r}")
    source = Path(path).expanduser()
    if source.is_dir():
        source = source / "results.csv"
    return (label.strip() if separator else source.absolute().parent.name), source


def read_results(path: Path) -> pd.DataFrame:
    """Keep all columns and preserve problem IDs such as 001 and NA."""
    frame = pd.read_csv(path, dtype={"problem": str}, keep_default_na=False, na_values=[""])
    if "problem" not in frame:
        raise ValueError(f"{path}: missing problem column")
    if frame.empty:
        raise ValueError(f"{path}: no results")
    frame["problem"] = frame["problem"].str.strip()
    if frame["problem"].fillna("").eq("").any():
        raise ValueError(f"{path}: missing problem name")
    frame = frame.set_index("problem")
    if not frame.index.is_unique:
        duplicate = frame.index[frame.index.duplicated()][0]
        raise ValueError(f"{path}: duplicate problem {duplicate!r}")
    return frame


def load_runs(specs: Sequence[str]) -> pd.DataFrame:
    """Outer-join by problem. Each column is addressed by (run label, field)."""
    merged = None
    labels = set()
    for spec in specs:
        label, source = run_source(spec)
        if label in labels:
            raise ValueError(f"Duplicate run label {label!r}. Use unique --run LABEL=PATH values.")
        labels.add(label)
        run = read_results(source)
        if "status" not in run:
            raise ValueError(f"{source}: missing status column")
        run["status"] = run["status"].astype("string").str.strip()
        if run["status"].fillna("").eq("").any():
            raise ValueError(f"{source}: missing status")
        run.columns = pd.MultiIndex.from_product([[label], run.columns], names=["run", "field"])
        if merged is None:
            merged = run
        else:
            merged = pd.merge(
                merged, run, left_index=True, right_index=True, how="outer", validate="one_to_one",
            )
    if merged is None:
        raise ValueError("Provide at least one --run")
    return merged


def load_comparison(path: Path) -> pd.DataFrame:
    """Adapt a saved wide comparison to the same (run, field) columns as --run."""
    frame = read_results(path)
    runs = [col.removesuffix("_status") for col in frame if col.endswith("_status")]
    if not runs:
        raise ValueError(f"{path}: expected *_status columns. For results.csv use --run.")
    # Prefer the longest matching prefix when one run name starts with another.
    prefixes = sorted(runs, key=len, reverse=True)
    names = {}
    for column in frame:
        for run in prefixes:
            if column.startswith(run + "_"):
                names[column] = (run, column[len(run) + 1:])
                break
    frame = frame[list(names)]
    frame.columns = pd.MultiIndex.from_tuples(list(names.values()), names=["run", "field"])
    return frame.reindex(columns=runs, level="run")


def numeric_values(results: pd.DataFrame, field: str) -> pd.DataFrame:
    """Select a metric for every run. Only the plotted values need to be numeric."""
    runs = results.columns.unique("run")
    columns = pd.MultiIndex.from_product([runs, [field]])
    values = results.reindex(columns=columns).droplevel(1, axis="columns")
    values = values.apply(pd.to_numeric, errors="coerce")
    return values.replace([float("inf"), -float("inf")], float("nan"))


def add_empty_annotation(fig: go.Figure, message: str) -> None:
    fig.add_annotation(
        text=message, x=0.5, y=0.5, xref="paper", yref="paper",
        showarrow=False, font={"size": 15, "color": "#7A7A7A"},
    )


def metric_figure(
    values: pd.DataFrame,
    solved: pd.DataFrame,
    colors: dict[str, str],
    title: str,
    unit: str,
) -> go.Figure:
    """Show one run's distribution or compare each run with the first."""
    reference = values.columns[0]
    fig = go.Figure()
    if len(values.columns) == 1:
        measurements = values[reference].dropna()
        if measurements.empty:
            add_empty_annotation(fig, f"No {unit} data")
        else:
            fig.add_trace(go.Histogram(x=measurements, marker_color=colors[reference], name=reference))
        fig.update_layout(
            title=f"{title} ({len(measurements)} measurements)",
            xaxis_title=unit.capitalize(), yaxis_title="Problems", template="plotly_white",
        )
        return fig

    values = values.where(solved)
    pair_count = 0
    bounds = []
    for label in values.columns[1:]:
        pairs = values[[reference, label]].dropna()
        if not pairs.empty:
            bounds.extend([pairs.min().min(), pairs.max().max()])
            pair_count += len(pairs)
        fig.add_trace(go.Scatter(
            x=pairs[reference], y=pairs[label], mode="markers", text=pairs.index,
            name=label, legendgroup=label,
            hovertemplate=(
                f"%{{text}}<br>{reference}: %{{x:,.3f}}<br>"
                f"{label}: %{{y:,.3f}}<extra></extra>"
            ),
            marker={"color": colors[label], "size": 8, "opacity": 0.75},
        ))
    if bounds:
        line = [min(bounds), max(bounds)]
        fig.add_trace(go.Scatter(
            x=line, y=line, mode="lines", name="Equal",
            line={"color": "#CC3333", "dash": "dash"}, hoverinfo="skip", showlegend=False,
        ))
    else:
        add_empty_annotation(fig, f"No shared solves with {unit} data")
    other = values.columns[1] if len(values.columns) == 2 else "Other runs"
    fig.update_layout(
        title=f"{title} ({pair_count} paired solves)",
        xaxis_title=f"{reference} ({unit})",
        yaxis_title=f"{other} ({unit})",
        template="plotly_white", hovermode="closest",
    )
    return fig


def proofs_found_figure(counts: pd.Series, totals: pd.Series, colors: dict[str, str]) -> go.Figure:
    fig = go.Figure(go.Bar(
        x=counts.index, y=counts,
        text=[f"{count} / {total}" for count, total in zip(counts, totals)],
        textposition="outside", cliponaxis=False,
        marker_color=list(colors.values()),
        hovertemplate="%{x}<br>Solved: %{text}<extra></extra>",
    ))
    fig.update_layout(
        title="Solved problems per run",
        xaxis={"type": "category"},
        yaxis={"title": "Solved problems", "rangemode": "tozero"},
        template="plotly_white",
    )
    return fig


def cactus_plot(runtimes: pd.DataFrame, colors: dict[str, str]) -> go.Figure:
    fig = go.Figure()
    for label, series in runtimes.items():
        times = series.dropna().sort_values()
        fig.add_trace(go.Scatter(
            x=list(range(1, len(times) + 1)), y=times, text=times.index, name=label,
            mode="lines+markers", line_color=colors[label], legendgroup=label,
            hovertemplate="%{text}<br>Rank %{x}, %{y:,.3f} s",
        ))
    if not runtimes.notna().any().any():
        add_empty_annotation(fig, "No solved problems with runtime data")
    fig.update_layout(
        title="Runtime for solved problems", xaxis_title="Problems solved",
        yaxis_title="Seconds", template="plotly_white",
    )
    return fig


def outcomes_figure(statuses: pd.DataFrame, solved: pd.DataFrame) -> go.Figure:
    if len(statuses.columns) == 1:
        counts = Counter(statuses.iloc[:, 0].dropna())
        title = "Problem statuses"
    else:
        shared = solved[statuses.notna().all(axis=1)]
        if len(shared) != len(statuses):
            print(f"Problem sets differ. Overlap uses {len(shared)} of {len(statuses)} distinct problems.")
        counts = Counter(
            " + ".join(shared.columns[mask]) or "None" for mask in shared.to_numpy(dtype=bool)
        )
        title = f"Solved-set overlap ({len(shared)} shared problems)"
    fig = go.Figure(go.Bar(
        x=list(counts), y=list(counts.values()), text=list(counts.values()),
        textposition="outside", cliponaxis=False, marker_color="#7A7A7A",
    ))
    if not counts:
        add_empty_annotation(fig, "No problems present in every run")
    fig.update_layout(
        title=title,
        xaxis={"type": "category"},
        yaxis={"title": "Problems", "rangemode": "tozero"},
        template="plotly_white",
    )
    return fig


def average_effort_figure(loops: pd.DataFrame, counts: pd.Series) -> go.Figure:
    comparable = loops.dropna()
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    if not comparable.empty:
        averages = comparable.mean()
        fig.add_trace(
            go.Bar(
                x=averages.index, y=averages, name="Avg. superposition given-clause loops",
                marker_color="#6A5ACD", text=[f"{value:,.1f}" for value in averages],
                textposition="outside", offsetgroup="effort",
            ),
            secondary_y=False,
        )
    fig.add_trace(
        go.Bar(
            x=counts.index, y=counts, name="Proofs found", marker_color="#D9534F",
            text=counts, textposition="outside", offsetgroup="solved",
        ),
        secondary_y=True,
    )
    fig.update_xaxes(type="category")
    fig.update_yaxes(title_text="Mean loops on common solves", secondary_y=False)
    fig.update_yaxes(title_text="Solved problems", secondary_y=True)
    fig.update_layout(
        title=f"Average effort and proofs found ({len(comparable)} common solves with loop data)",
        template="plotly_white", barmode="group",
    )
    return fig


def diagnostics_figure(results: pd.DataFrame, colors: dict[str, str]) -> go.Figure:
    fig = make_subplots(rows=1, cols=2, subplot_titles=("Symbol mapping", "Structural fallback"))
    for col, field in enumerate(("mapping_percentage", "structural_fallback_percentage"), start=1):
        for label, values in numeric_values(results, field).items():
            values = values.dropna()
            if not values.empty:
                fig.add_trace(go.Histogram(
                    x=values, name=label, nbinsx=20, marker_color=colors[label],
                ), row=1, col=col)
    fig.update_xaxes(title_text="Percent", range=[0, 100])
    fig.update_yaxes(title_text="Problems")
    fig.update_layout(title="Guidance diagnostics", template="plotly_white")
    return fig


def dashboard_figure(panels: Sequence[go.Figure], title: str) -> go.Figure:
    """Reuse the individual plots, with one legend entry per run."""
    fig = make_subplots(rows=3, cols=2, subplot_titles=[panel.layout.title.text for panel in panels])
    shown = set()
    for index, panel in enumerate(panels):
        row, col = index // 2 + 1, index % 2 + 1
        for trace in panel.data:
            fig.add_trace(trace, row=row, col=col)
            added = fig.data[-1]
            if trace.legendgroup:
                added.showlegend = trace.legendgroup not in shown
                shown.add(trace.legendgroup)
            else:
                added.showlegend = False
        for annotation in panel.layout.annotations:
            fig.add_annotation(
                text=annotation.text, x=0.5, y=0.5, xref="x domain", yref="y domain",
                showarrow=False, row=row, col=col,
            )
        fig.update_xaxes(panel.layout.xaxis.to_plotly_json(), automargin=True, row=row, col=col)
        fig.update_yaxes(panel.layout.yaxis.to_plotly_json(), row=row, col=col)
    fig.update_layout(title=title, template="plotly_white", height=1200, showlegend=True)
    return fig


def build_figures(results: pd.DataFrame) -> dict[str, go.Figure]:
    statuses = results.xs("status", level="field", axis="columns")
    solved = statuses.isin(SOLVED_STATUSES)
    counts = solved.sum()
    runs = statuses.columns
    # Space successive hues by the golden angle, without a fixed palette size.
    colors = {run: f"hsl({(210 + 137.508 * i) % 360:.2f},60%,44%)" for i, run in enumerate(runs)}
    metrics = {field: numeric_values(results, field) for field, *_ in METRICS}

    proofs = proofs_found_figure(counts, statuses.count(), colors)
    outcomes = outcomes_figure(statuses, solved)
    cactus = cactus_plot(metrics["runtime_seconds"].where(solved), colors)
    figures = {
        "proofs_found": proofs,
        "solved_overlap" if len(runs) > 1 else "statuses": outcomes,
        "average_effort_and_proofs": average_effort_figure(metrics["sup_num_of_loops"].where(solved), counts),
        "cactus_plot": cactus,
    }
    panels = [proofs, outcomes]
    for field, stem, title, unit in METRICS:
        panel = metric_figure(metrics[field], solved, colors, title, unit)
        panels.append(panel)
        figures[f"{stem}_comparison" if len(runs) > 1 else stem] = panel

    if {"mapping_percentage", "structural_fallback_percentage"}.intersection(results.columns.unique("field")):
        figures["guidance_diagnostics"] = diagnostics_figure(results, colors)
    title = runs[0] if len(runs) == 1 else f"{len(runs)} runs compared with {runs[0]}"
    dashboard = dashboard_figure([*panels, cactus], f"{title} ({len(results)} distinct problems)")
    return {"dashboard": dashboard, **figures}


def write_figures(
    figures: dict[str, go.Figure],
    output_dir: Path,
    *,
    include_plotlyjs: str,
    write_png: bool,
) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, figure in figures.items():
        html_path = output_dir / f"{name}.html"
        figure.write_html(
            html_path,
            include_plotlyjs=(True if include_plotlyjs == "inline" else "cdn"),
            full_html=True,
        )
        written.append(html_path)
        if write_png:
            png_path = output_dir / f"{name}.png"
            try:
                figure.write_image(png_path, width=1400, height=900, scale=2)
            except Exception as exc:
                raise RuntimeError("PNG export requires a working Kaleido installation") from exc
            written.append(png_path)
    return written


def newest_comparison(root: Path) -> Path | None:
    candidates = list(root.glob("adimen_comparison_*/comparison.csv"))
    return max(candidates, key=lambda path: path.stat().st_mtime) if candidates else None
