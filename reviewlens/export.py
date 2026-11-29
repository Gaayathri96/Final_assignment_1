"""Step 06: enriched CSV export that opens correctly in Excel."""

from __future__ import annotations

import json

import pandas as pd

from reviewlens.config import REQUIRED_COLUMNS
from reviewlens.schemas import AI_COLUMNS

EXPORT_COLUMNS: list[str] = [*REQUIRED_COLUMNS, *AI_COLUMNS, "analysis_status"]
_URGENCY_ORDER = {"high": 0, "medium": 1, "low": 2}


def prepare_export(df: pd.DataFrame) -> pd.DataFrame:
    """Order columns, format dates, and sort high -> medium -> low (needs_review last)."""
    out = df.reindex(columns=EXPORT_COLUMNS).copy()
    out["date"] = pd.to_datetime(out["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    out["_u"] = out["urgency"].map(_URGENCY_ORDER).fillna(3)
    return out.sort_values(["_u", "date", "review_id"], kind="stable").drop(columns="_u")


def to_excel_csv(df: pd.DataFrame) -> bytes:
    """CSV bytes encoded as UTF-8 with BOM, so Excel shows Tamil script correctly."""
    return prepare_export(df).to_csv(index=False).encode("utf-8-sig")


def review_json(row: pd.Series) -> str:
    """One analysed review as pretty JSON (the brief's Output A)."""
    data = {"review_id": row["review_id"], **{c: row[c] for c in AI_COLUMNS}}
    return json.dumps(data, ensure_ascii=False, indent=2)
