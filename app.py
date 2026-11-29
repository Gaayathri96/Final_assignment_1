"""ReviewLens - Streamlit UI. Business logic lives in the reviewlens package."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import pandas as pd
import streamlit as st

from reviewlens import charts
from reviewlens.aggregate import aggregate, render_report_text, theme_stats
from reviewlens.chains.classify import build_classify_chain
from reviewlens.chains.report import build_report_chain, generate_report
from reviewlens.config import get_settings
from reviewlens.export import EXPORT_COLUMNS, prepare_export, review_json, to_excel_csv
from reviewlens.llm import get_llm
from reviewlens.pipeline import classify_reviews, retry_needs_review
from reviewlens.schemas import Category, Language, Sentiment
from reviewlens.validation import load_csv, validate_reviews

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
SAMPLE_DIR = Path(__file__).parent / "sample_data"

st.set_page_config(page_title="ReviewLens", page_icon="🔎", layout="wide")
settings = get_settings()
state = st.session_state


# ---------------------------------------------------------------- helpers
def _reset_results() -> None:
    for key in ("enriched", "report", "report_error"):
        state.pop(key, None)


def _set_source(name: str, raw: bytes) -> None:
    digest = hashlib.sha256(raw).hexdigest()
    if state.get("source_hash") != digest:
        state.source_hash, state.source_name, state.source_raw = digest, name, raw
        _reset_results()


def _run_report(enriched: pd.DataFrame) -> None:
    state.pop("report_error", None)
    try:
        llm = get_llm(settings, effort=settings.report_effort, max_tokens=16000)
        chain = build_report_chain(llm)
        state.report = generate_report(enriched, chain, aggregate(enriched).period)
    except Exception as exc:  # noqa: BLE001 - show the error, keep the table
        logging.getLogger("app").exception("Report failed")
        state.report = None
        state.report_error = f"{type(exc).__name__}: {exc}"


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("🔎 ReviewLens")
    st.caption("Customer Feedback Analyzer")
    uploaded = st.file_uploader("Upload this week's reviews (CSV)", type=["csv"])
    st.caption("Columns: review_id, date, platform, rating, review_text")
    samples = sorted(p.name for p in SAMPLE_DIR.glob("*.csv"))
    sample = st.selectbox("…or use a sample file", ["—"] + samples)

    st.divider()
    st.caption(f"Model: `{settings.model}`  \nConcurrency: {settings.max_concurrency}")
    if settings.api_key_is_set:
        st.success("API key loaded from .env", icon="🔑")
    else:
        st.error("No API key. Put ANTHROPIC_API_KEY in .env and restart.", icon="🔑")

if uploaded is not None:
    _set_source(uploaded.name, uploaded.getvalue())
elif sample != "—":
    _set_source(sample, (SAMPLE_DIR / sample).read_bytes())

st.title("ReviewLens: Customer Feedback Analyzer")

if "source_raw" not in state:
    st.info("Upload a CSV of reviews or pick a sample file in the sidebar to start.")
    st.stop()

# ---------------------------------------------------------------- 01-02 upload + validate
try:
    validation = validate_reviews(load_csv(state.source_raw), max_rows=settings.max_rows)
except Exception as exc:  # noqa: BLE001
    st.error(f"Could not read **{state.source_name}**: {exc}")
    st.stop()

if not validation.ok:
    for err in validation.errors:
        st.error(err)
    st.stop()

reviews = validation.df
with st.expander(
    f"✅ **{state.source_name}**: {validation.rows_kept} of {validation.rows_read} rows ready",
    expanded="enriched" not in state,
):
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Dropped rows**")
        st.write(validation.dropped or "None")
    with c2:
        st.markdown("**Warnings**")
        st.write(validation.warnings or "None")
    st.dataframe(reviews.head(20), hide_index=True, width="stretch")

# ---------------------------------------------------------------- 03-05 analyse
if "enriched" not in state:
    n = len(reviews)
    st.write(f"This will make **{n + 1} LLM calls** ({n} reviews + 1 weekly report).")
    if st.button(f"Analyse {n} reviews", type="primary", disabled=not settings.api_key_is_set):
        bar = st.progress(0.0, text="Classifying reviews…")
        chain = build_classify_chain(get_llm(settings, effort=settings.classify_effort))
        state.enriched = classify_reviews(
            reviews,
            chain,
            max_concurrency=settings.max_concurrency,
            chunk_size=settings.batch_chunk_size,
            on_progress=lambda done, total: bar.progress(
                done / total, text=f"Classified {done} of {total} reviews"
            ),
        )
        bar.progress(1.0, text="Writing the weekly report…")
        with st.spinner("Writing the weekly report…"):
            _run_report(state.enriched)
        bar.empty()
        st.rerun()
    st.stop()

enriched: pd.DataFrame = state.enriched
agg = aggregate(enriched)

# ---------------------------------------------------------------- 06 dashboard
k = st.columns(5)
k[0].metric("Reviews analysed", f"{agg.analysed} / {agg.total_rows}")
k[1].metric("Negative", f"{agg.pct('sentiment', 'negative'):g}%")
k[2].metric("🚨 High urgency", agg.count("urgency", "high"))
k[3].metric("Avg rating", "—" if agg.avg_rating is None else f"★ {agg.avg_rating:.2f}")
k[4].metric("Needs review", agg.needs_review)

if agg.needs_review:
    if st.button(f"Retry {agg.needs_review} reviews marked needs_review"):
        with st.spinner("Retrying…"):
            chain = build_classify_chain(get_llm(settings, effort=settings.classify_effort))
            state.enriched = retry_needs_review(
                enriched,
                chain,
                max_concurrency=settings.max_concurrency,
                chunk_size=settings.batch_chunk_size,
            )
        st.rerun()

tab_dash, tab_reviews, tab_report = st.tabs(["📊 Dashboard", "📝 Reviews", "📄 Weekly report"])

with tab_dash:
    st.plotly_chart(charts.sentiment_split(agg), width="stretch")
    left, right = st.columns([3, 2])
    left.plotly_chart(charts.category_chart(agg), width="stretch")
    right.plotly_chart(charts.urgency_chart(agg), width="stretch")
    st.plotly_chart(charts.platform_chart(agg), width="stretch")
    with st.expander("Numbers behind the charts"):
        cols = st.columns(3)
        cols[0].dataframe(agg.sentiment, hide_index=True)
        cols[1].dataframe(agg.category, hide_index=True)
        cols[2].dataframe(agg.urgency, hide_index=True)
        st.dataframe(agg.category_by_sentiment)

with tab_reviews:
    f = st.columns([1.2, 1, 1, 1, 1])
    only_high = f[0].toggle("🚨 Show only HIGH urgency", value=False)
    platforms = f[1].multiselect("Platform", sorted(enriched["platform"].unique()))
    sentiments = f[2].multiselect("Sentiment", [s.value for s in Sentiment])
    categories = f[3].multiselect("Category", [c.value for c in Category])
    languages = f[4].multiselect("Language", [lang.value for lang in Language])

    view = enriched
    if only_high:
        view = view[view["urgency"] == "high"]
    for col, chosen in (
        ("platform", platforms),
        ("sentiment", sentiments),
        ("category", categories),
        ("language", languages),
    ):
        if chosen:
            view = view[view[col].isin(chosen)]

    shown = prepare_export(view)
    st.caption(f"Showing {len(shown)} of {len(enriched)} reviews")
    st.dataframe(
        shown,
        hide_index=True,
        width="stretch",
        column_order=EXPORT_COLUMNS,
        column_config={
            "review_text": st.column_config.TextColumn(width="large"),
            "summary": st.column_config.TextColumn(width="large"),
            "suggested_reply": st.column_config.TextColumn(width="large"),
        },
    )

    d1, d2 = st.columns(2)
    stem = Path(state.source_name).stem
    d1.download_button(
        "⬇️ Download ALL enriched reviews (CSV for Excel)",
        to_excel_csv(enriched),
        f"{stem}_enriched.csv",
        "text/csv",
        type="primary",
    )
    d2.download_button(
        f"⬇️ Download this filtered view ({len(shown)} rows)",
        to_excel_csv(view),
        f"{stem}_filtered.csv",
        "text/csv",
    )

    st.markdown("##### One review as JSON")
    pick = st.selectbox("Review", shown["review_id"].tolist(), label_visibility="collapsed")
    if pick:
        st.code(review_json(enriched.loc[enriched["review_id"] == pick].iloc[0]), language="json")

with tab_report:
    report = state.get("report")
    if report is None:
        st.warning(f"The weekly report could not be generated. {state.get('report_error', '')}")
        if st.button("Generate weekly report"):
            with st.spinner("Writing the weekly report…"):
                _run_report(enriched)
            st.rerun()
    else:
        text = render_report_text(agg, report, enriched)
        st.code(text, language=None)
        st.download_button(
            "⬇️ Download report (.txt)",
            text.encode("utf-8"),
            f"{Path(state.source_name).stem}_weekly_report.txt",
            "text/plain",
        )
        with st.expander("Which reviews are behind each complaint theme?"):
            for t in theme_stats(report.top_complaints, enriched, exclusive=True):
                st.markdown(f"**{t.title}** ({t.count}): {', '.join(t.review_ids)}")
        if st.button("Regenerate report"):
            with st.spinner("Writing the weekly report…"):
                _run_report(enriched)
            st.rerun()
