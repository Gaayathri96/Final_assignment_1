"""Plotly figures for the dashboard. Colors follow the role of the data:

- sentiment is polarity -> diverging pair (blue positive, red negative, gray neutral)
- urgency is status     -> reserved status colors, always shown with text labels
- platform volume       -> single-series magnitude, one hue
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from reviewlens.aggregate import Aggregates
from reviewlens.schemas import Sentiment

SENTIMENT_COLORS = {"positive": "#257de0", "neutral": "#a3a3a3", "negative": "#ec4647"}
URGENCY_COLORS = {"high": "#dc3c3d", "medium": "#f18a59", "low": "#0aac23"}
SERIES_1 = "#257de0"
FONT = "system-ui, -apple-system, Segoe UI, sans-serif"


def _layout(fig: go.Figure, title: str, height: int = 320) -> go.Figure:
    fig.update_layout(
        title={"text": title, "x": 0, "font": {"size": 15}},
        height=height,
        margin={"l": 8, "r": 8, "t": 48, "b": 8},
        font={"family": FONT},
        legend={"orientation": "h", "y": -0.15, "x": 0},
        hoverlabel={"font": {"family": FONT}},
        bargap=0.35,
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=False)
    return fig


def sentiment_split(agg: Aggregates) -> go.Figure:
    """One 100% bar: share of positive / neutral / negative, labelled directly."""
    fig = go.Figure()
    for row in agg.sentiment.itertuples():
        fig.add_bar(
            y=["Reviews"],
            x=[row.pct],
            name=row.value.title(),
            orientation="h",
            marker={"color": SENTIMENT_COLORS[row.value], "line": {"width": 2, "color": "white"}},
            text=[f"{row.value.title()} {row.pct:g}%" if row.pct >= 8 else ""],
            textposition="inside",
            insidetextfont={"color": "white"},
            hovertemplate=f"{row.value.title()}: {row.count} reviews ({row.pct:g}%)<extra></extra>",
        )
    fig.update_layout(barmode="stack")
    fig.update_xaxes(range=[0, 100], ticksuffix="%", visible=False)
    fig.update_yaxes(visible=False)
    return _layout(fig, "Sentiment split", height=170)


def category_chart(agg: Aggregates) -> go.Figure:
    """Horizontal bars per category, stacked by sentiment, largest category on top."""
    cross = agg.category_by_sentiment
    order = cross.sum(axis=1).sort_values().index.tolist()
    fig = go.Figure()
    for s in [v.value for v in Sentiment]:
        fig.add_bar(
            y=order,
            x=cross.loc[order, s],
            name=s.title(),
            orientation="h",
            marker={"color": SENTIMENT_COLORS[s], "line": {"width": 2, "color": "white"}},
            hovertemplate="%{y}: %{x} " + s + "<extra></extra>",
        )
    totals = cross.loc[order].sum(axis=1)
    fig.add_scatter(
        y=order,
        x=totals,
        mode="text",
        text=[f"  {int(t)}" for t in totals],
        textposition="middle right",
        showlegend=False,
        hoverinfo="skip",
    )
    fig.update_layout(barmode="stack")
    fig.update_xaxes(title="Reviews", rangemode="tozero")
    return _layout(fig, "Reviews by category", height=340)


def urgency_chart(agg: Aggregates) -> go.Figure:
    """Counts per urgency level with status colors and text labels."""
    t = agg.urgency
    fig = go.Figure(
        go.Bar(
            x=[v.upper() for v in t["value"]],
            y=t["count"],
            marker={"color": [URGENCY_COLORS[v] for v in t["value"]]},
            text=[f"{c} ({p:g}%)" for c, p in zip(t["count"], t["pct"], strict=True)],
            textposition="outside",
            hovertemplate="%{x}: %{y} reviews<extra></extra>",
            showlegend=False,
        )
    )
    fig.update_yaxes(visible=False, rangemode="tozero")
    return _layout(fig, "Urgency")


def platform_chart(agg: Aggregates) -> go.Figure:
    """Review volume per platform, with average rating in the label."""
    t: pd.DataFrame = agg.avg_rating_by_platform
    labels = [
        f"{int(n)}" + ("" if pd.isna(r) else f" · ★{r:.1f}")
        for n, r in zip(t["reviews"], t["avg_rating"], strict=True)
    ]
    fig = go.Figure(
        go.Bar(
            x=t["platform"],
            y=t["reviews"],
            marker={"color": SERIES_1},
            text=labels,
            textposition="outside",
            showlegend=False,
            hovertemplate="%{x}: %{y} reviews<extra></extra>",
        )
    )
    fig.update_yaxes(visible=False, rangemode="tozero")
    return _layout(fig, "Reviews by platform (★ = avg rating)")
