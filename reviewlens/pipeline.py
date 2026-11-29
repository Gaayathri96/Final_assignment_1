"""Step 03 driver: classify every review in batches without ever crashing the run."""

from __future__ import annotations

import logging
from collections.abc import Callable

import pandas as pd
from langchain_core.runnables import Runnable

from reviewlens.schemas import AI_COLUMNS, ReviewAnalysis

logger = logging.getLogger(__name__)

STATUS_OK = "ok"
STATUS_NEEDS_REVIEW = "needs_review"
ProgressFn = Callable[[int, int], None]


def _to_input(row: pd.Series) -> dict[str, str]:
    rating = row["rating"]
    return {
        "platform": str(row["platform"]),
        "rating": "not given" if pd.isna(rating) else f"{int(rating)}/5",
        "review_text": str(row["review_text"]),
    }


def _coerce(result: object) -> ReviewAnalysis:
    """Accept a ReviewAnalysis or a dict; anything else (an exception) is a failure."""
    if isinstance(result, ReviewAnalysis):
        return result
    if isinstance(result, dict):
        return ReviewAnalysis.model_validate(result)
    if isinstance(result, BaseException):
        raise result
    raise TypeError(f"Unexpected chain output: {type(result).__name__}")


def classify_reviews(
    df: pd.DataFrame,
    chain: Runnable,
    *,
    max_concurrency: int = 5,
    chunk_size: int = 25,
    on_progress: ProgressFn | None = None,
) -> pd.DataFrame:
    """Run the classify chain on every row and add the 6 AI columns + analysis_status.

    Reviews are sent with chain.batch(max_concurrency=...). The chain retries a failing
    review on its own; a review that still fails is marked "needs_review" and the run
    carries on.

    Args:
        df: Validated reviews (from validation.validate_reviews).
        chain: Runnable from build_classify_chain.
        max_concurrency: Parallel API calls.
        chunk_size: Reviews per batch call (one progress update per chunk).
        on_progress: Called with (done, total) after each chunk.

    Returns:
        A copy of df with columns sentiment, category, urgency, language, summary,
        suggested_reply and analysis_status.
    """
    out = df.copy().reset_index(drop=True)
    for col in AI_COLUMNS:
        out[col] = pd.Series([None] * len(out), dtype="object")
    out["analysis_status"] = STATUS_NEEDS_REVIEW

    total = len(out)
    for start in range(0, total, chunk_size):
        idx = list(range(start, min(start + chunk_size, total)))
        inputs = [_to_input(out.loc[i]) for i in idx]
        results = chain.batch(
            inputs, config={"max_concurrency": max_concurrency}, return_exceptions=True
        )
        for i, result in zip(idx, results, strict=True):
            try:
                analysis = _coerce(result)
            except Exception as exc:  # noqa: BLE001 - any failure -> needs_review
                logger.warning(
                    "Review %s needs review: %s", out.at[i, "review_id"], type(exc).__name__
                )
                continue
            for col, value in analysis.model_dump(mode="json").items():
                out.at[i, col] = value
            out.at[i, "analysis_status"] = STATUS_OK
        if on_progress:
            on_progress(idx[-1] + 1, total)
    return out


def retry_needs_review(df: pd.DataFrame, chain: Runnable, **kwargs: object) -> pd.DataFrame:
    """Re-run only the needs_review rows and merge the results back."""
    mask = df["analysis_status"] == STATUS_NEEDS_REVIEW
    if not mask.any():
        return df
    redone = classify_reviews(df.loc[mask].drop(columns=list(AI_COLUMNS)), chain, **kwargs)
    out = df.copy()
    redone.index = df.index[mask]
    out.loc[mask, list(redone.columns)] = redone
    return out
