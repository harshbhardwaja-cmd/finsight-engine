"""
Given a classified intent, calls into engine/* and assembles exactly the
metrics relevant to that question. This dict is the ONLY numeric data the
narrator (LLM) is allowed to see and reference.
"""
from __future__ import annotations
from typing import Any

from engine.ratios import compute_ratios
from engine.health_score import compute_health_score
from engine.red_flags import detect_red_flags
from engine.scenarios import run_scenario, run_all_scenarios

_RATIO_CATEGORY_BY_INTENT = {
    "profitability": "profitability",
    "liquidity": "liquidity",
    "leverage": "leverage",
    "working_capital": "working_capital",
    "cash_flow": "cash_flow",
}


def gather_metrics(dataset: dict[str, Any], intent: str) -> dict[str, Any]:
    ratios = compute_ratios(dataset)
    period = ratios["periods"][-1]

    if intent == "health_score":
        return {"period": period, "health_score": compute_health_score(dataset)}

    if intent == "red_flags":
        return {"period": period, "red_flags": detect_red_flags(dataset)}

    if intent in _RATIO_CATEGORY_BY_INTENT:
        category = _RATIO_CATEGORY_BY_INTENT[intent]
        return {
            "period": period,
            "category": category,
            "metrics": {k: v[-1] for k, v in ratios[category].items()},
            "trend": ratios[category] if len(ratios["periods"]) > 1 else None,
            "periods": ratios["periods"],
        }

    if intent in ("scenario_bear", "scenario_bull", "scenario_base"):
        name = intent.replace("scenario_", "")
        return {"period": period, "scenario": run_scenario(dataset, name)}

    if intent == "scenario_all":
        return {"period": period, "scenarios": run_all_scenarios(dataset)}

    # overview / fallback
    return {
        "period": period,
        "company_name": dataset.get("company_name"),
        "health_score": compute_health_score(dataset),
        "top_kpis": {
            "revenue": dataset["income_statement"]["revenue"][-1],
            "net_margin": ratios["profitability"]["net_margin"][-1],
            "current_ratio": ratios["liquidity"]["current_ratio"][-1],
            "debt_to_equity": ratios["leverage"]["debt_to_equity"][-1],
            "free_cash_flow": ratios["cash_flow"]["free_cash_flow"][-1],
        },
        "red_flags": detect_red_flags(dataset)[:5],
    }


def _pct_change(prev, curr):
    if prev in (0, None) or curr is None:
        return None
    return (curr - prev) / abs(prev)


def _ebitda_at(dataset: dict[str, Any], i: int) -> float:
    inc = dataset["income_statement"]
    gross_profit = inc["revenue"][i] - inc["cogs"][i]
    ebit = gross_profit - inc["operating_expenses"][i]
    return ebit + inc["da"][i]


def gather_brief_metrics(dataset: dict[str, Any]) -> dict[str, Any]:
    """
    Assembles everything the Management Brief generator is allowed to
    narrate: health score, period-over-period KPI deltas, red flags, and
    all three scenarios. Same rule as the Copilot — the brief generator can
    only ever reference what's in this dict.
    """
    ratios = compute_ratios(dataset)
    periods = ratios["periods"]
    n = len(periods)
    inc = dataset["income_statement"]

    current_period = periods[-1]
    prior_period = periods[-2] if n > 1 else None

    revenue_growth = _pct_change(inc["revenue"][-2], inc["revenue"][-1]) if n > 1 else None
    cogs_growth = _pct_change(inc["cogs"][-2], inc["cogs"][-1]) if n > 1 else None
    opex_growth = _pct_change(inc["operating_expenses"][-2], inc["operating_expenses"][-1]) if n > 1 else None
    net_income_growth = _pct_change(inc["net_income"][-2], inc["net_income"][-1]) if n > 1 else None

    ebitda_curr = _ebitda_at(dataset, n - 1)
    ebitda_prior = _ebitda_at(dataset, n - 2) if n > 1 else None
    ebitda_growth = _pct_change(ebitda_prior, ebitda_curr) if n > 1 else None

    gm_curr = ratios["profitability"]["gross_margin"][-1]
    gm_prior = ratios["profitability"]["gross_margin"][-2] if n > 1 else None
    gross_margin_change_pts = (gm_curr - gm_prior) if (gm_prior is not None and gm_curr is not None) else None

    return {
        "company_name": dataset.get("company_name"),
        "current_period": current_period,
        "prior_period": prior_period,
        "health_score": compute_health_score(dataset),
        "kpi_deltas": {
            "revenue": {"current": inc["revenue"][-1], "growth_pct": revenue_growth},
            "ebitda": {"current": round(ebitda_curr, 2), "growth_pct": ebitda_growth},
            "net_income": {"current": inc["net_income"][-1], "growth_pct": net_income_growth},
            "cogs_growth_pct": cogs_growth,
            "opex_growth_pct": opex_growth,
            "gross_margin_change_pts": gross_margin_change_pts,
        },
        "current_ratios": {
            "net_margin": ratios["profitability"]["net_margin"][-1],
            "current_ratio": ratios["liquidity"]["current_ratio"][-1],
            "debt_to_equity": ratios["leverage"]["debt_to_equity"][-1],
            "cash_conversion_cycle": ratios["working_capital"]["cash_conversion_cycle"][-1],
            "free_cash_flow": ratios["cash_flow"]["free_cash_flow"][-1],
        },
        "red_flags": detect_red_flags(dataset),
        "scenarios": run_all_scenarios(dataset),
    }
