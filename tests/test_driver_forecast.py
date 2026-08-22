import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import copy

from engine.sample_data import SAMPLE_DATASET, SAMPLE_DATASET_5YR
from engine.driver_model import (
    has_driver_data, compute_arpu_series, decompose_revenue_growth, project_revenue_driver_based,
)
from engine.scenarios import run_custom_scenario
from engine.forecasting import linear_trend_forecast, holt_linear_forecast, forecast_series, forecast_metric


# ---------- driver model ----------

def test_has_driver_data_true_for_sample_datasets():
    assert has_driver_data(SAMPLE_DATASET)
    assert has_driver_data(SAMPLE_DATASET_5YR)


def test_has_driver_data_false_without_operating_metrics():
    stripped = copy.deepcopy(SAMPLE_DATASET)
    del stripped["operating_metrics"]
    assert not has_driver_data(stripped)


def test_arpu_series_matches_revenue_over_customers():
    arpu = compute_arpu_series(SAMPLE_DATASET)
    expected = [12_000_000 / 480, 13_500_000 / 505]
    assert arpu == expected


def test_decompose_revenue_growth_recombines_to_actual_growth():
    decomp = decompose_revenue_growth(SAMPLE_DATASET_5YR)
    assert len(decomp) == 4  # 5 periods -> 4 transitions
    for d in decomp:
        recombined = (1 + d["customer_growth"]) * (1 + d["arpu_growth"]) - 1
        assert abs(recombined - d["revenue_growth"]) < 1e-9


def test_decompose_flags_pricing_as_primary_driver_in_latest_period():
    decomp = decompose_revenue_growth(SAMPLE_DATASET_5YR)
    latest = decomp[-1]
    assert latest["period"] == "FY2024"
    assert latest["primary_driver"] == "pricing"
    assert latest["arpu_growth"] > latest["customer_growth"]


def test_project_revenue_driver_based_matches_manual_calc():
    result = project_revenue_driver_based(SAMPLE_DATASET_5YR, customer_growth=0.10, arpu_growth=0.05)
    base_customers = 505
    base_arpu = 13_500_000 / 505
    expected_revenue = base_customers * 1.10 * base_arpu * 1.05
    assert abs(result["projected_revenue"] - expected_revenue) < 1.0


def test_project_revenue_driver_based_requires_driver_data():
    stripped = copy.deepcopy(SAMPLE_DATASET)
    del stripped["operating_metrics"]
    try:
        project_revenue_driver_based(stripped, 0.1, 0.05)
        assert False, "should have raised"
    except ValueError:
        pass


# ---------- scenarios integration ----------

def test_scenario_driver_based_overrides_flat_growth():
    result = run_custom_scenario(SAMPLE_DATASET_5YR, {"customer_growth": 0.08, "arpu_growth": 0.03})
    assert result["driver_projection"] is not None
    expected = 505 * 1.08 * (13_500_000 / 505) * 1.03
    assert abs(result["projected_revenue"] - expected) < 1.0


def test_scenario_flat_growth_unaffected_when_no_driver_assumptions():
    result = run_custom_scenario(SAMPLE_DATASET_5YR, {"revenue_growth": 0.10})
    assert result["driver_projection"] is None
    assert abs(result["projected_revenue"] - 13_500_000 * 1.10) < 1.0


def test_scenario_appends_customer_count_when_driver_data_present():
    from engine.scenarios import project_period
    projected = project_period(SAMPLE_DATASET_5YR, {"customer_growth": 0.08, "arpu_growth": 0.03})
    assert len(projected["operating_metrics"]["customers"]) == 6
    assert abs(projected["operating_metrics"]["customers"][-1] - 505 * 1.08) < 0.01


# ---------- forecasting ----------

def test_linear_trend_forecast_basic():
    result = linear_trend_forecast([100, 110, 120, 130], periods_ahead=1)
    assert abs(result["forecast"][0] - 140) < 1e-6


def test_linear_trend_requires_min_periods():
    try:
        linear_trend_forecast([100])
        assert False
    except ValueError:
        pass


def test_holt_linear_forecast_basic():
    result = holt_linear_forecast([100, 110, 121, 133], periods_ahead=1)
    assert result["forecast"][0] > 133  # should keep trending up


def test_forecast_series_insufficient_history_returns_error_not_crash():
    result = forecast_series(["FY2024"], [100], periods_ahead=1)
    assert "error" in result


def test_forecast_series_no_backtest_with_two_periods():
    result = forecast_series(["FY2023", "FY2024"], [100, 110], periods_ahead=1)
    assert result["methods"]["linear_trend"]["backtest"] is None
    assert result["recommended_method"] is None


def test_forecast_series_backtests_and_recommends_with_enough_history():
    result = forecast_series(SAMPLE_DATASET_5YR["periods"],
                              SAMPLE_DATASET_5YR["income_statement"]["revenue"], periods_ahead=2)
    assert result["recommended_method"] in ("linear_trend", "holt_linear")
    assert len(result["methods"]["linear_trend"]["forecast"]) == 2
    assert len(result["forecast_periods"]) == 2


def test_forecast_metric_wraps_forecast_series():
    result = forecast_metric(SAMPLE_DATASET_5YR, "income_statement", "revenue", periods_ahead=1)
    assert "methods" in result


def test_forecast_metric_missing_field_returns_error():
    result = forecast_metric(SAMPLE_DATASET_5YR, "income_statement", "nonexistent_field")
    assert "error" in result
