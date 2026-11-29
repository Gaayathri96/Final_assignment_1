# INITIAL.md - ReviewLens: Customer Feedback Analyzer

> Upload a week of customer reviews (English, Tamil, Tanglish) and get every review tagged for sentiment, category and urgency, plus a weekly insights report, a dashboard and an Excel-ready export.

---

## PRODUCT

### Name
ReviewLens: Customer Feedback Analyzer

### The Problem
A restaurant chain or online store receives 200-500 reviews every week from Google, Zomato, Swiggy and Amazon, written in English, Tamil and Tanglish. Today a manager reads them by hand. Urgent complaints (food poisoning, wrong order, rude staff) get missed for days, and nobody can say with numbers what customers complain about most.

### Description
ReviewLens takes a CSV of reviews, validates it, runs every review through a LangChain classification chain that returns a fixed structure (sentiment, category, urgency, one-line English summary, polite suggested reply), aggregates the results, runs a second "reduce" chain that writes a weekly insights report, and shows it all in a Streamlit dashboard with a HIGH-urgency filter and a CSV export.

### Target Users
- **Operations manager** - wants the numbers: what customers complain about most, week over week.
- **Customer support team** - wants the HIGH-urgency list with a ready reply, and works from the exported CSV in Excel.
- **Business owner** - wants the 1-minute weekly summary and 3 action items.

### Type
- [x] Internal analytics tool (single-page Streamlit app, no login for the MVP)

---

## TECH STACK

| Layer | Choice | Notes |
|-------|--------|-------|
| Language | Python 3.11+ | |
| UI | Streamlit | Single app, `st.session_state` for results |
| Data | pandas | CSV load, validation, aggregation, export |
| Charts | Plotly (`plotly.express`) | Works natively with `st.plotly_chart` |
| LLM framework | LangChain (`langchain-core`, `langchain-anthropic`) | `ChatPromptTemplate`, LCEL `|` chains |
| LLM | Claude via `ChatAnthropic` - default model `claude-opus-5-5` | Model name set by env var; provider created in one factory so it can be swapped without touching the chains |
| Structured output | Pydantic v2 models + `with_structured_output()` | Enums enforce the allowed values |
| Batching | `chain.batch(..., config={"max_concurrency": N}, return_exceptions=True)` | |
| Tests | pytest | LLM is stubbed in tests, so no API calls |
| Storage | None (in memory) | Persistence is post-MVP |
| Auth / Payments | None for the MVP | |

---

## PIPELINE (How it works)

```
01 Upload CSV -> 02 Validate -> 03 Classify (map) -> 04 Aggregate -> 05 Report (reduce) -> 06 Show + Export
```

### 01 Upload
- `st.file_uploader` accepts `.csv` (UTF-8 or UTF-8-BOM, so Tamil text survives Excel round-trips).
- Required columns: `review_id, date, platform, rating, review_text`.
- A sidebar picker loads any CSV in `sample_data/`.

### 02 Validate
- Normalise headers (trim, lower-case) and check that all 5 required columns exist. If any are missing, show which ones and stop.
- Drop rows where `review_text` is empty or whitespace.
- Drop duplicate `review_id`s (keep the first).
- `rating`: cast to int 1-5; out-of-range or invalid values become empty (row kept, warning counted).
- `date`: parse with `pd.to_datetime(errors="coerce")`; invalid dates become empty (row kept, warning counted).
- `platform`: normalise to `Google | Zomato | Swiggy | Amazon | Other`.
- Row cap: 1,000 per upload (configurable).
- Show a validation summary: rows read, rows kept, rows dropped by reason, warnings.

### 03 Classify (map step)
One chain per review: `ChatPromptTemplate | llm.with_structured_output(ReviewAnalysis)`.

**`ReviewAnalysis` (Pydantic)**

The 6 AI fields on every review (all required, all values from the allowed lists):

| Field | Allowed values | Why it matters |
|-------|----------------|----------------|
| `sentiment` | `positive`, `neutral`, `negative` | Shows overall customer mood at a glance |
| `category` | `food_quality`, `delivery`, `price`, `staff`, `packaging`, `app` | Tells the manager which department to fix |
| `urgency` | `low`, `medium`, `high` | `high` = reply today |
| `language` | `english`, `tamil`, `tanglish`, `other` | Proves the mixed-language reviews were handled |
| `summary` | One English sentence (at most 25 words), even for Tamil or Tanglish reviews | The manager reads 248 lines instead of 248 paragraphs |
| `suggested_reply` | A polite, ready-to-post response in English (at most 80 words), with no promised compensation amounts | The support team just reviews and posts it |

`language` is the one field I added beyond the brief's five. It's what makes the "6 fields" in the done checklist; drop it if your assignment counts something else.

**Picking a category (written into the prompt).** There is no `other` value, so the model always picks the closest one of the 6:
- `food_quality`: taste, freshness, portion size, hygiene, food poisoning, foreign objects, and product quality for an online store
- `delivery`: late, cold on arrival, wrong or missing items, delivery partner behaviour
- `price`: value for money, overcharging, refund amount disputes
- `staff`: rude or helpful staff at the outlet, service speed, outlet cleanliness and ambience
- `packaging`: spills, damaged boxes, poor or excess packaging
- `app`: ordering, payment, coupon or refund-process problems in the app or website

**Urgency rules (written into the prompt):**
- **`high`** (reply today): health or safety (food poisoning, foreign object, allergy); refund demanded or payment taken with no order; rude, abusive or discriminatory behaviour; wrong order.
- **`medium`**: a clearly negative experience that needs a follow-up (late delivery, cold food, poor value, packaging damage).
- **`low`**: praise, neutral comments, minor suggestions.

**Mixed language:** the prompt includes short few-shot examples in Tamil script and Tanglish (romanised Tamil mixed with English, e.g. "saapadu romba late ah vandhuchu, cold ah irundhuchu") so the model detects the language and still summarises in English.

**Batching and retries:**
- Reviews are processed with `chain.batch(inputs, config={"max_concurrency": MAX_CONCURRENCY}, return_exceptions=True)` (default concurrency 5), in chunks of 25 so the UI can update a progress bar.
- Each review chain is wrapped with `.with_retry(stop_after_attempt=3)`, so an invalid value (for example a category outside the list, which fails Pydantic validation) or a transient API error is retried for that review only.
- A review that still fails after the retries gets `analysis_status = "needs_review"` with empty AI fields, and never stops the batch.
- Successful rows get `analysis_status = "ok"`.

### 04 Aggregate (pure pandas, no LLM)
- Counts and percentages (rounded to 1 decimal place) by sentiment, category, urgency, platform and language. These are the only numbers that appear in the report and on the dashboard.
- A category x sentiment cross-tab.
- Average rating overall and per platform.
- The list of HIGH-urgency reviews.
- Count of `needs_review` rows.

### 05 Report (reduce step)
Second chain: `ChatPromptTemplate | llm.with_structured_output(WeeklyReport)`.
- **Input:** one line per `ok` row: `review_id | platform | rating | sentiment | category | urgency | summary`. It reads the summaries, not the raw review text, which keeps the prompt small (about 20k tokens for 500 reviews, well inside the model's context). So the report is one map step plus one reduce call, with no chunking needed.

**`WeeklyReport` (Pydantic)**

| Field | Shape |
|-------|-------|
| `top_complaints` | Up to 3 x `{title, category, review_ids, note}` |
| `top_praises` | Up to 3 x `{title, category, review_ids, note}` |
| `action_items` | Exactly 3 strings (a different count fails validation and is retried) |

**The numbers are not part of the LLM output.** The LLM groups the reviews into themes by returning their `review_id`s and writes the action items. Pandas then counts each theme's real IDs (unknown IDs are ignored, and a review counts in only one complaint theme), works out the "mostly Swiggy" platform note, and adds the totals, sentiment percentages and urgent count. The rendered report follows the brief's Output B format.

### 06 Show + Export
Streamlit dashboard:
- **KPI row:** total reviews analysed, % negative, number of HIGH-urgency reviews, average rating, number of `needs_review` rows.
- **Sentiment split:** donut or bar chart.
- **Category chart:** horizontal bar chart of review counts per category, stacked by sentiment.
- **Platform breakdown:** bar chart of reviews and average rating per platform.
- **Urgency filter:** a "Show only HIGH urgency" toggle, plus multiselect filters for platform, sentiment, category and language.
- **Review table:** the enriched rows, with the suggested reply visible.
- **Weekly insights report:** headline, top complaints, top praises, 3 action items.
- **Export:** `st.download_button` for the enriched CSV, encoded `utf-8-sig` so Excel shows Tamil script correctly. Columns: the original 5 columns, then `language, sentiment, category, urgency, summary, suggested_reply, analysis_status`. Sorted high, then medium, then low.
- The report can also be downloaded as Markdown (nice to have).

---

## MODULES

### Module 1: Ingestion & Validation
- **Files:** `reviewlens/validation.py`
- **Functions:** `load_csv(file) -> pd.DataFrame`, `validate_reviews(df) -> ValidationResult(df, summary)`
- **Pages:** Upload section of `app.py`

### Module 2: AI Analysis (Classification chain, the map step)
- **Files:** `reviewlens/schemas.py`, `reviewlens/llm.py`, `reviewlens/chains/classify.py`, `reviewlens/pipeline.py`
- **Functions:** `get_llm() -> BaseChatModel`, `build_classify_chain(llm)`, `classify_reviews(df, chain, on_progress) -> pd.DataFrame`

### Module 3: Aggregation
- **Files:** `reviewlens/aggregate.py`
- **Functions:** `aggregate(df) -> Aggregates` (a typed dataclass or Pydantic model)

### Module 4: Weekly Insights Report (Summary chain, the reduce step)
- **Files:** `reviewlens/chains/report.py`
- **Functions:** `build_report_chain(llm)`, `generate_report(aggregates, df, chain) -> WeeklyReport`

### Module 5: Dashboard & Export
- **Files:** `app.py`, `reviewlens/charts.py`, `reviewlens/export.py`
- **Functions:** `to_excel_csv(df) -> bytes`, chart builders that return Plotly figures

---

## MVP SCOPE

### Must Have (MVP)
- [ ] CSV upload with column validation, empty-row dropping and a validation summary
- [ ] Classification chain with Pydantic structured output (sentiment, category, urgency, language, summary, reply)
- [ ] Tamil and Tanglish reviews understood and summarised in English
- [ ] Batched processing with `max_concurrency`, a progress bar, per-review retry, and the `needs_review` fallback
- [ ] Aggregation by sentiment, category, urgency and platform
- [ ] Weekly insights report chain: top complaints, top praises, 3 action items
- [ ] Dashboard: KPI tiles, sentiment split, category chart, HIGH-urgency filter, review table
- [ ] Enriched CSV export that opens correctly in Excel
- [ ] Sample CSVs: the brief's 3 rows, about 60 of our own mixed-language reviews, and 240 rows for the load test

### Nice to Have (Post-MVP)
- [ ] Week-over-week comparison (upload last week's enriched CSV)
- [ ] Cache results by file hash, so re-uploading the same file costs nothing
- [ ] Download the report as Markdown or PDF
- [ ] Email or Slack alert when HIGH-urgency reviews appear
- [ ] Replies written in the reviewer's own language (Tamil or Tanglish)
- [ ] SQLite history of past weeks
- [ ] Simple password gate for deployment

---

## ACCEPTANCE CRITERIA

### Done checklist (from the assignment brief)
- [ ] Processes a 200+ row CSV without crashing or timing out
- [ ] Every review has all 6 fields, and every value is from the allowed list
- [ ] Tamil and Tanglish reviews get a correct English summary
- [ ] Report numbers (counts, percentages) exactly match the table, because they are calculated in pandas, not guessed by the LLM
- [ ] The HIGH urgency filter works, and the enriched CSV opens correctly in Excel
- [ ] The API key is loaded from a `.env` file and never hard-coded

### Ingestion
- [ ] A CSV missing a required column shows a clear error naming the missing column(s)
- [ ] Rows with empty `review_text` are dropped and counted in the summary
- [ ] Duplicate `review_id`s are dropped and counted

### Classification
- [ ] Every output value is one of the allowed enum values; nothing outside the lists reaches the table
- [ ] A review that fails validation is retried, and after 3 failed attempts is marked `needs_review` without stopping the run
- [ ] Tamil-script and Tanglish reviews get an English summary and the correct `language` tag
- [ ] Food poisoning, refund, abuse and wrong-order reviews in the sample data are all tagged `high`
- [ ] 300 reviews finish in a reasonable time with concurrency 5, with no rate-limit crash

### Report
- [ ] The report has at most 3 complaints, at most 3 praises, and exactly 3 action items
- [ ] Every count and percentage shown with the report comes from `aggregate.py`; the LLM output schema has no number fields

### Dashboard & Export
- [ ] The "Show only HIGH urgency" toggle filters both the table and the export preview
- [ ] The downloaded CSV opens in Excel with Tamil text shown correctly and the 7 added columns present
- [ ] Changing a filter does not re-run the LLM (results are kept in `st.session_state`)

### Quality
- [ ] `pytest` passes with the LLM stubbed (validation, retry and needs_review, aggregation, export encoding)
- [ ] `ruff check .` passes
- [ ] No API key in the code or the repo (`.env` is git-ignored, `.env.example` is committed)

---

## SPECIAL REQUIREMENTS

### Security & Privacy
- [x] API key only from the environment (`ANTHROPIC_API_KEY`) or Streamlit secrets
- [x] Review text is untrusted input: the prompt treats it as data, and any instructions inside a review are ignored
- [x] Never log full review text at INFO level

### Cost & Rate Limits
- [x] `MAX_CONCURRENCY` and `REVIEWLENS_MODEL` can be set by env var
- [x] Show the estimated number of LLM calls before the user clicks "Analyse"

---

## RUN

```bash
pip install -r requirements.txt
cp .env.example .env   # add ANTHROPIC_API_KEY
streamlit run app.py
```

Next steps with the template:

```bash
/generate-prp INITIAL.md
/execute-prp PRPs/reviewlens-prp.md
```
