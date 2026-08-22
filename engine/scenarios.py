"""
What-If simulator: projects one period forward from the latest actuals using
adjustable driver assumptions, then recomputes ratios + health score on the
projection. Bear/Base/Bull are just named presets of the same mechanism.

All math is deterministic. No LLM involvement.
"""
from __future__ import annotations
from copy import deepcopy
from typing import Any
from .ratios import compute_ratios
from .health_score import compute_health_score
from .driver_model import has_driver_data, project_revenue_driver_based

DEFAULT_ASSUMPTIONS = {
    "revenue_growth": 0.0,       # e.g. 0.10 = +10%  (ignored if customer_growth+arpu_growth both set)
    "customer_growth": None,     # driver-based alternative to revenue_growth — needs operating_metrics.customers
    "arpu_growth": None,         # driver-based alternative to revenue_growth — needs operating_metrics.customers
    "cogs_pct_of_revenue": None,  # None = hold prior period's COGS/revenue ratio
    "opex_growth": 0.0,
    "da_growth": 0.0,
    "interest_rate_change": 0.0,  # additive change to effective interest rate
    "capex_pct_of_revenue": None,  # None = hold prior ratio
    "dso_days_change": 0,          # additive change to DSO, flows into receivables
    "tax_rate": None,              # None = hold prior effective tax rate
}

SCENARIO_PRESETS = {
    "bear": {"revenue_growth": -0.08, "cogs_pct_of_revenue": None, "opex_growth": 0.02,
              "interest_rate_change": 0.015, "dso_days_change": 10},
    "base": {"revenue_growth": 0.05, "opex_growth": 0.04},
    "bull": {"revenue_growth": 0.15, "cogs_pct_of_revenue": None, "opex_growth": 0.06,
              "interest_rate_change": -0.005, "dso_days_change": -5},
}


def _last(block, key):
    return block[key][-1]


def project_period(data: dict[str, Any], assumptions: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a NEW dataset with one additional projected period appended."""
    a = {**DEFAULT_ASSUMPTIONS, **(assumptions or {})}
    projected = deepcopy(data)
    inc, bs, cf = data["income_statement"], data["balance_sheet"], data["cash_flow"]

    prev_revenue = _last(inc, "revenue")
    prev_cogs = _last(inc, "cogs")
    prev_opex = _last(inc, "operating_expenses")
    prev_da = _last(inc, "da")
    prev_interest = _last(inc, "interest_expense")
    prev_tax = _last(inc, "tax_expense")
    prev_ni = _last(inc, "net_income")
    prev_debt = _last(bs, "short_term_debt") + _last(bs, "long_term_debt")
    prev_capex = _last(cf, "capex")

    new_revenue = prev_revenue * (1 + a["revenue_growth"])
    driver_projection = None
    if a["customer_growth"] is not None and a["arpu_growth"] is not None and has_driver_data(data):
        driver_projection = project_revenue_driver_based(data, a["customer_growth"], a["arpu_growth"])
        new_revenue = driver_projection["projected_revenue"]

    cogs_ratio = a["cogs_pct_of_revenue"] if a["cogs_pct_of_revenue"] is not None else (
        prev_cogs / prev_revenue if prev_revenue else 0)
    new_cogs = new_revenue * cogs_ratio

    new_opex = prev_opex * (1 + a["opex_growth"])
    new_da = prev_da * (1 + a["da_growth"])

    effective_rate = (prev_interest / prev_debt) if prev_debt else 0.0
    new_interest = prev_debt * (effective_rate + a["interest_rate_change"])

    gross_profit = new_revenue - new_cogs
    ebit = gross_profit - new_opex
    pretax = ebit - new_interest

    tax_rate = a["tax_rate"] if a["tax_rate"] is not None else (
        prev_tax / (prev_ni + prev_tax) if (prev_ni + prev_tax) else 0.21)
    new_tax = max(0.0, pretax * tax_rate)
    new_ni = pretax - new_tax

    # Balance sheet: receivables driven by DSO, everything else held flat except cash plug
    prev_dso = (_last(bs, "receivables") / prev_revenue * 365) if prev_revenue else 0
    new_dso = max(0, prev_dso + a["dso_days_change"])
    new_receivables = new_dso / 365 * new_revenue

    capex_ratio = a["capex_pct_of_revenue"] if a["capex_pct_of_revenue"] is not None else (
        abs(prev_capex) / prev_revenue if prev_revenue else 0)
    new_capex = -(capex_ratio * new_revenue)

    new_op_cf = new_ni + new_da  # simplified indirect method, ignoring WC deltas beyond receivables
    delta_recv = new_receivables - _last(bs, "receivables")
    new_op_cf -= delta_recv

    new_equity = _last(bs, "equity") + new_ni  # retained earnings roll-forward, no dividends assumed
    new_cash = _last(bs, "cash") + new_op_cf + new_capex

    next_label = f"{data['periods'][-1]}+1P"

    projected["periods"] = data["periods"] + [next_label]
    for k, v in [("revenue", new_revenue), ("cogs", new_cogs), ("operating_expenses", new_opex),
                 ("da", new_da), ("interest_expense", new_interest), ("tax_expense", new_tax),
                 ("net_income", new_ni)]:
        projected["income_statement"][k] = inc[k] + [v]

    for k in ["cash", "receivables", "inventory", "other_current_assets", "ppe_net",
              "other_noncurrent_assets", "payables", "short_term_debt",
              "other_current_liabilities", "long_term_debt", "other_noncurrent_liabilities"]:
        held = _last(bs, k)
        projected["balance_sheet"][k] = bs[k] + [held]
    projected["balance_sheet"]["cash"] = bs["cash"] + [new_cash]
    projected["balance_sheet"]["receivables"] = bs["receivables"] + [new_receivables]
    projected["balance_sheet"]["equity"] = bs["equity"] + [new_equity]

    for k, v in [("operating_cf", new_op_cf), ("capex", new_capex),
                 ("financing_cf", 0.0), ("investing_cf", new_capex)]:
        projected["cash_flow"][k] = cf[k] + [v]

    if has_driver_data(data):
        if driver_projection is not None:
            new_customers = driver_projection["projected_customers"]
        else:
            new_customers = data["operating_metrics"]["customers"][-1]  # hold flat if not driver-modeled
        projected["operating_metrics"]["customers"] = data["operating_metrics"]["customers"] + [new_customers]

    projected["_driver_projection"] = driver_projection
    return projected


def run_scenario(data: dict[str, Any], scenario_name: str) -> dict[str, Any]:
    if scenario_name not in SCENARIO_PRESETS:
        raise ValueError(f"Unknown scenario '{scenario_name}'. Choose from {list(SCENARIO_PRESETS)}.")
    assumptions = SCENARIO_PRESETS[scenario_name]
    projected = project_period(data, assumptions)
    return _summarize_projection(projected, scenario_name, assumptions)


def run_all_scenarios(data: dict[str, Any]) -> dict[str, Any]:
    return {name: run_scenario(data, name) for name in SCENARIO_PRESETS}


def run_custom_scenario(data: dict[str, Any], assumptions: dict[str, Any]) -> dict[str, Any]:
    projected = project_period(data, assumptions)
    return _summarize_projection(projected, "custom", assumptions)


def _summarize_projection(projected, name, assumptions) -> dict[str, Any]:
    ratios = compute_ratios(projected)
    health = compute_health_score(projected)
    return {
        "scenario": name,
        "assumptions": assumptions,
        "projected_period": projected["periods"][-1],
        "projected_net_income": round(projected["income_statement"]["net_income"][-1], 2),
        "projected_revenue": round(projected["income_statement"]["revenue"][-1], 2),
        "driver_projection": projected.get("_driver_projection"),
        "health_score": health,
        "key_ratios": {
            "net_margin": ratios["profitability"]["net_margin"][-1],
            "current_ratio": ratios["liquidity"]["current_ratio"][-1],
            "debt_to_equity": ratios["leverage"]["debt_to_equity"][-1],
            "free_cash_flow": ratios["cash_flow"]["free_cash_flow"][-1],
        },
    }


def sensitivity_table(data: dict[str, Any], driver_x: str, values_x: list[float],
                       driver_y: str, values_y: list[float],
                       output_metric: str = "projected_net_income") -> dict[str, Any]:
    """
    Build a 2D grid varying two assumption drivers, reading `output_metric`
    off the summarized projection for each cell.
    driver_x / driver_y must be keys in DEFAULT_ASSUMPTIONS.
    output_metric: "projected_net_income" | "projected_revenue" or a health_score field.
    """
    if driver_x not in DEFAULT_ASSUMPTIONS or driver_y not in DEFAULT_ASSUMPTIONS:
        raise ValueError("driver_x/driver_y must be valid assumption keys.")

    grid = []
    for vy in values_y:
        row = []
        for vx in values_x:
            assumptions = {driver_x: vx, driver_y: vy}
            summary = run_custom_scenario(data, assumptions)
            if output_metric == "health_score":
                value = summary["health_score"]["composite_score"]
            else:
                value = summary.get(output_metric)
            row.append(value)
        grid.append(row)

    return {
        "driver_x": driver_x, "values_x": values_x,
        "driver_y": driver_y, "values_y": values_y,
        "output_metric": output_metric,
        "grid": grid,
    }
