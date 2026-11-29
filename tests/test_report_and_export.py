import pandas as pd
import pytest
from conftest import StubLLM, good_analysis
from pydantic import ValidationError

from reviewlens.aggregate import aggregate, format_period, render_report_text, theme_stats
from reviewlens.chains.classify import build_classify_chain
from reviewlens.chains.report import build_report_chain, build_review_lines, generate_report
from reviewlens.export import EXPORT_COLUMNS, to_excel_csv
from reviewlens.pipeline import classify_reviews
from reviewlens.schemas import WeeklyReport


def _enriched(reviews: pd.DataFrame) -> pd.DataFrame:
    by_text = {
        "Biryani": good_analysis(
            sentiment="positive",
            category="food_quality",
            urgency="low",
            summary="Customer loved the biryani and neat packing.",
        ),
        "Ordered at 8pm": good_analysis(),
        "Saapadu": good_analysis(
            category="price",
            urgency="medium",
            language="Tanglish",
            summary="Food was good but extra charges were added to the bill.",
        ),
    }

    def fn(prompt: str):
        return next(v for k, v in by_text.items() if f"<review>\n{k}" in prompt)

    return classify_reviews(reviews, build_classify_chain(StubLLM(fn), backoff=False))


REPORT = {
    "top_complaints": [
        {"title": "Late delivery", "category": "delivery", "review_ids": ["R-1042", "FAKE-1"]},
        {
            "title": "Extra charges on bill",
            "category": "price",
            "review_ids": ["R-1043", "R-1042"],
            "note": "Tanglish reviews",
        },
    ],
    "top_praises": [
        {"title": "Biryani taste", "category": "food_quality", "review_ids": ["R-1041"]},
    ],
    "action_items": [
        "Add one extra delivery rider for the 8pm to 10pm slot.",
        "Show packing and service charges clearly on the menu.",
        "Reply to all urgent reviews today using the suggested replies.",
    ],
}


def test_aggregate_counts_and_percentages(reviews):
    agg = aggregate(_enriched(reviews))
    assert agg.total_rows == 3 and agg.analysed == 3
    assert agg.count("sentiment", "negative") == 2
    assert agg.pct("sentiment", "negative") == 66.7
    assert agg.pct("sentiment", "positive") == 33.3
    assert agg.count("urgency", "high") == 1
    assert agg.category["count"].sum() == 3
    assert agg.period == "3 Oct to 4 Oct 2026"
    assert agg.avg_rating == pytest.approx(2.67)


def test_format_period_across_years():
    assert format_period(pd.Series(pd.to_datetime(["2025-12-29", "2026-01-04"]))) == (
        "29 Dec 2025 to 4 Jan 2026"
    )


def test_report_numbers_come_from_pandas(reviews):
    df = _enriched(reviews)
    llm = StubLLM(lambda _: REPORT)
    report = generate_report(df, build_report_chain(llm, backoff=False), "3 Oct to 4 Oct 2026")
    stats = theme_stats(report.top_complaints, df, exclusive=True)
    # FAKE-1 ignored; R-1042 counted once (first theme claims it)
    assert [(s.title, s.count) for s in stats] == [
        ("Late delivery", 1),
        ("Extra charges on bill", 1),
    ]
    text = render_report_text(aggregate(df), report, df)
    assert text.startswith("WEEKLY FEEDBACK REPORT | 3 Oct to 4 Oct 2026")
    assert "Total reviews: 3   Positive 33.3%   Neutral 0%   Negative 66.7%" in text
    assert "1 review (mostly Swiggy)" in text
    assert "Biryani taste (1 mention)" in text
    assert "URGENT: 1 review need a reply within 24 hours" in text
    assert "3. Reply to all urgent reviews today" in text


def test_report_requires_exactly_three_actions():
    bad = {**REPORT, "action_items": ["only one"]}
    with pytest.raises(ValidationError):
        WeeklyReport.model_validate(bad)


def test_report_input_has_ids_not_raw_text(reviews):
    lines = build_review_lines(_enriched(reviews))
    assert "R-1043 | Google | 2 | negative | price | medium |" in lines
    assert "Saapadu" not in lines  # summaries, not raw text


def test_export_excel_csv(reviews):
    df = _enriched(reviews)
    df.loc[2, "review_text"] = "சாப்பாடு நல்லா இருந்தது"
    data = to_excel_csv(df)
    assert data.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM -> Excel reads Tamil correctly
    text = data.decode("utf-8-sig")
    assert text.splitlines()[0] == ",".join(EXPORT_COLUMNS)
    assert "சாப்பாடு நல்லா இருந்தது" in text
    ids = [line.split(",")[0] for line in text.splitlines()[1:]]
    assert ids == ["R-1042", "R-1043", "R-1041"]  # high, medium, low
    assert ",2026-10-03," in text
