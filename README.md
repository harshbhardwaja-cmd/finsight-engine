# Finsight Engine

Financial analysis engine built on one principle: **the engine calculates,
the LLM narrates.** Every number is deterministic Python arithmetic; the AI
layer only ever explains numbers the engine already produced.

## Status

| Piece | Status |
|---|---|
| Calculation engine (validation, ratios, health score, red flags, scenarios) | ✅ Done, tested |
| Excel/CSV upload parser | ✅ Done, tested |
| FastAPI layer | ✅ Done, tested |
| AI Copilot (Analyst / Decision Maker / Consultant modes) | ✅ Done, tested |
| Management brief generator | ✅ Done, tested |
| Statistical anomaly detection (z-score) | ✅ Done, tested |
| Driver-based revenue model + forecasting | ✅ Done, tested |
| Frontend/dashboard | ✅ Done, browser-tested (Playwright) |

**95/95 backend tests passing.** Frontend verified end-to-end in a real headless browser — every tab, the upload flow, the custom scenario slider, the Copilot chat, and the Management Brief generator all render real data from the live API.

## Architecture

```
finsight-engine/
├── engine/              # pure calculation, no I/O, no LLM
│   ├── validation.py     # canonical schema + sanity checks
│   ├── ratios.py          # profitability / liquidity / leverage / WC / cash flow
│   ├── health_score.py    # weighted 0-100 composite score
│   ├── red_flags.py       # rule-based anomaly detection (fixed thresholds)
│   ├── anomaly_detection.py  # statistical anomaly detection (z-scores vs. own history)
│   ├── driver_model.py    # Revenue = Customers x ARPU decomposition + projection
│   ├── forecasting.py     # linear-trend + Holt's-linear forecasting, backtested
│   ├── scenarios.py       # what-if simulator, Bear/Base/Bull, sensitivity tables
│   └── sample_data.py     # 2-period demo dataset + 5-period version (anomalies/forecasting)
├── io_layer/
│   └── excel_loader.py    # fuzzy-matches uploaded Excel/CSV to canonical schema
├── api/
│   ├── main.py             # FastAPI routes — thin wrappers, no calc logic
│   └── store.py            # in-memory session store (documented v1 simplification)
├── copilot/                # the ONLY package that talks to an LLM
│   ├── question_understanding.py  # deterministic intent classifier
│   ├── metrics_gatherer.py         # routes intent -> engine calls -> metrics dict
│   ├── narrator.py                 # LLMNarrator (Claude API) + offline TemplateNarrator
│   ├── brief.py                    # Management Brief generator (Consultant Mode)
│   └── pipeline.py                 # ties the four stages together
├── frontend/
│   ├── index.html          # single-file dashboard — Overview/Analysis/Scenarios/Copilot/Reports
│   └── app.js               # vanilla JS, talks to the FastAPI backend via fetch()
├── tests/                  # 95 tests across engine, loader, API, copilot
└── finsight_input_template.xlsx    # the file your users fill in and upload
```

## Running the backend

```bash
pip install -r requirements.txt   # or: fastapi uvicorn python-multipart openpyxl pandas anthropic

uvicorn api.main:app --reload --port 8000
# Swagger UI: http://localhost:8000/docs
```

### Try it without any setup

```bash
curl -X POST http://localhost:8000/api/sample
# -> {"session_id": "...", ...}

curl "http://localhost:8000/api/overview?session_id=<id>"
```

### Upload your own financials

Fill in `finsight_input_template.xlsx` (three tabs: Income Statement, Balance
Sheet, Cash Flow) and:

```bash
curl -X POST http://localhost:8000/api/upload \
  -F "file=@finsight_input_template.xlsx" \
  -F "company_name=Your Company"
```

## Running the frontend

The dashboard is a static single-file app (no build step, no Node required)
that talks to the FastAPI backend over HTTP:

```bash
uvicorn api.main:app --reload --port 8000     # backend, in one terminal
cd frontend && python3 -m http.server 8080     # frontend, in another
# open http://localhost:8080/index.html
```

Or just open `frontend/index.html` directly from disk — CORS on the backend
is wide open (`allow_origins=["*"]`) specifically to support that. Click
**Load Sample (5yr)** to see the full feature set (anomaly detection,
forecasting, and driver decomposition all need multi-year history); **Load
Sample (2yr)** shows how the dashboard degrades gracefully when that history
isn't available. **Upload Excel Template** accepts a filled-in copy of
`finsight_input_template.xlsx`.

The response includes a `load_report` showing exactly which rows were
mapped and which weren't — nothing is silently dropped.

### Ask the Copilot

```bash
curl -X POST http://localhost:8000/api/copilot/ask \
  -H "Content-Type: application/json" \
  -d '{"session_id": "<id>", "question": "How healthy is this company?", "mode": "decision_maker"}'
```

Modes: `analyst` (precise, technical), `decision_maker` (bottom-line-first),
`consultant` (advisory, contextual).

**No `ANTHROPIC_API_KEY` set?** The Copilot automatically falls back to an
offline, deterministic `TemplateNarrator` — it still answers, just without
LLM-generated prose. Set `ANTHROPIC_API_KEY` in your environment to get real
narration from Claude.

## Deploying a live demo

`api/main.py` mounts `frontend/` as static files on the same FastAPI app, so
**one deployed service serves both the API and the dashboard on one URL** —
no separate frontend host, no CORS setup needed for the live version.

### Render.com (free tier, easiest)

1. Push this repo to GitHub.
2. On [render.com](https://render.com), New → Web Service → connect the repo.
3. Render will detect `render.yaml` automatically and use these settings
   (or set them manually if it doesn't):
   - Build command: `pip install -r requirements.txt`
   - Start command: `uvicorn api.main:app --host 0.0.0.0 --port $PORT`
4. Deploy. Your live URL will be `https://<your-service-name>.onrender.com`
   — open it directly, the dashboard loads automatically.
5. Optional: set an `ANTHROPIC_API_KEY` environment variable in Render's
   dashboard to get real Claude-generated Copilot narration instead of the
   offline template fallback.

Free tier note: the service sleeps after ~15 minutes of no traffic and takes
~30-60 seconds to wake up on the next request — normal for a free-tier demo
link, not a bug.

## API endpoints (18)

- `POST /api/upload`, `POST /api/sample` (`?five_year=true` for the 5-period demo dataset needed by `/api/anomalies` and `/api/forecast`) — create a session
- `GET /api/validation`, `/api/ratios`, `/api/health-score`, `/api/red-flags`, `/api/anomalies`, `/api/drivers`, `/api/forecast`, `/api/overview`
- `GET /api/scenarios/default`, `POST /api/scenarios/custom` (accepts either flat `revenue_growth` or driver-based `customer_growth`+`arpu_growth`), `POST /api/sensitivity`, `GET /api/scenarios/assumptions-schema`
- `POST /api/copilot/ask`, `POST /api/copilot/brief`
- `GET /api/health`

### Two kinds of anomaly detection, on purpose

- **`/api/red-flags`** — fixed-threshold rules (e.g. "current ratio < 1.0"). Works from day one, even with a single period of data.
- **`/api/anomalies`** — statistical z-scores comparing a metric's latest change against *its own* historical growth pattern. Needs at least 5 periods of history to have a meaningful baseline; with fewer, it returns an empty list plus a `coverage` object explaining exactly why (`has_sufficient_history: false`), rather than guessing.

Try it:
```bash
curl -X POST "http://localhost:8000/api/sample?five_year=true"
curl "http://localhost:8000/api/anomalies?session_id=<id>"
```
On the bundled 5-year demo company, this flags receivables, inventory, and payables all growing well outside their historical pattern in the latest year — a working-capital deterioration signal — while revenue's own acceleration stays within its historical range and isn't flagged. The headline check from the spec (receivables growing unusually fast *relative to* revenue, not just fast in isolation) shows up as `receivables_vs_revenue`.

### Driver-based revenue model + forecasting

Instead of just "revenue grows 10%", `/api/drivers` decomposes historical revenue growth into a customer-count component and an ARPU (pricing) component: `Revenue = Customers x ARPU`. Requires the dataset to include `operating_metrics.customers` (both bundled sample datasets do). On the demo company this surfaces a real shift: FY2020-2023 growth was customer-acquisition-driven, but FY2024 growth flipped to being pricing-driven (ARPU +6.9% vs. customer growth decelerating to +5.2%) — the kind of insight a flat growth-rate assumption hides entirely.

That same decomposition plugs into the scenario engine — `POST /api/scenarios/custom` accepts `customer_growth`+`arpu_growth` as an alternative to `revenue_growth`, and the projection flows through the full P&L/balance sheet/health-score pipeline exactly like the flat-rate scenarios do.

`/api/forecast` runs two independent forecasting methods (OLS linear trend, and Holt's linear exponential smoothing) on any raw line item, backtests each one by holding out the most recent actual period, and recommends whichever had the lower error — rather than presenting a single unvalidated forecast.

## Testing

```bash
pytest tests/ -v
```

All copilot tests run against the offline `TemplateNarrator`, so the suite
never depends on network access or an API key.

## Known v1 simplifications (documented on purpose)

- **Sessions are in-memory.** Restarting the server drops all uploaded data.
  Swap `api/store.py`'s `SessionStore` for a Redis/Postgres-backed version
  for production — nothing else changes, since routes only ever call the
  store's `create`/`get`/`delete` interface.
- **Scenario projection is single-period and simplified**: it holds most
  balance-sheet lines flat and only flexes receivables via DSO. Good enough
  for directional Bear/Base/Bull comparisons, not a full 3-statement model.
- **No auth.** Anyone with a session_id can read that session's data.

## What's next

Every item from the original MVP spec is now built and tested. Natural next
steps beyond that scope:

1. **Database persistence** — swap the in-memory `SessionStore` for a
   Redis/Postgres-backed version (the interface is already designed for this).
2. **PDF ingestion** — currently Excel/CSV only, per the spec's own advice
   to defer PDF parsing.
3. **Multi-company / industry benchmarking** — the engine is single-company
   by design right now.
4. **A real build pipeline for the frontend** (React/Next.js, if the team
   wants component reuse and richer interactivity) — the current
   single-file vanilla JS dashboard was chosen deliberately to avoid a
   build step and stay easy to verify end-to-end, but it's a reasonable
   point to graduate from once the product direction is validated.
