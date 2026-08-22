"""
Driver-based revenue model: Revenue = Customers x ARPU (Average Revenue Per
Customer), instead of a single flat growth-rate assumption. This is only
available when the dataset supplies customer counts — flat growth-rate
modeling (engine/scenarios.py) remains the default/fallback when it doesn't.

Why this matters over a flat rate: "revenue grows 10%" hides WHY. Driver
decomposition tells you whether that 10% came from adding customers,
charging existing customers more, or both — and those have very different
strategic implications (acquisition problem vs. pricing/retention problem).
"""
from __future__ import annotations
from typing import Any


def has_driver_data(dataset: dict[str, Any]) -> bool:
    metrics = dataset.get("operating_metrics")
    if not metrics or "customers" not in metrics:
        return False
    customers = metrics["customers"]
    revenue = dataset.get("income_statement", {}).get("revenue")
    return bool(customers) and bool(revenue) and len(customers) == len(revenue)


def compute_arpu_series(dataset: dict[str, Any]) -> list[float]:
    """Average Revenue Per Customer, one value per period."""
    if not has_driver_data(dataset):
        raise ValueError("Dataset has no operating_metrics.customers — driver-based decomposition unavailable.")
    revenue = dataset["income_statement"]["revenue"]
    customers = dataset["operating_metrics"]["customers"]
    return [r / c if c else None for r, c in zip(revenue, customers)]


def decompose_revenue_growth(dataset: dict[str, Any]) -> list[dict[str, Any]]:
    """
    For each period-over-period transition, splits revenue growth into a
    customer-count component and an ARPU component:
        (1 + revenue_growth) ~= (1 + customer_growth) * (1 + arpu_growth)
    Returns one entry per transition (periods[1:]).
    """
    if not has_driver_data(dataset):
        return []
    periods = dataset["periods"]
    customers = dataset["operating_metrics"]["customers"]
    revenue = dataset["income_statement"]["revenue"]
    arpu = compute_arpu_series(dataset)

    out = []
    for i in range(1, len(periods)):
        cust_prev, cust_curr = customers[i - 1], customers[i]
        arpu_prev, arpu_curr = arpu[i - 1], arpu[i]
        rev_prev, rev_curr = revenue[i - 1], revenue[i]

        customer_growth = (cust_curr - cust_prev) / cust_prev if cust_prev else None
        arpu_growth = (arpu_curr - arpu_prev) / arpu_prev if arpu_prev else None
        revenue_growth = (rev_curr - rev_prev) / rev_prev if rev_prev else None

        out.append({
            "period": periods[i],
            "customers": cust_curr,
            "customer_growth": customer_growth,
            "arpu": round(arpu_curr, 2) if arpu_curr is not None else None,
            "arpu_growth": arpu_growth,
            "revenue_growth": revenue_growth,
            "primary_driver": _primary_driver(customer_growth, arpu_growth),
        })
    return out


def _primary_driver(customer_growth: float | None, arpu_growth: float | None) -> str | None:
    if customer_growth is None or arpu_growth is None:
        return None
    if abs(customer_growth) < 1e-9 and abs(arpu_growth) < 1e-9:
        return "flat"
    if customer_growth <= 0 and arpu_growth > 0:
        return "pricing_only"
    if arpu_growth <= 0 and customer_growth > 0:
        return "customer_growth_only"
    return "customer_growth" if abs(customer_growth) >= abs(arpu_growth) else "pricing"


def project_revenue_driver_based(dataset: dict[str, Any], customer_growth: float,
                                  arpu_growth: float) -> dict[str, Any]:
    """Projects next-period revenue as Customers(1+g_c) x ARPU(1+g_a), reading
    the latest actual customer count and ARPU as the base."""
    if not has_driver_data(dataset):
        raise ValueError("Dataset has no operating_metrics.customers — driver-based projection unavailable.")
    customers = dataset["operating_metrics"]["customers"]
    revenue = dataset["income_statement"]["revenue"]

    last_customers = customers[-1]
    last_arpu = revenue[-1] / last_customers if last_customers else 0

    projected_customers = last_customers * (1 + customer_growth)
    projected_arpu = last_arpu * (1 + arpu_growth)
    projected_revenue = projected_customers * projected_arpu

    return {
        "base_customers": last_customers,
        "base_arpu": round(last_arpu, 2),
        "customer_growth": customer_growth,
        "arpu_growth": arpu_growth,
        "projected_customers": round(projected_customers, 2),
        "projected_arpu": round(projected_arpu, 2),
        "projected_revenue": round(projected_revenue, 2),
    }
