"""
Financial Health Score: a single 0-100 composite built from the most recent
period's ratios, deterministic and rule-based (no LLM).

Weights (documented so they can be tuned without touching logic elsewhere):
  Profitability   30%
  Liquidity       20%
  Leverage        25%
  Cash Flow       25%
"""
from __future__ import annotations
from typing import Any
from .ratios import compute_ratios

WEIGHTS = {"profitability": 0.30, "liquidity": 0.20, "leverage": 0.25, "cash_flow": 0.25}


def _clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def _score_profitability(r: dict) -> float:
    net_margin = r["net_margin"][-1]
    roe = r["return_on_equity"][-1]
    ebitda_margin = r["ebitda_margin"][-1]
    parts = []
    if net_margin is not None:
        parts.append(_clamp((net_margin / 0.15) * 100))       # 15% net margin -> 100
    if roe is not None:
        parts.append(_clamp((roe / 0.20) * 100))               # 20% ROE -> 100
    if ebitda_margin is not None:
        parts.append(_clamp((ebitda_margin / 0.25) * 100))     # 25% EBITDA margin -> 100
    return sum(parts) / len(parts) if parts else 50.0


def _score_liquidity(r: dict) -> float:
    current_ratio = r["current_ratio"][-1]
    quick_ratio = r["quick_ratio"][-1]
    parts = []
    if current_ratio is not None:
        # 1.0 -> 40, 2.0 -> 90, >2.5 caps near 100; <1.0 penalized steeply
        parts.append(_clamp(40 + (current_ratio - 1.0) * 50))
    if quick_ratio is not None:
        parts.append(_clamp(40 + (quick_ratio - 0.8) * 60))
    return sum(parts) / len(parts) if parts else 50.0


def _score_leverage(r: dict) -> float:
    d_to_e = r["debt_to_equity"][-1]
    interest_cov = r["interest_coverage"][-1]
    parts = []
    if d_to_e is not None:
        # 0 debt -> 100, 1.0x -> 60, 2.5x+ -> near 0
        parts.append(_clamp(100 - d_to_e * 40))
    if interest_cov is not None:
        # 8x+ coverage -> 100, 1x -> ~15, <1x -> low
        parts.append(_clamp((interest_cov / 8.0) * 100))
    return sum(parts) / len(parts) if parts else 50.0


def _score_cash_flow(r: dict) -> float:
    fcf_margin = r["fcf_margin"][-1]
    op_cf_margin = r["operating_cf_margin"][-1]
    parts = []
    if fcf_margin is not None:
        parts.append(_clamp((fcf_margin / 0.12) * 100))
    if op_cf_margin is not None:
        parts.append(_clamp((op_cf_margin / 0.15) * 100))
    return sum(parts) / len(parts) if parts else 50.0


def _grade(score: float) -> str:
    if score >= 85: return "A"
    if score >= 70: return "B"
    if score >= 55: return "C"
    if score >= 40: return "D"
    return "F"


def compute_health_score(data: dict[str, Any]) -> dict[str, Any]:
    ratios = compute_ratios(data)
    prof = _score_profitability(ratios["profitability"])
    liq = _score_liquidity(ratios["liquidity"])
    lev = _score_leverage(ratios["leverage"])
    cf = _score_cash_flow(ratios["cash_flow"])

    composite = (prof * WEIGHTS["profitability"] + liq * WEIGHTS["liquidity"] +
                 lev * WEIGHTS["leverage"] + cf * WEIGHTS["cash_flow"])

    return {
        "period": ratios["periods"][-1],
        "composite_score": round(composite, 1),
        "grade": _grade(composite),
        "components": {
            "profitability": {"score": round(prof, 1), "weight": WEIGHTS["profitability"]},
            "liquidity": {"score": round(liq, 1), "weight": WEIGHTS["liquidity"]},
            "leverage": {"score": round(lev, 1), "weight": WEIGHTS["leverage"]},
            "cash_flow": {"score": round(cf, 1), "weight": WEIGHTS["cash_flow"]},
        },
    }
