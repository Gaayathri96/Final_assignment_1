import pandas as pd

from reviewlens.validation import load_csv, validate_reviews


def test_missing_columns_named():
    df = pd.DataFrame({"review_id": ["1"], "review_text": ["hi"]})
    result = validate_reviews(df)
    assert not result.ok
    assert "date" in result.errors[0] and "platform" in result.errors[0]


def test_headers_normalised_and_rows_cleaned():
    df = pd.DataFrame(
        {
            " Review_ID ": ["a", "b", "b", "c", ""],
            "Date": ["2026-10-03", "05-10-2026", "2026-10-03", "not a date", "2026-10-01"],
            "Platform": ["zomato", "SWIGGY", "Swiggy", "Instagram", "google maps"],
            "Rating": ["5", "9", "1", "abc", "4"],
            "Review Text": ["Great", "Late", "Dup", "   ", "Nice"],
        }
    )
    result = validate_reviews(df)
    assert result.ok
    out = result.df
    assert list(out["review_id"]) == ["a", "b", "AUTO-1"]
    assert result.dropped == {"empty review_text": 1, "duplicate review_id": 1}
    assert list(out["platform"]) == ["Zomato", "Swiggy", "Google"]
    assert out["rating"].isna().tolist() == [False, True, False]
    assert result.warnings["invalid rating (left blank)"] == 1
    # ISO stays ISO; dd-mm-yyyy is day-first
    assert out["date"].iloc[0] == pd.Timestamp("2026-10-03")
    assert out["date"].iloc[1] == pd.Timestamp("2026-10-05")


def test_row_cap():
    df = pd.DataFrame(
        {
            "review_id": [str(i) for i in range(10)],
            "date": ["2026-10-01"] * 10,
            "platform": ["Google"] * 10,
            "rating": ["3"] * 10,
            "review_text": ["ok"] * 10,
        }
    )
    result = validate_reviews(df, max_rows=4)
    assert result.rows_kept == 4
    assert result.dropped == {"over the 4-row limit": 6}


def test_load_csv_keeps_tamil_with_bom():
    text = "review_id,date,platform,rating,review_text\nT1,2026-10-01,Google,5,மிகவும் சுவை\n"
    df = load_csv(text.encode("utf-8-sig"))
    assert list(df.columns)[0] == "review_id"
    assert df.loc[0, "review_text"] == "மிகவும் சுவை"


def test_sample_files_validate():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "sample_data"
    for name in ("reviews_week40.csv", "reviews_own_week.csv", "reviews_load_240.csv"):
        result = validate_reviews(load_csv(str(root / name)))
        assert result.ok, name
    own = validate_reviews(load_csv(str(root / "reviews_own_week.csv")))
    assert own.dropped == {"empty review_text": 1, "duplicate review_id": 1}
    assert validate_reviews(load_csv(str(root / "reviews_load_240.csv"))).rows_kept == 240
