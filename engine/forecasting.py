"""
Forecasting: projects a metric's next value(s) from its own history, using
two methods, and reports which was more accurate on a backtest so the
consumer isn't just trusting one model blindly.

  - linear_trend: ordinary least squares fit of value vs. time index.
    Simple, stable, ignores recent acceleration/deceleration.
  - holt_linear: Holt's linear (double) exponential smoothing — a level +
    trend model that weights recent observations more heavily. Better when
    growth is compounding rather than linear, more sensitive to noise.

Backtest: leave-last-period-out. Fit each method on all periods except the
last, forecast one step, compare to the actual last period via MAPE (mean
absolute percentage error). Needs at least 3 periods to backtest at all —
with fewer, `backtest` is None rather than a fabricated number.

No LLM involvement — this stays in engine/ deliberately, same as everything
else that produces a number.
"""
from __future__ import annotations
from typing import Any
import numpy as np

MIN_PERIODS_TO_FORECAST = 2
MIN_PERIODS_TO_BACKTEST = 3


def linear_trend_forecast(values: list[float], periods_ahead: int = 1) -> dict[str, Any]:
    if len(values) < MIN_PERIODS_TO_FORECAST:
        raise ValueError(f"Need at least {MIN_PERIODS_TO_FORECAST} periods to forecast, got {len(values)}.")
    x = np.arange(len(values))
    slope, intercept = np.polyfit(x, values, 1)
    forecast = [float(slope * (len(values) - 1 + i) + intercept) for i in range(1, periods_ahead + 1)]
    return {"method": "linear_trend", "forecast": forecast,
            "params": {"slope": round(float(slope), 4), "intercept": round(float(intercept), 2)}}


def holt_linear_forecast(values: list[float], periods_ahead: int = 1,
                          alpha: float = 0.5, beta: float = 0.3) -> dict[str, Any]:
    """Holt's linear exponential smoothing (level + trend), no seasonality.
    alpha weights the level toward recent observations; beta weights the
    trend toward the recent change in level."""
    if len(values) < MIN_PERIODS_TO_FORECAST:
        raise ValueError(f"Need at least {MIN_PERIODS_TO_FORECAST} periods to forecast, got {len(values)}.")
    level = values[0]
    trend = values[1] - values[0]
    for i in range(1, len(values)):
        actual = values[i]
        prev_level = level
        level = alpha * actual + (1 - alpha) * (level + trend)
        trend = beta * (level - prev_level) + (1 - beta) * trend
    forecast = [float(level + (i + 1) * trend) for i in range(periods_ahead)]
    return {"method": "holt_linear", "forecast": forecast,
            "params": {"alpha": alpha, "beta": beta,
                       "final_level": round(float(level), 2), "final_trend": round(float(trend), 2)}}


_METHODS = {"linear_trend": linear_trend_forecast, "holt_linear": holt_linear_forecast}


def _mape(actual: float, predicted: float) -> float | None:
    if actual in (0, None) or predicted is None:
        return None
    return abs((actual - predicted) / actual)


def backtest_method(values: list[float], method_fn) -> dict[str, Any] | None:
    """Leave-last-out backtest: fit on values[:-1], forecast 1 step, compare to values[-1]."""
    if len(values) < MIN_PERIODS_TO_BACKTEST:
        return None
    train = values[:-1]
    actual = values[-1]
    result = method_fn(train, periods_ahead=1)
    predicted = result["forecast"][0]
    return {"predicted": round(predicted, 2), "actual": actual, "mape": _mape(actual, predicted)}


def forecast_series(periods: list[str], values: list[float], periods_ahead: int = 1) -> dict[str, Any]:
    """
    Runs both forecasting methods, backtests each (if enough history), and
    recommends whichever had the lower backtest MAPE. Returns everything —
    caller (or the Copilot narrator) decides what to surface.
    """
    if len(values) < MIN_PERIODS_TO_FORECAST:
        return {
            "error": f"Need at least {MIN_PERIODS_TO_FORECAST} periods to forecast, got {len(values)}.",
            "periods_provided": len(values),
        }

    results: dict[str, Any] = {}
    for name, fn in _METHODS.items():
        forecast_result = fn(values, periods_ahead=periods_ahead)
        forecast_result["backtest"] = backtest_method(values, fn)
        results[name] = forecast_result

    recommended = None
    best_mape = None
    for name, r in results.items():
        bt = r.get("backtest")
        if bt and bt.get("mape") is not None:
            if best_mape is None or bt["mape"] < best_mape:
                best_mape = bt["mape"]
                recommended = name

    next_period_labels = [f"{periods[-1]}+{i}F" for i in range(1, periods_ahead + 1)]

    return {
        "periods_provided": len(values),
        "forecast_periods": next_period_labels,
        "methods": results,
        "recommended_method": recommended,
        "recommended_reason": (
            f"Lower backtest MAPE ({best_mape:.2%})." if recommended else
            "Not enough history to backtest (need >=3 periods) — defaulting to linear_trend."
        ),
    }


def forecast_metric(dataset: dict[str, Any], section: str, field: str, periods_ahead: int = 1) -> dict[str, Any]:
    values = dataset.get(section, {}).get(field)
    if not values:
        return {"error": f"No data found at {section}.{field}."}
    return forecast_series(dataset["periods"], values, periods_ahead)
