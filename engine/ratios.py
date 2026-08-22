"""
Deterministic KPI / ratio calculations. Pure arithmetic — no LLM involvement.

Public API: compute_ratios(dataset) -> dict keyed by category, each a dict of
lists (one value per period, aligned to dataset["periods"]).
"""
from __future__ import annotations
from typing import Any


def _safe_div(a: float, b: float) -> float | None:
    if b in (0, None) or a is None:
        return None
    return a / b


def compute_ratios(data: dict[str, Any]) -> dict[str, Any]:
    periods = data["periods"]
    n = len(periods)
    inc = data["income_statement"]
    bs = data["balance_sheet"]
    cf = data["cash_flow"]

    def s(block, key, i):
        v = block.get(key, [0] * n)[i]
        return v if isinstance(v, (int, float)) else 0.0

    profitability = {"gross_margin": [], "operating_margin": [], "net_margin": [],
                      "ebitda_margin": [], "return_on_assets": [], "return_on_equity": []}
    liquidity = {"current_ratio": [], "quick_ratio": [], "cash_ratio": []}
    leverage = {"debt_to_equity": [], "debt_to_assets": [], "interest_coverage": []}
    working_capital = {"net_working_capital": [], "days_sales_outstanding": [],
                        "days_inventory_outstanding": [], "days_payable_outstanding": [],
                        "cash_conversion_cycle": []}
    cash_flow = {"operating_cf_margin": [], "free_cash_flow": [], "fcf_margin": [],
                 "capex_to_revenue": []}

    for i in range(n):
        revenue = s(inc, "revenue", i)
        cogs = s(inc, "cogs", i)
        opex = s(inc, "operating_expenses", i)
        da = s(inc, "da", i)
        interest = s(inc, "interest_expense", i)
        tax = s(inc, "tax_expense", i)
        net_income = s(inc, "net_income", i)

        gross_profit = revenue - cogs
        ebit = gross_profit - opex
        ebitda = ebit + da

        cash = s(bs, "cash", i)
        recv = s(bs, "receivables", i)
        inv = s(bs, "inventory", i)
        other_ca = s(bs, "other_current_assets", i)
        ppe = s(bs, "ppe_net", i)
        other_nca = s(bs, "other_noncurrent_assets", i)
        payables = s(bs, "payables", i)
        st_debt = s(bs, "short_term_debt", i)
        other_cl = s(bs, "other_current_liabilities", i)
        lt_debt = s(bs, "long_term_debt", i)
        other_ncl = s(bs, "other_noncurrent_liabilities", i)
        equity = s(bs, "equity", i)

        current_assets = cash + recv + inv + other_ca
        total_assets = current_assets + ppe + other_nca
        current_liabilities = payables + st_debt + other_cl
        total_liabilities = current_liabilities + lt_debt + other_ncl
        total_debt = st_debt + lt_debt

        op_cf = s(cf, "operating_cf", i)
        capex = s(cf, "capex", i)

        # Profitability
        profitability["gross_margin"].append(_safe_div(gross_profit, revenue))
        profitability["operating_margin"].append(_safe_div(ebit, revenue))
        profitability["net_margin"].append(_safe_div(net_income, revenue))
        profitability["ebitda_margin"].append(_safe_div(ebitda, revenue))
        profitability["return_on_assets"].append(_safe_div(net_income, total_assets))
        profitability["return_on_equity"].append(_safe_div(net_income, equity))

        # Liquidity
        liquidity["current_ratio"].append(_safe_div(current_assets, current_liabilities))
        liquidity["quick_ratio"].append(_safe_div(cash + recv, current_liabilities))
        liquidity["cash_ratio"].append(_safe_div(cash, current_liabilities))

        # Leverage
        leverage["debt_to_equity"].append(_safe_div(total_debt, equity))
        leverage["debt_to_assets"].append(_safe_div(total_debt, total_assets))
        leverage["interest_coverage"].append(_safe_div(ebit, interest))

        # Working capital
        nwc = current_assets - current_liabilities
        working_capital["net_working_capital"].append(nwc)
        dso = _safe_div(recv, revenue)
        dio = _safe_div(inv, cogs)
        dpo = _safe_div(payables, cogs)
        dso_days = dso * 365 if dso is not None else None
        dio_days = dio * 365 if dio is not None else None
        dpo_days = dpo * 365 if dpo is not None else None
        working_capital["days_sales_outstanding"].append(dso_days)
        working_capital["days_inventory_outstanding"].append(dio_days)
        working_capital["days_payable_outstanding"].append(dpo_days)
        if dso_days is not None and dio_days is not None and dpo_days is not None:
            working_capital["cash_conversion_cycle"].append(dso_days + dio_days - dpo_days)
        else:
            working_capital["cash_conversion_cycle"].append(None)

        # Cash flow
        cash_flow["operating_cf_margin"].append(_safe_div(op_cf, revenue))
        fcf = op_cf - abs(capex)
        cash_flow["free_cash_flow"].append(fcf)
        cash_flow["fcf_margin"].append(_safe_div(fcf, revenue))
        cash_flow["capex_to_revenue"].append(_safe_div(abs(capex), revenue))

    return {
        "periods": periods,
        "profitability": profitability,
        "liquidity": liquidity,
        "leverage": leverage,
        "working_capital": working_capital,
        "cash_flow": cash_flow,
    }
