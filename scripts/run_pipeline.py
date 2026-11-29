"""Run the full pipeline without the UI (uses the real API key from .env).

    python scripts/run_pipeline.py sample_data/reviews_week40.csv

Writes to output/<name>/: enriched.csv, reviews.json and weekly_report.txt.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from reviewlens.aggregate import aggregate, render_report_text  # noqa: E402
from reviewlens.chains.classify import build_classify_chain  # noqa: E402
from reviewlens.chains.report import build_report_chain, generate_report  # noqa: E402
from reviewlens.config import get_settings  # noqa: E402
from reviewlens.export import review_json, to_excel_csv  # noqa: E402
from reviewlens.llm import get_llm  # noqa: E402
from reviewlens.pipeline import classify_reviews  # noqa: E402
from reviewlens.validation import load_csv, validate_reviews  # noqa: E402

log = logging.getLogger("run_pipeline")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("csv", type=Path)
    parser.add_argument("--out", type=Path, default=Path("output"))
    args = parser.parse_args()

    settings = get_settings()
    if not settings.api_key_is_set:
        log.error("ANTHROPIC_API_KEY is missing or still the placeholder in .env")
        return 1

    result = validate_reviews(load_csv(str(args.csv)), max_rows=settings.max_rows)
    if not result.ok:
        log.error("; ".join(result.errors))
        return 1
    log.info(
        "Rows kept %d of %d. Dropped: %s. Warnings: %s",
        result.rows_kept,
        result.rows_read,
        result.dropped,
        result.warnings,
    )

    chain = build_classify_chain(get_llm(settings, effort=settings.classify_effort))
    enriched = classify_reviews(
        result.df,
        chain,
        max_concurrency=settings.max_concurrency,
        chunk_size=settings.batch_chunk_size,
        on_progress=lambda d, t: log.info("Classified %d/%d", d, t),
    )
    agg = aggregate(enriched)
    report_chain = build_report_chain(
        get_llm(settings, effort=settings.report_effort, max_tokens=16000)
    )
    report = generate_report(enriched, report_chain, agg.period)
    text = render_report_text(agg, report, enriched)

    out = args.out / args.csv.stem
    out.mkdir(parents=True, exist_ok=True)
    (out / "enriched.csv").write_bytes(to_excel_csv(enriched))
    reviews = [json.loads(review_json(r)) for _, r in enriched.iterrows()]
    (out / "reviews.json").write_text(json.dumps(reviews, ensure_ascii=False, indent=2), "utf-8")
    (out / "weekly_report.txt").write_text(text, "utf-8")
    sys.stdout.write(text + f"\n\nSaved to {out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
