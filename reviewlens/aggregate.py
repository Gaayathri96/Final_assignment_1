"""Step 04: every number shown in the app and the report is computed here, in pandas."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from reviewlens.config import PLATFORMS
from reviewlens.schemas import Category, Language, Sentiment, Theme, Urgency, WeeklyReport


def count_table(series: pd.Series, order: list[str]) -> pd.DataFrame:
    """Counts and percentages for every allowed value (zeros included), in a fixed order."""
    counts = series.value_counts().reindex(order, fill_value=0)
    total = int(counts.sum())
    pct = (counts / total * 100).round(1) if total else counts.astype(float)
    return pd.DataFrame({"value": order, "count": counts.to_numpy(), "pct": pct.to_numpy()})


@dataclass
class Aggregates:
    """All dashboard and report numbers. Percentages use analysed (ok) reviews as the base."""

    total_rows: int
    analysed: int
    needs_review: int
    period: str
    sentiment: pd.DataFrame
    category: pd.DataFrame
    urgency: pd.DataFrame
    language: pd.DataFrame
    platform: pd.DataFrame
    category_by_sentiment: pd.DataFrame
    avg_rating: float | None
    avg_rating_by_platform: pd.DataFrame

    def pct(self, table: str, value: str) -> float:
        t: pd.DataFrame = getattr(self, table)
        return float(t.loc[t["value"] == value, "pct"].iloc[0])

    def count(self, table: str, value: str) -> int:
        t: pd.DataFrame = getattr(self, table)
        return int(t.loc[t["value"] == value, "count"].iloc[0])


def format_period(dates: pd.Series) -> str:
    """'29 Sep to 5 Oct 2026' from a datetime column (or 'Unknown dates')."""
    d = pd.to_datetime(dates, errors="coerce").dropna()
    if d.empty:
        return "Unknown dates"
    lo, hi = d.min(), d.max()
    lo_fmt = f"{lo.day} {lo:%b}" + ("" if lo.year == hi.year else f" {lo.year}")
    return f"{lo_fmt} to {hi.day} {hi:%b %Y}"


def aggregate(df: pd.DataFrame) -> Aggregates:
    """Compute counts and percentages from an enriched DataFrame."""
    ok = df[df["analysis_status"] == "ok"]
    sentiments = [s.value for s in Sentiment]
    categories = [c.value for c in Category]

    cross = (
        pd.crosstab(ok["category"], ok["sentiment"])
        .reindex(index=categories, columns=sentiments, fill_value=0)
        .rename_axis(index="category", columns="sentiment")
    )
    rating = pd.to_numeric(df["rating"], errors="coerce")
    by_platform = (
        df.assign(_r=rating)
        .groupby("platform", observed=True)
        .agg(reviews=("review_id", "count"), avg_rating=("_r", "mean"))
        .reindex(list(PLATFORMS))
        .dropna(subset=["reviews"])
        .reset_index()
    )
    by_platform["avg_rating"] = by_platform["avg_rating"].round(2)

    return Aggregates(
        total_rows=len(df),
        analysed=len(ok),
        needs_review=int((df["analysis_status"] != "ok").sum()),
        period=format_period(df["date"]),
        sentiment=count_table(ok["sentiment"], sentiments),
        category=count_table(ok["category"], categories),
        urgency=count_table(ok["urgency"], [u.value for u in Urgency]),
        language=count_table(ok["language"], [lang.value for lang in Language]),
        platform=count_table(df["platform"], list(PLATFORMS)),
        category_by_sentiment=cross,
        avg_rating=None if rating.dropna().empty else round(float(rating.mean()), 2),
        avg_rating_by_platform=by_platform,
    )


@dataclass
class ThemeStat:
    """A report theme with its pandas-computed numbers."""

    title: str
    category: str
    note: str
    count: int
    top_platform: str | None
    top_platform_share: float
    review_ids: list[str]

    def detail(self) -> str:
        """e.g. 'mostly Swiggy' when one platform has at least half the reviews."""
        parts = []
        if self.top_platform and self.top_platform_share >= 50:
            parts.append(f"mostly {self.top_platform}")
        if self.note:
            parts.append(self.note)
        return ", ".join(parts)


def theme_stats(themes: list[Theme], df: pd.DataFrame, *, exclusive: bool) -> list[ThemeStat]:
    """Count each theme's reviews in pandas, using only real, analysed review_ids.

    Args:
        themes: Themes from the report chain.
        df: Enriched DataFrame.
        exclusive: If True a review is counted in the first theme that claims it only.

    Returns:
        ThemeStats sorted by count (largest first), empty themes removed.
    """
    ok = df[df["analysis_status"] == "ok"].set_index("review_id")
    seen: set[str] = set()
    stats: list[ThemeStat] = []
    for theme in themes:
        ids = [i for i in dict.fromkeys(theme.review_ids) if i in ok.index]
        if exclusive:
            ids = [i for i in ids if i not in seen]
            seen.update(ids)
        if not ids:
            continue
        platforms = ok.loc[ids, "platform"].value_counts()
        stats.append(
            ThemeStat(
                title=theme.title,
                category=theme.category.value,
                note=theme.note.strip(),
                count=len(ids),
                top_platform=str(platforms.index[0]),
                top_platform_share=round(float(platforms.iloc[0]) / len(ids) * 100, 1),
                review_ids=ids,
            )
        )
    return sorted(stats, key=lambda s: s.count, reverse=True)


def render_report_text(agg: Aggregates, report: WeeklyReport, df: pd.DataFrame) -> str:
    """Plain-text weekly report in the brief's format. All numbers come from pandas."""
    complaints = theme_stats(report.top_complaints, df, exclusive=True)
    praises = theme_stats(report.top_praises, df, exclusive=False)
    high = agg.count("urgency", "high")

    lines = [
        f"WEEKLY FEEDBACK REPORT | {agg.period}",
        f"Total reviews: {agg.total_rows}   "
        + "   ".join(
            f"{s.title()} {agg.pct('sentiment', s):g}%" for s in [v.value for v in Sentiment]
        ),
    ]
    if agg.needs_review:
        lines.append(
            f"({agg.needs_review} reviews could not be analysed and are marked needs_review)"
        )

    lines += ["", f"TOP {len(complaints)} COMPLAINTS" if complaints else "TOP COMPLAINTS: none"]
    for n, c in enumerate(complaints, 1):
        label = f"{n}. {c.title} "
        detail = f" ({c.detail()})" if c.detail() else ""
        lines.append(
            f"{label.ljust(30, '.')} {c.count} review{'s' if c.count != 1 else ''}{detail}"
        )

    lines += ["", "TOP PRAISE"]
    lines.append(
        ", ".join(f"{p.title} ({p.count} mention{'s' if p.count != 1 else ''})" for p in praises)
        or "none this week"
    )

    lines += ["", f"URGENT: {high} review{'s' if high != 1 else ''} need a reply within 24 hours"]
    lines += ["", "ACTION ITEMS"]
    lines += [f"{n}. {item}" for n, item in enumerate(report.action_items, 1)]
    return "\n".join(lines)
