"""Drive the real Streamlit app end to end with a stub LLM (no API calls)."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import StubLLM, good_analysis
from streamlit.testing.v1 import AppTest

import reviewlens.llm
from reviewlens.schemas import WeeklyReport

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def _stub_get_llm(settings, **kwargs):
    def fn(prompt: str):
        if "weekly customer feedback report" in prompt:
            return {
                "top_complaints": [
                    {"title": "Late delivery", "category": "delivery", "review_ids": ["L-0001"]}
                ],
                "top_praises": [],
                "action_items": ["Do one.", "Do two.", "Do three."],
            }
        return good_analysis()

    return StubLLM(fn)


@pytest.fixture
def app(monkeypatch) -> AppTest:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setattr(reviewlens.llm, "get_llm", _stub_get_llm)
    return AppTest.from_file(APP, default_timeout=60)


def test_full_flow_on_240_rows(app: AppTest):
    app.run()
    assert not app.exception
    app.sidebar.selectbox[0].select("reviews_load_240.csv").run()
    assert not app.exception
    analyse = next(b for b in app.button if b.label.startswith("Analyse"))
    assert analyse.label == "Analyse 240 reviews"
    analyse.click().run()
    assert not app.exception

    metrics = {m.label: m.value for m in app.metric}
    assert metrics["Reviews analysed"] == "240 / 240"
    assert metrics["🚨 High urgency"] == "240"
    assert metrics["Needs review"] == "0"

    review_json, report = app.code[0].value, app.code[1].value
    assert '"suggested_reply"' in review_json and '"review_id": "L-' in review_json
    assert report.startswith("WEEKLY FEEDBACK REPORT | ")
    assert "Total reviews: 240" in report
    assert "URGENT: 240 reviews need a reply within 24 hours" in report

    app.toggle[0].set_value(True).run()
    assert not app.exception
    assert any("Showing 240 of 240 reviews" in c.value for c in app.caption)


def test_bad_csv_shows_missing_columns(app: AppTest, tmp_path, monkeypatch):
    app.run()
    # Inject a broken file straight into session state, as an upload would.
    app.session_state["source_hash"] = "x"
    app.session_state["source_name"] = "broken.csv"
    app.session_state["source_raw"] = b"id,text\n1,hello\n"
    app.run()
    assert any("Missing required column(s)" in e.value for e in app.error)


def test_weekly_report_schema_is_stubbed_correctly():
    # guard: the stub output above must stay valid for the real schema
    WeeklyReport.model_validate(_stub_get_llm(None).fn("weekly customer feedback report"))
