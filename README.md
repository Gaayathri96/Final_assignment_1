# ReviewLens: Customer Feedback Analyzer

A restaurant chain or online store gets 200 to 500 reviews a week from Google, Zomato, Swiggy and Amazon, in English, Tamil and Tanglish. ReviewLens reads them all in a few minutes. It:

- tags every review with **sentiment, category, urgency, language, a one-line English summary and a polite suggested reply**
- writes a **weekly insights report** (top complaints, top praise, 3 action items)
- shows a **dashboard** with a "HIGH urgency only" filter
- exports an **enriched CSV** that opens cleanly in Excel, Tamil script included

![ReviewLens dashboard](docs/screenshot.png)

> 📸 *Screenshot: run the app on `sample_data/reviews_own_week.csv` and save a screenshot as `docs/screenshot.png`.*

---

## How it works

```
01 Upload CSV → 02 Validate → 03 Classify (map) → 04 Aggregate → 05 Report (reduce) → 06 Show + Export
```

| Step | What happens | Code |
|---|---|---|
| 01 Upload | Streamlit file uploader, or pick a sample file | `app.py` |
| 02 Validate | Checks the 5 required columns, drops empty rows and duplicate IDs, cleans rating, date and platform | `reviewlens/validation.py` |
| 03 Classify | LCEL chain `ChatPromptTemplate \| llm.with_structured_output(ReviewAnalysis)` runs on every review with `chain.batch(max_concurrency=5)` | `reviewlens/chains/classify.py`, `reviewlens/pipeline.py` |
| 04 Aggregate | Counts and percentages by sentiment, category, urgency and platform, **in pandas** | `reviewlens/aggregate.py` |
| 05 Report | A second chain reads every review's summary and groups them into themes by `review_id`. Pandas counts each theme, so the LLM never writes a number | `reviewlens/chains/report.py` |
| 06 Show + Export | Plotly dashboard, filters, JSON view of one review, CSV and report downloads | `app.py`, `reviewlens/charts.py`, `reviewlens/export.py` |

**Invalid output handling.** Every field is a Pydantic enum, and Claude's native structured output (`method="json_schema"`) constrains the answer to those values. If a value is still invalid, or the API call fails, that one review is retried up to 3 times (`.with_retry`). After that it is marked `needs_review`, and the rest of the batch carries on. The dashboard has a button to retry the `needs_review` rows.

**Mixed language.** The prompt explains Tamil and Tanglish and includes a few examples in each. Summaries are always written in English.

**Swapping models.** `reviewlens/llm.py::get_llm()` is the only place a chat model is created. Every chain receives the model as an argument, so you can switch models (or providers) without editing the chains.

## Output fields

| Field | Allowed values | Why it matters |
|---|---|---|
| `sentiment` | positive, neutral, negative | Shows overall customer mood at a glance |
| `category` | food_quality, delivery, price, staff, packaging, app | Tells the manager which department to fix |
| `urgency` | low, medium, high | high = reply today (health, refund, abuse, wrong order) |
| `language` | English, Tamil, Tanglish, Other | Shows the mixed-language reviews were handled |
| `summary` | One English sentence | The manager reads 248 lines instead of 248 paragraphs |
| `suggested_reply` | Polite, ready to post | The support team reviews it and posts it |

---

## Run it

Requires Python 3.11 or newer.

```bash
python -m venv .venv
.venv\Scripts\activate              # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt

copy .env.example .env              # macOS/Linux: cp .env.example .env
# edit .env and set ANTHROPIC_API_KEY=sk-ant-...

streamlit run app.py
```

Open http://localhost:8501. Then either upload a CSV or pick a sample file in the sidebar, and click **Analyse**.

**Without the UI** (saves `enriched.csv`, `reviews.json` and `weekly_report.txt` to `output/<file>/`):

```bash
python scripts/run_pipeline.py sample_data/reviews_week40.csv
```

### Configuration (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | (none, required) | Your Claude API key. It stays in `.env`, which git ignores |
| `REVIEWLENS_MODEL` | `claude-opus-5-5` | Claude model used by both chains |
| `CLASSIFY_EFFORT` / `REPORT_EFFORT` | `low` / `medium` | Lower is faster and cheaper |
| `MAX_CONCURRENCY` | `5` | Number of API calls in parallel |
| `BATCH_CHUNK_SIZE` | `25` | Reviews per progress-bar step |
| `MAX_ROWS` | `1000` | Upload row limit |

### Input format

A CSV with the columns `review_id, date, platform, rating, review_text`. The file can be UTF-8 or UTF-8 with BOM. Dates can be ISO (`2026-10-03`) or day-first (`03-10-2026`).

---

## Sample input and output

**Input:** `sample_data/reviews_week40.csv` (the sample from the brief)

```csv
review_id,date,platform,rating,review_text
R-1041,2026-10-03,Zomato,5,"Biryani was amazing, packing also neat. Will order again!"
R-1042,2026-10-03,Swiggy,1,"Ordered at 8pm, came at 9:10. Food fully cold. Very bad."
R-1043,2026-10-04,Google,2,"Saapadu nalla irundhuchu but bill la extra charge pottanga"
```

**Output A: one analysed review.** This is what the "One review as JSON" panel shows. Real output will be pasted here from `output/reviews_week40/reviews.json`.

```json
{
  "review_id": "R-1042",
  "sentiment": "negative",
  "category": "delivery",
  "urgency": "high",
  "language": "English",
  "summary": "Order arrived 70 minutes late and the food was cold.",
  "suggested_reply": "We are really sorry your order reached late and cold. ..."
}
```

**Output B: weekly report.** This shows the format. Real output goes in `output/<file>/weekly_report.txt`.

```
WEEKLY FEEDBACK REPORT | 3 Oct to 4 Oct 2026
Total reviews: 3   Positive 33.3%   Neutral 0%   Negative 66.7%

TOP 2 COMPLAINTS
1. Late delivery ............. 1 review (mostly Swiggy)
2. Extra charges on bill ..... 1 review (mostly Google)

TOP PRAISE
Biryani taste (1 mention)

URGENT: 1 review need a reply within 24 hours

ACTION ITEMS
1. ...
2. ...
3. ...
```

### Sample data files

| File | Rows | Purpose |
|---|---|---|
| `reviews_week40.csv` | 3 | The sample from the brief |
| `reviews_own_week.csv` | 59 | **Our own data:** hand-written English, Tamil-script and Tanglish reviews across all 4 platforms. Includes food poisoning, wrong order, rude staff, refund and app-payment cases, a prompt-injection attempt, an empty row, a duplicate ID and an out-of-range rating |
| `reviews_load_240.csv` | 240 | Generated from templates for the 200+ row test |

Regenerate them with `python scripts/make_sample_data.py`.

---

## Tests

```bash
pytest -q        # 22 tests, no API calls (the LLM is stubbed)
ruff check .
```

The tests cover:
- column checks, dropped rows, date and rating cleaning, Tamil text surviving the round trip
- retry on an invalid category, the `needs_review` fallback, a 240-row run in chunks with progress updates
- report numbers coming from pandas (made-up review IDs are ignored, no double counting)
- exactly 3 action items
- the export having a UTF-8 BOM and the right column order
- a full end-to-end run of the Streamlit app on 240 rows using `streamlit.testing.AppTest`

## Done checklist

- [x] Processes a 200+ row CSV without crashing: batched, retried, failures isolated (`test_240_rows_in_chunks_with_progress`, `test_full_flow_on_240_rows`)
- [x] Every review has all 6 fields, and every value is from the allowed list: Pydantic enums plus native structured output
- [ ] Tamil and Tanglish reviews get a correct English summary: *check this with a real API key on `reviews_own_week.csv`*
- [x] Report numbers exactly match the table: computed in `aggregate.py`, and the LLM schema has no number fields
- [x] HIGH urgency filter works, and the enriched CSV opens in Excel (UTF-8 BOM)
- [x] API key is loaded from `.env` and never hard-coded; `.env` is in `.gitignore`

## Project structure

```
├── app.py                    Streamlit UI
├── reviewlens/
│   ├── config.py             settings from .env
│   ├── schemas.py            Pydantic models + allowed values
│   ├── llm.py                get_llm(): the one place the model is built
│   ├── validation.py         step 02
│   ├── chains/classify.py    step 03 chain (map)
│   ├── pipeline.py           batching, retry, needs_review
│   ├── aggregate.py          step 04 + report numbers
│   ├── chains/report.py      step 05 chain (reduce)
│   ├── charts.py             Plotly figures
│   └── export.py             Excel-safe CSV, JSON view
├── scripts/                  run_pipeline.py (CLI), make_sample_data.py
├── sample_data/              3 sample CSVs
├── tests/                    pytest suite
├── requirements.txt
└── .env.example
```

## Tech stack

Python · Streamlit · pandas · Plotly · LangChain (`langchain-core`, `langchain-anthropic`) · Claude (`claude-opus-5-5`) · Pydantic v2 · pytest · ruff
