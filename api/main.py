"""
Finsight Engine API.

Every route here is a thin wrapper: parse/validate input, call into engine/*
(or io_layer/*) for the actual work, serialize the result. No calculation
logic lives in this file — that discipline is what keeps "engine calculates,
LLM narrates" true all the way up the stack.
"""
from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from typing import Any, Optional
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from engine.validation import validate_dataset
from engine.ratios import compute_ratios
from engine.health_score import compute_health_score
from engine.red_flags import detect_red_flags
from engine.anomaly_detection import detect_statistical_anomalies, coverage_report
from engine.driver_model import has_driver_data, decompose_revenue_growth
from engine.forecasting import forecast_metric
from engine.scenarios import run_scenario, run_all_scenarios, run_custom_scenario, sensitivity_table, DEFAULT_ASSUMPTIONS
from engine.sample_data import SAMPLE_DATASET, SAMPLE_DATASET_5YR
from io_layer.excel_loader import load_workbook_bytes
from api.store import store
from copilot.pipeline import answer_question, generate_management_brief

app = FastAPI(title="Finsight Engine API", version="0.1.0")

# The frontend (frontend/index.html) is a standalone file, often opened
# directly from disk (file:// origin) rather than served — CORS needs to be
# wide open for that to work. Fine for local/demo use; tighten allow_origins
# to a real domain list before any production deployment.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- helpers ----------

def _get_dataset_or_404(session_id: str) -> dict[str, Any]:
    dataset = store.get(session_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail=f"No session found for id '{session_id}'.")
    return dataset


# ---------- request/response models ----------

class ScenarioAssumptions(BaseModel):
    revenue_growth: Optional[float] = None
    customer_growth: Optional[float] = None
    arpu_growth: Optional[float] = None
    cogs_pct_of_revenue: Optional[float] = None
    opex_growth: Optional[float] = None
    da_growth: Optional[float] = None
    interest_rate_change: Optional[float] = None
    capex_pct_of_revenue: Optional[float] = None
    dso_days_change: Optional[float] = None
    tax_rate: Optional[float] = None

    def to_assumptions_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.model_dump().items() if v is not None}


class SensitivityRequest(BaseModel):
    session_id: str
    driver_x: str
    values_x: list[float]
    driver_y: str
    values_y: list[float]
    output_metric: str = "projected_net_income"


# ---------- session creation ----------

@app.post("/api/upload")
async def upload_file(file: UploadFile = File(...), company_name: str = Form("Uploaded Company")):
    contents = await file.read()
    try:
        dataset, report = load_workbook_bytes(contents, company_name=company_name)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse workbook: {e}")

    validation = validate_dataset(dataset)
    session_id = store.create(dataset)
    return {
        "session_id": session_id,
        "company_name": dataset.get("company_name"),
        "periods": dataset.get("periods"),
        "load_report": report.to_dict(),
        "validation": validation.to_dict(),
    }


@app.post("/api/sample")
def create_sample_session(five_year: bool = False):
    """five_year=True loads a 5-period history instead of 2 — needed to
    demonstrate /api/anomalies, which requires several years of data to
    build a statistical baseline."""
    dataset = SAMPLE_DATASET_5YR if five_year else SAMPLE_DATASET
    session_id = store.create(dataset)
    validation = validate_dataset(dataset)
    return {
        "session_id": session_id,
        "company_name": dataset["company_name"],
        "periods": dataset["periods"],
        "validation": validation.to_dict(),
    }


# ---------- per-session analysis ----------

@app.get("/api/validation")
def get_validation(session_id: str):
    dataset = _get_dataset_or_404(session_id)
    return validate_dataset(dataset).to_dict()


@app.get("/api/ratios")
def get_ratios(session_id: str):
    dataset = _get_dataset_or_404(session_id)
    return compute_ratios(dataset)


@app.get("/api/health-score")
def get_health_score(session_id: str):
    dataset = _get_dataset_or_404(session_id)
    return compute_health_score(dataset)


@app.get("/api/red-flags")
def get_red_flags(session_id: str):
    dataset = _get_dataset_or_404(session_id)
    return {"flags": detect_red_flags(dataset)}


@app.get("/api/anomalies")
def get_anomalies(session_id: str, z_threshold: float = 2.0):
    """Statistical anomaly detection (leave-one-out z-scores against each
    metric's own history) — complements the rule-based /api/red-flags.
    Needs several years of history; check `coverage` in the response before
    trusting an empty `anomalies` list."""
    dataset = _get_dataset_or_404(session_id)
    return {
        "coverage": coverage_report(dataset),
        "anomalies": detect_statistical_anomalies(dataset, z_threshold=z_threshold),
    }


@app.get("/api/drivers")
def get_drivers(session_id: str):
    """Decomposes revenue growth into customer-count growth vs. ARPU
    (pricing) growth. Requires the dataset to include operating_metrics.customers —
    returns has_driver_data: false rather than an error if it doesn't."""
    dataset = _get_dataset_or_404(session_id)
    if not has_driver_data(dataset):
        return {"has_driver_data": False, "decomposition": []}
    return {"has_driver_data": True, "decomposition": decompose_revenue_growth(dataset)}


@app.get("/api/forecast")
def get_forecast(session_id: str, section: str = "income_statement", field: str = "revenue",
                  periods_ahead: int = 1):
    """Forecasts any raw line item (default: revenue) using linear-trend and
    Holt's-linear-smoothing, backtested against the most recent actual
    period, with a recommended method based on which backtested more
    accurately."""
    dataset = _get_dataset_or_404(session_id)
    valid_sections = {"income_statement", "balance_sheet", "cash_flow"}
    if section not in valid_sections:
        raise HTTPException(status_code=400, detail=f"section must be one of {valid_sections}.")
    result = forecast_metric(dataset, section, field, periods_ahead=periods_ahead)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@app.get("/api/overview")
def get_overview(session_id: str):
    """One call for a dashboard homepage: health score + top KPIs + top red flags."""
    dataset = _get_dataset_or_404(session_id)
    ratios = compute_ratios(dataset)
    health = compute_health_score(dataset)
    flags = detect_red_flags(dataset)
    flags_sorted = sorted(flags, key=lambda f: {"high": 0, "medium": 1, "low": 2}.get(f["severity"], 3))
    return {
        "company_name": dataset.get("company_name"),
        "period": ratios["periods"][-1],
        "health_score": health,
        "top_kpis": {
            "revenue": dataset["income_statement"]["revenue"][-1],
            "net_margin": ratios["profitability"]["net_margin"][-1],
            "current_ratio": ratios["liquidity"]["current_ratio"][-1],
            "debt_to_equity": ratios["leverage"]["debt_to_equity"][-1],
            "free_cash_flow": ratios["cash_flow"]["free_cash_flow"][-1],
        },
        "top_red_flags": flags_sorted[:5],
        "total_red_flags": len(flags),
    }


# ---------- scenarios ----------

@app.get("/api/scenarios/default")
def get_default_scenarios(session_id: str):
    dataset = _get_dataset_or_404(session_id)
    return run_all_scenarios(dataset)


@app.post("/api/scenarios/custom")
def post_custom_scenario(session_id: str, assumptions: ScenarioAssumptions):
    dataset = _get_dataset_or_404(session_id)
    try:
        return run_custom_scenario(dataset, assumptions.to_assumptions_dict())
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/sensitivity")
def post_sensitivity(req: SensitivityRequest):
    dataset = _get_dataset_or_404(req.session_id)
    try:
        return sensitivity_table(dataset, req.driver_x, req.values_x, req.driver_y, req.values_y, req.output_metric)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/scenarios/assumptions-schema")
def get_assumptions_schema():
    """Lets a frontend build a form without hardcoding driver names."""
    return {"drivers": list(DEFAULT_ASSUMPTIONS.keys()), "defaults": DEFAULT_ASSUMPTIONS}


@app.get("/api/health")
def health_check():
    return {"status": "ok"}


# ---------- AI Copilot ----------

class CopilotRequest(BaseModel):
    session_id: str
    question: str
    mode: str = "analyst"   # "analyst" | "decision_maker" | "consultant"


@app.post("/api/copilot/ask")
def copilot_ask(req: CopilotRequest):
    dataset = _get_dataset_or_404(req.session_id)
    if req.mode not in {"analyst", "decision_maker", "consultant"}:
        raise HTTPException(status_code=400, detail="mode must be 'analyst', 'decision_maker', or 'consultant'.")
    try:
        return answer_question(dataset, req.question, mode=req.mode)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Copilot failed: {e}")


@app.post("/api/copilot/brief")
def copilot_brief(session_id: str):
    """'Consultant Mode' one-click Management Brief: Executive Summary, Key
    Findings, Risks, Recommended Actions, Scenario Summary."""
    dataset = _get_dataset_or_404(session_id)
    try:
        return generate_management_brief(dataset)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Brief generation failed: {e}")


# ---------- serve the frontend from this same service ----------
# Mounted LAST and deliberately at "/" so every /api/* route above still
# matches first — Starlette checks routes in registration order, so this
# only catches requests nothing else claimed (i.e. the dashboard's own
# files). This lets one deployed service serve both API and UI on one URL,
# with no CORS or "which origin do I call" complexity for a live demo.
_frontend_dir = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.isdir(_frontend_dir):
    app.mount("/", StaticFiles(directory=_frontend_dir, html=True), name="frontend")
