"""
Red Flag Radar: rule-based anomaly/risk detection across periods.
Every flag is triggered by an explicit, documented numeric threshold —
no LLM judgment involved.
"""
from __future__ import annotations
from typing import Any
from .ratios import compute_ratios


def _pct_change(prev, curr):
    if prev in (None, 0) or curr is None:
        return None
    return (curr - prev) / abs(prev)


def detect_red_flags(data: dict[str, Any]) -> list[dict[str, Any]]:
    ratios = compute_ratios(data)
    periods = ratios["periods"]
    n = len(periods)
    flags: list[dict[str, Any]] = []

    def add(severity, code, period, message):
        flags.append({"severity": severity, "code": code, "period": period, "message": message})

    if n < 2:
        # Still run single-period threshold checks
        i = n - 1
        _single_period_checks(ratios, periods, i, add)
        return flags

    for i in range(n):
        _single_period_checks(ratios, periods, i, add)
        if i == 0:
            continue
        # Trend-based checks (period-over-period)
        rev_growth = _pct_change(
            None, None  # placeholder, replaced below using raw revenue
        )
        revenue_prev = data["income_statement"]["revenue"][i - 1]
        revenue_curr = data["income_statement"]["revenue"][i]
        rev_growth = _pct_change(revenue_prev, revenue_curr)
        if rev_growth is not None and rev_growth < -0.10:
            add("high", "REVENUE_DECLINE",
                periods[i], f"Revenue fell {abs(rev_growth):.1%} vs {periods[i-1]}.")

        dso_prev = ratios["working_capital"]["days_sales_outstanding"][i - 1]
        dso_curr = ratios["working_capital"]["days_sales_outstanding"][i]
        if dso_prev is not None and dso_curr is not None and dso_curr > dso_prev * 1.25:
            add("medium", "RISING_DSO", periods[i],
                f"Days Sales Outstanding rose from {dso_prev:.0f} to {dso_curr:.0f} days "
                f"(receivables collection is slowing — possible channel stuffing or customer stress).")

        margin_prev = ratios["profitability"]["gross_margin"][i - 1]
        margin_curr = ratios["profitability"]["gross_margin"][i]
        if margin_prev is not None and margin_curr is not None and (margin_prev - margin_curr) > 0.05:
            add("medium", "MARGIN_COMPRESSION", periods[i],
                f"Gross margin compressed {(margin_prev - margin_curr):.1%} pts vs {periods[i-1]}.")

        debt_prev = ratios["leverage"]["debt_to_equity"][i - 1]
        debt_curr = ratios["leverage"]["debt_to_equity"][i]
        if debt_prev is not None and debt_curr is not None and debt_curr > debt_prev * 1.30 and debt_curr > 1.0:
            add("high", "RISING_LEVERAGE", periods[i],
                f"Debt-to-equity jumped from {debt_prev:.2f}x to {debt_curr:.2f}x.")

        ni_prev = data["income_statement"]["net_income"][i - 1]
        ni_curr = data["income_statement"]["net_income"][i]
        ocf_curr = data["cash_flow"]["operating_cf"][i]
        if ni_curr is not None and ni_curr > 0 and ocf_curr is not None and ocf_curr < 0:
            add("high", "EARNINGS_QUALITY", periods[i],
                "Net income is positive but operating cash flow is negative — earnings quality concern.")

    return flags


def _single_period_checks(ratios, periods, i, add):
    current_ratio = ratios["liquidity"]["current_ratio"][i]
    if current_ratio is not None and current_ratio < 1.0:
        add("high", "LOW_LIQUIDITY", periods[i],
            f"Current ratio is {current_ratio:.2f} (below 1.0) — current liabilities exceed current assets.")

    interest_cov = ratios["leverage"]["interest_coverage"][i]
    if interest_cov is not None and interest_cov < 1.5:
        add("high", "LOW_INTEREST_COVERAGE", periods[i],
            f"Interest coverage is {interest_cov:.2f}x — thin cushion over debt obligations.")

    ccc = ratios["working_capital"]["cash_conversion_cycle"][i]
    if ccc is not None and ccc > 120:
        add("medium", "LONG_CASH_CYCLE", periods[i],
            f"Cash conversion cycle is {ccc:.0f} days — cash is tied up a long time in operations.")

    fcf_margin = ratios["cash_flow"]["fcf_margin"][i]
    if fcf_margin is not None and fcf_margin < 0:
        add("medium", "NEGATIVE_FCF", periods[i], "Free cash flow margin is negative this period.")
