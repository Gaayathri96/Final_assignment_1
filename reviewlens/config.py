"""Settings loaded from environment variables (and a local .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

REQUIRED_COLUMNS: tuple[str, ...] = ("review_id", "date", "platform", "rating", "review_text")
PLATFORMS: tuple[str, ...] = ("Google", "Zomato", "Swiggy", "Amazon", "Other")
PLACEHOLDER_KEY_MARKERS: tuple[str, ...] = ("REPLACE-ME", "your-key", "xxx")


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for ReviewLens."""

    api_key: str
    model: str
    classify_effort: str
    report_effort: str
    max_concurrency: int
    batch_chunk_size: int
    max_rows: int

    @property
    def api_key_is_set(self) -> bool:
        """True when a non-placeholder API key is configured."""
        key = self.api_key.strip()
        return bool(key) and not any(m.lower() in key.lower() for m in PLACEHOLDER_KEY_MARKERS)


def get_settings() -> Settings:
    """Read settings from the environment, loading .env first if present."""
    load_dotenv(override=False)
    return Settings(
        api_key=os.getenv("ANTHROPIC_API_KEY", ""),
        model=os.getenv("REVIEWLENS_MODEL", "claude-opus-5-5"),
        classify_effort=os.getenv("CLASSIFY_EFFORT", "low"),
        report_effort=os.getenv("REPORT_EFFORT", "medium"),
        max_concurrency=max(1, _int_env("MAX_CONCURRENCY", 5)),
        batch_chunk_size=max(1, _int_env("BATCH_CHUNK_SIZE", 25)),
        max_rows=max(1, _int_env("MAX_ROWS", 1000)),
    )
