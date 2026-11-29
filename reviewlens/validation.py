"""Step 02: load and validate the uploaded review CSV."""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass, field

import pandas as pd

from reviewlens.config import PLATFORMS, REQUIRED_COLUMNS

logger = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    """Cleaned DataFrame plus a human-readable account of what changed."""

    df: pd.DataFrame
    rows_read: int = 0
    dropped: dict[str, int] = field(default_factory=dict)
    warnings: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def rows_kept(self) -> int:
        return len(self.df)


def load_csv(data: bytes | str | io.IOBase) -> pd.DataFrame:
    """Read a CSV (UTF-8, UTF-8 with BOM, or UTF-16) as all-string columns.

    Args:
        data: Raw bytes, a path, or a file-like object (e.g. Streamlit UploadedFile).

    Returns:
        DataFrame with every column as str and no NaN conversion.
    """
    if isinstance(data, str):
        with open(data, "rb") as fh:
            raw = fh.read()
    elif isinstance(data, bytes):
        raw = data
    else:
        raw = data.read()

    for encoding in ("utf-8-sig", "utf-16"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("Could not decode the file. Save it as CSV UTF-8 and try again.")

    return pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, skipinitialspace=True)


def _normalise_platform(value: str) -> str:
    v = value.strip().lower()
    for platform in PLATFORMS[:-1]:
        if platform.lower() in v:
            return platform
    return "Other"


def _parse_dates(series: pd.Series) -> pd.Series:
    """ISO dates first; anything else is parsed day-first (common in India)."""
    iso = pd.to_datetime(series, errors="coerce", format="ISO8601")
    rest = iso.isna() & series.str.strip().ne("")
    if rest.any():
        iso.loc[rest] = pd.to_datetime(series[rest], errors="coerce", dayfirst=True, format="mixed")
    return iso.dt.normalize()


def validate_reviews(df: pd.DataFrame, max_rows: int = 1000) -> ValidationResult:
    """Check columns, drop unusable rows, and normalise values.

    Args:
        df: Raw DataFrame from load_csv.
        max_rows: Rows beyond this cap are dropped.

    Returns:
        ValidationResult. If result.ok is False, result.errors says why.
    """
    df = df.copy()
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    result = ValidationResult(df=pd.DataFrame(columns=list(REQUIRED_COLUMNS)), rows_read=len(df))

    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        result.errors.append(
            f"Missing required column(s): {', '.join(missing)}. "
            f"Expected: {', '.join(REQUIRED_COLUMNS)}."
        )
        return result

    df = df[list(REQUIRED_COLUMNS)].astype(str)
    for col in REQUIRED_COLUMNS:
        df[col] = df[col].str.strip()

    def drop(mask: pd.Series, reason: str) -> None:
        nonlocal df
        n = int(mask.sum())
        if n:
            result.dropped[reason] = result.dropped.get(reason, 0) + n
            df = df[~mask]

    drop(df["review_text"].eq(""), "empty review_text")

    no_id = df["review_id"].eq("")
    if no_id.any():
        df.loc[no_id, "review_id"] = [f"AUTO-{i + 1}" for i in range(int(no_id.sum()))]
        result.warnings["missing review_id (auto-generated)"] = int(no_id.sum())

    drop(df["review_id"].duplicated(keep="first"), "duplicate review_id")

    if len(df) > max_rows:
        result.dropped[f"over the {max_rows}-row limit"] = len(df) - max_rows
        df = df.iloc[:max_rows]

    rating = pd.to_numeric(df["rating"], errors="coerce")
    bad_rating = rating.notna() & (~rating.between(1, 5) | (rating % 1 != 0))
    rating = rating.mask(bad_rating)
    n_bad_rating = int((rating.isna() & df["rating"].ne("")).sum())
    if n_bad_rating:
        result.warnings["invalid rating (left blank)"] = n_bad_rating
    df["rating"] = rating.astype("Int64")

    dates = _parse_dates(df["date"])
    n_bad_date = int((dates.isna() & df["date"].ne("")).sum())
    if n_bad_date:
        result.warnings["invalid date (left blank)"] = n_bad_date
    df["date"] = dates

    df["platform"] = df["platform"].map(_normalise_platform)

    if df.empty:
        result.errors.append("No usable reviews left after validation.")

    result.df = df.reset_index(drop=True)
    logger.info("Validated %d of %d rows", len(result.df), result.rows_read)
    return result
