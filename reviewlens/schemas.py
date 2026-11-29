"""Pydantic models and the allowed values for every LLM output field.

The enums here are the single source of truth: prompts list their values and
Pydantic rejects anything outside them, which triggers a retry.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class Sentiment(StrEnum):
    positive = "positive"
    neutral = "neutral"
    negative = "negative"


class Category(StrEnum):
    food_quality = "food_quality"
    delivery = "delivery"
    price = "price"
    staff = "staff"
    packaging = "packaging"
    app = "app"


class Urgency(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"


class Language(StrEnum):
    english = "English"
    tamil = "Tamil"
    tanglish = "Tanglish"
    other = "Other"


def _non_empty(value: str) -> str:
    value = " ".join(value.split())
    if not value:
        raise ValueError("must not be empty")
    return value


class ReviewAnalysis(BaseModel):
    """Structured result for one review (output of the classify chain)."""

    sentiment: Sentiment = Field(description="Overall customer mood.")
    category: Category = Field(description="The one department that should act on this review.")
    urgency: Urgency = Field(description="high = reply today.")
    language: Language = Field(description="Language the review is written in.")
    summary: str = Field(
        description="One English sentence (max 25 words) saying what happened. "
        "Always English, even for Tamil or Tanglish reviews."
    )
    suggested_reply: str = Field(
        description="Polite, ready-to-post reply in English (max 80 words)."
    )

    _clean = field_validator("summary", "suggested_reply")(_non_empty)


AI_COLUMNS: tuple[str, ...] = tuple(ReviewAnalysis.model_fields)  # 6 fields, schema order


class Theme(BaseModel):
    """A group of reviews about the same issue or praise, found by the report chain."""

    title: str = Field(
        description="Short label for the theme, 2-6 words, no numbers (e.g. 'Late delivery')."
    )
    category: Category
    review_ids: list[str] = Field(
        description="review_id of EVERY review in the input that belongs to this theme."
    )
    note: str = Field(
        default="",
        description="Optional short context without any numbers (e.g. 'mostly dinner orders').",
    )

    _clean_title = field_validator("title")(_non_empty)


class WeeklyReport(BaseModel):
    """LLM part of the weekly report. It holds no counts: pandas computes every number."""

    top_complaints: list[Theme] = Field(description="The 3 biggest complaint themes.")
    top_praises: list[Theme] = Field(description="Up to 3 biggest praise themes.")
    action_items: list[str] = Field(
        description="Exactly 3 concrete, specific actions for the manager, most important first."
    )

    @field_validator("top_complaints", "top_praises")
    @classmethod
    def _max_three(cls, themes: list[Theme]) -> list[Theme]:
        return themes[:3]

    @field_validator("action_items")
    @classmethod
    def _exactly_three(cls, items: list[str]) -> list[str]:
        items = [" ".join(i.split()) for i in items if i.strip()]
        if len(items) != 3:
            raise ValueError(f"expected exactly 3 action items, got {len(items)}")
        return items
