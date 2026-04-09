"""
Chart renderer: maps chart manifest specs to plotly figures.
Produces both interactive HTML and static PNG per chart.
"""
from __future__ import annotations

import io
import logging
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import plotly.express as px

logger = logging.getLogger(__name__)


def render_chart(df: pd.DataFrame, spec: dict[str, Any]) -> tuple[bytes, bytes]:
    """
    Render a chart from a spec dict.
    Returns (html_bytes, png_bytes).
    """
    chart_type = spec.get("chart_type", "bar")
    title = spec.get("title", "Chart")
    x_col = spec.get("x_column")
    y_col = spec.get("y_column")
    agg = spec.get("aggregation", "sum")

    # Validate columns exist
    if x_col and x_col not in df.columns:
        x_col = None
    if y_col and y_col not in df.columns:
        y_col = None

    fig = _build_figure(df, chart_type, title, x_col, y_col, agg)

    # HTML export (self-contained, includes plotly.js inline)
    html_bytes = fig.to_html(full_html=True, include_plotlyjs="cdn").encode("utf-8")

    # PNG export via kaleido
    try:
        png_bytes = fig.to_image(format="png", width=1200, height=700, scale=2)
    except Exception as exc:
        logger.warning("PNG export failed (kaleido may not be installed): %s", exc)
        png_bytes = b""

    return html_bytes, png_bytes


def _build_figure(df: pd.DataFrame, chart_type: str, title: str, x_col, y_col, agg: str) -> go.Figure:
    """Dispatch to the correct plotly chart builder."""
    agg_func = agg if agg in _VALID_AGGS else "sum"

    if chart_type in ("bar", "horizontal_bar"):
        return _bar_chart(df, title, x_col, y_col, agg_func, horizontal=(chart_type == "horizontal_bar"))

    if chart_type == "line":
        return _line_chart(df, title, x_col, y_col, agg_func)

    if chart_type == "pie":
        return _pie_chart(df, title, x_col)

    if chart_type == "scatter":
        return _scatter_chart(df, title, x_col, y_col)

    if chart_type == "heatmap":
        return _heatmap(df, title, x_col, y_col, agg_func)

    # Fallback
    return _bar_chart(df, title, x_col, y_col, agg_func)


_VALID_AGGS = frozenset({"sum", "count", "mean", "max", "min"})


def _bar_chart(df, title, x_col, y_col, agg_func, horizontal=False) -> go.Figure:
    if x_col and y_col:
        grouped = df.groupby(x_col)[y_col].agg(agg_func).reset_index().sort_values(y_col, ascending=False).head(15)
        if horizontal:
            fig = px.bar(grouped, x=y_col, y=x_col, orientation="h", title=title)
        else:
            fig = px.bar(grouped, x=x_col, y=y_col, title=title)
    elif x_col:
        counts = df[x_col].value_counts().head(15).reset_index()
        counts.columns = [x_col, "count"]
        fig = px.bar(counts, x=x_col, y="count", title=title)
    else:
        fig = go.Figure()
        fig.update_layout(title=title)
    return fig


def _line_chart(df, title, x_col, y_col, agg_func) -> go.Figure:
    if x_col and y_col:
        grouped = df.groupby(x_col)[y_col].agg(agg_func).reset_index()
        fig = px.line(grouped, x=x_col, y=y_col, title=title, markers=True)
    elif x_col:
        counts = df[x_col].value_counts().sort_index().reset_index()
        counts.columns = [x_col, "count"]
        fig = px.line(counts, x=x_col, y="count", title=title, markers=True)
    else:
        fig = go.Figure()
        fig.update_layout(title=title)
    return fig


def _pie_chart(df, title, x_col) -> go.Figure:
    if x_col:
        counts = df[x_col].value_counts().head(10)
        fig = px.pie(values=counts.values, names=counts.index, title=title, hole=0.3)
    else:
        fig = go.Figure()
        fig.update_layout(title=title)
    return fig


def _scatter_chart(df, title, x_col, y_col) -> go.Figure:
    if x_col and y_col:
        numeric_df = df[[x_col, y_col]].apply(pd.to_numeric, errors="coerce").dropna()
        fig = px.scatter(numeric_df, x=x_col, y=y_col, title=title)
    else:
        fig = go.Figure()
        fig.update_layout(title=title)
    return fig


def _heatmap(df, title, x_col, y_col, agg_func) -> go.Figure:
    if x_col and y_col:
        pivot = df.groupby([x_col, y_col]).size().unstack(fill_value=0)
        fig = px.imshow(pivot, title=title, aspect="auto")
    else:
        fig = go.Figure()
        fig.update_layout(title=title)
    return fig
