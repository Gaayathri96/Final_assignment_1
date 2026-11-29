import pandas as pd
from conftest import StubLLM, good_analysis

from reviewlens.chains.classify import SYSTEM_PROMPT, build_classify_chain
from reviewlens.pipeline import classify_reviews, retry_needs_review
from reviewlens.schemas import AI_COLUMNS, Category, Language, Sentiment, Urgency

# Matches only the user's review, not the few-shot example in the system prompt.
TANGLISH = "<review>\nSaapadu"


def test_prompt_lists_every_allowed_value():
    for enum in (Sentiment, Category, Urgency, Language):
        for member in enum:
            assert member.value in SYSTEM_PROMPT


def test_uses_native_structured_output():
    llm = StubLLM(lambda _: good_analysis())
    build_classify_chain(llm, backoff=False)
    assert llm.structured_kwargs == {"method": "json_schema"}


def test_all_six_fields_filled(reviews):
    chain = build_classify_chain(StubLLM(lambda _: good_analysis()), backoff=False)
    out = classify_reviews(reviews, chain)
    assert (out["analysis_status"] == "ok").all()
    assert out[list(AI_COLUMNS)].notna().all().all()
    assert len(AI_COLUMNS) == 6


def test_review_text_reaches_prompt_inside_tags(reviews):
    seen: list[str] = []

    def fn(prompt: str):
        seen.append(prompt)
        return good_analysis()

    classify_reviews(reviews, build_classify_chain(StubLLM(fn), backoff=False))
    assert any("<review>\nSaapadu nalla irundhuchu" in p for p in seen)
    assert any("Star rating: 1/5" in p for p in seen)


def test_invalid_value_is_retried_then_succeeds(reviews):
    attempts: dict[str, int] = {}

    def fn(prompt: str):
        key = prompt[-40:]
        attempts[key] = attempts.get(key, 0) + 1
        if attempts[key] == 1:
            return good_analysis(category="hygiene")  # not in the allowed list
        return good_analysis()

    out = classify_reviews(reviews, build_classify_chain(StubLLM(fn), backoff=False))
    assert (out["analysis_status"] == "ok").all()
    assert set(attempts.values()) == {2}


def test_persistent_failure_marks_needs_review_without_crashing(reviews):
    def fn(prompt: str):
        if TANGLISH in prompt:
            return good_analysis(urgency="URGENT!!")
        return good_analysis()

    llm = StubLLM(fn)
    out = classify_reviews(reviews, build_classify_chain(llm, max_attempts=3, backoff=False))
    status = dict(zip(out["review_id"], out["analysis_status"], strict=True))
    assert status == {"R-1041": "ok", "R-1042": "ok", "R-1043": "needs_review"}
    assert out.loc[out["review_id"] == "R-1043", "category"].isna().all()
    assert llm.calls == 2 + 3


def test_240_rows_in_chunks_with_progress():
    n = 240
    df = pd.DataFrame(
        {
            "review_id": [f"L-{i}" for i in range(n)],
            "date": pd.to_datetime(["2026-10-01"] * n),
            "platform": ["Swiggy"] * n,
            "rating": pd.array([3] * n, dtype="Int64"),
            "review_text": [f"review {i}" for i in range(n)],
        }
    )

    def fn(prompt: str):
        if "<review>\nreview 7\n</review>" in prompt:
            raise RuntimeError("API down")  # one review keeps failing
        return good_analysis()

    progress: list[int] = []
    out = classify_reviews(
        df,
        build_classify_chain(StubLLM(fn), backoff=False),
        chunk_size=25,
        max_concurrency=8,
        on_progress=lambda d, t: progress.append(d),
    )
    assert len(out) == n
    assert (out["analysis_status"] == "needs_review").sum() == 1
    assert progress[-1] == n and len(progress) == 10


def test_retry_needs_review_only_reruns_failed(reviews):
    fail = {"on": True}

    def fn(prompt: str):
        if fail["on"] and TANGLISH in prompt:
            raise RuntimeError("boom")
        return good_analysis(category="price") if TANGLISH in prompt else good_analysis()

    first = classify_reviews(reviews, build_classify_chain(StubLLM(fn), backoff=False))
    assert (first["analysis_status"] == "needs_review").sum() == 1
    fail["on"] = False
    llm = StubLLM(fn)
    second = retry_needs_review(first, build_classify_chain(llm, backoff=False))
    assert (second["analysis_status"] == "ok").all()
    assert second.loc[second["review_id"] == "R-1043", "category"].item() == "price"
    assert llm.calls == 1
