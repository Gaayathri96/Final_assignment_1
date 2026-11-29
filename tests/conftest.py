"""Test helpers: a stub chat model so no test ever calls the real API."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from langchain_core.prompt_values import PromptValue
from langchain_core.runnables import RunnableLambda

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from reviewlens.validation import validate_reviews  # noqa: E402


class StubLLM:
    """Mimics ChatAnthropic.with_structured_output: fn(prompt_text) -> dict, then validated."""

    def __init__(self, fn: Callable[[str], dict[str, Any]]):
        self.fn = fn
        self.calls = 0
        self.structured_kwargs: dict[str, Any] = {}

    def with_structured_output(self, schema: type, **kwargs: Any) -> RunnableLambda:
        self.structured_kwargs = kwargs

        def run(prompt: PromptValue) -> Any:
            self.calls += 1
            return schema.model_validate(self.fn(prompt.to_string()))

        return RunnableLambda(run)


def good_analysis(**overrides: Any) -> dict[str, Any]:
    data = {
        "sentiment": "negative",
        "category": "delivery",
        "urgency": "high",
        "language": "English",
        "summary": "Order arrived 70 minutes late and the food was cold.",
        "suggested_reply": "We are really sorry your order reached late and cold.",
    }
    data.update(overrides)
    return data


@pytest.fixture
def raw_reviews() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "review_id": ["R-1041", "R-1042", "R-1043"],
            "date": ["2026-10-03", "2026-10-03", "2026-10-04"],
            "platform": ["Zomato", "Swiggy", "Google"],
            "rating": ["5", "1", "2"],
            "review_text": [
                "Biryani was amazing, packing also neat. Will order again!",
                "Ordered at 8pm, came at 9:10. Food fully cold. Very bad.",
                "Saapadu nalla irundhuchu but bill la extra charge pottanga",
            ],
        }
    )


@pytest.fixture
def reviews(raw_reviews: pd.DataFrame) -> pd.DataFrame:
    return validate_reviews(raw_reviews).df
