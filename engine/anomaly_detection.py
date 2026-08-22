"""
Statistical Anomaly Detection: flags a metric's latest period-over-period
change as anomalous when it's an outlier vs. that metric's OWN historical
growth pattern — not against a fixed threshold like engine/red_flags.py.

Method: leave-one-out z-score. For a metric's growth-rate series
[g_1, g_2, ..., g_n], the latest value g_n is compared against the mean and
sample standard deviation of [g_1, ..., g_{n-1}]:

    z = (g_n - mean(g_1..g_{n-1})) / stdev(g_1..g_{n-1})

This needs enough history to be meaningful — MIN_HISTORY_POINTS prior growth
observations at minimum (a std-dev of two numbers is not trustworthy). With
fewer periods than that, detection is skipped for that metric entirely
(never silently guessed at) and `coverage_report()` explains why.

This is a *complement* to engine/red_flags.py, not a replacement: red_flags
catches known danger patterns via fixed thresholds (works from day one, even
with 2 periods of data); this module catches "this doesn't look like this
company's normal behavior" via statistics (needs several years of history).
"""
from __future__ import annotations
import statistics
from typing import Any

MIN_HISTORY_POINTS = 3       # minimum prior growth observations required
DEFAULT_Z_THRESHOLD = 2.0    # ~95% of a normal distribution falls within this

# metric_name -> (section, field)
TRACKED_RAW_METRICS: dict[str, tuple[str, str]] = {
    "revenue": ("income_statement", "revenue"),
    "cogs": ("income_statement", "cogs"),
    "operating_expenses": ("income_statement", "operating_expenses"),
    "net_income": ("income_statement", "net_income"),
    "receivables": ("balance_sheet", "receivables"),
    "inventory": ("balance_sheet", "inventory"),
    "payables": ("balance_sheet", "payables"),
    "operating_cf": ("cash_flow", "operating_cf"),
}

# Pairs worth checking for RELATIVE growth anomalies (metric_a growing
# unusually fast relative to metric_b, vs. their own historical relationship)
RELATIVE_GROWTH_PAIRS: list[tuple[str, str]] = [
    ("receivables", "revenue"),   # the spec's headline example
    ("inventory", "revenue"),
    ("operating_expenses", "revenue"),
]


def _growth_series(values: list[float]) -> list[float] | None:
    """Returns None (not a list with Nones in it) if any period can't be
    computed, so callers can cleanly skip the whole metric rather than
    silently working around a gap."""
    out = []
    for i in range(1, len(values)):
        prev, curr = values[i - 1], values[i]
        if prev in (0, None) or curr is None:
            return None
        out.append((curr - prev) / abs(prev))
    return out


def _leave_one_out_zscore(series: list[float]) -> float | None:
    if len(series) < MIN_HISTORY_POINTS + 1:
        return None
    history = series[:-1]
    latest = series[-1]
    mean = statistics.mean(history)
    std = statistics.stdev(history)  # sample stdev, needs len(history) >= 2 (guaranteed by MIN_HISTORY_POINTS check)
    if std == 0:
        return None  # no variance in history — can't compute a meaningful z-score
    return (latest - mean) / std


def coverage_report(data: dict[str, Any]) -> dict[str, Any]:
    """Explains, before any detection runs, whether there's enough history
    to run statistical detection at all — and if not, exactly how many more
    periods are needed."""
    n_periods = len(data.get("periods", []))
    n_periods_needed = MIN_HISTORY_POINTS + 2  # +1 for the growth-series offset, +1 for the tested point
    return {
        "periods_provided": n_periods,
        "periods_required": n_periods_needed,
        "has_sufficient_history": n_periods >= n_periods_needed,
    }


def detect_statistical_anomalies(data: dict[str, Any],
                                  z_threshold: float = DEFAULT_Z_THRESHOLD) -> list[dict[str, Any]]:
    periods = data["periods"]
    anomalies: list[dict[str, Any]] = []

    for metric_name, (section, field) in TRACKED_RAW_METRICS.items():
        values = data.get(section, {}).get(field)
        if not values or len(values) != len(periods):
            continue
        growth = _growth_series(values)
        if growth is None:
            continue
        z = _leave_one_out_zscore(growth)
        if z is None or abs(z) < z_threshold:
            continue
        history = growth[:-1]
        severity = "high" if abs(z) >= 3.0 else "medium"
        direction = "increase" if z > 0 else "decrease"
        anomalies.append({
            "type": "growth_outlier",
            "metric": metric_name,
            "period": periods[-1],
            "latest_growth_pct": round(growth[-1], 4),
            "historical_mean_growth_pct": round(statistics.mean(history), 4),
            "historical_std_growth_pct": round(statistics.stdev(history), 4),
            "z_score": round(z, 2),
            "severity": severity,
            "message": (
                f"{metric_name.replace('_', ' ').title()} changed {growth[-1]:+.1%} in {periods[-1]} — "
                f"a {abs(z):.1f}-sigma {direction} vs. its own historical growth pattern "
                f"(avg {statistics.mean(history):+.1%})."
            ),
        })

    for metric_a, metric_b in RELATIVE_GROWTH_PAIRS:
        rel = _relative_growth_anomaly(data, metric_a, metric_b, z_threshold)
        if rel:
            anomalies.append(rel)

    return anomalies


def _relative_growth_anomaly(data: dict[str, Any], metric_a: str, metric_b: str,
                              z_threshold: float) -> dict[str, Any] | None:
    periods = data["periods"]
    section_a, field_a = TRACKED_RAW_METRICS[metric_a]
    section_b, field_b = TRACKED_RAW_METRICS[metric_b]
    values_a = data.get(section_a, {}).get(field_a)
    values_b = data.get(section_b, {}).get(field_b)
    if not values_a or not values_b or len(values_a) != len(periods) or len(values_b) != len(periods):
        return None

    growth_a = _growth_series(values_a)
    growth_b = _growth_series(values_b)
    if growth_a is None or growth_b is None:
        return None

    excess = [ga - gb for ga, gb in zip(growth_a, growth_b)]
    z = _leave_one_out_zscore(excess)
    if z is None or abs(z) < z_threshold:
        return None

    history = excess[:-1]
    severity = "high" if abs(z) >= 3.0 else "medium"
    latest_excess = excess[-1]
    return {
        "type": "relative_growth_outlier",
        "metric": f"{metric_a}_vs_{metric_b}",
        "period": periods[-1],
        "latest_excess_growth_pts": round(latest_excess, 4),
        "historical_mean_excess_growth_pts": round(statistics.mean(history), 4),
        "historical_std_excess_growth_pts": round(statistics.stdev(history), 4),
        "z_score": round(z, 2),
        "severity": severity,
        "message": (
            f"{metric_a.title()} grew {latest_excess:+.1%} pts faster than {metric_b} in {periods[-1]} "
            f"than their historical relationship would predict ({abs(z):.1f}-sigma outlier) — "
            f"worth investigating whether {metric_a} quality has changed."
        ),
    }
