import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import copy

from engine.sample_data import SAMPLE_DATASET, SAMPLE_DATASET_5YR
from engine.anomaly_detection import (
    detect_statistical_anomalies, coverage_report, _leave_one_out_zscore, _growth_series,
)


def test_coverage_report_insufficient_for_two_periods():
    report = coverage_report(SAMPLE_DATASET)
    assert report["periods_provided"] == 2
    assert report["has_sufficient_history"] is False


def test_coverage_report_sufficient_for_five_periods():
    report = coverage_report(SAMPLE_DATASET_5YR)
    assert report["periods_provided"] == 5
    assert report["has_sufficient_history"] is True


def test_two_period_dataset_returns_no_anomalies_not_an_error():
    # Should degrade gracefully, not raise or fabricate a z-score from 1 data point.
    result = detect_statistical_anomalies(SAMPLE_DATASET)
    assert result == []


def test_five_year_dataset_flags_receivables_outlier():
    anomalies = detect_statistical_anomalies(SAMPLE_DATASET_5YR)
    metrics_flagged = {a["metric"] for a in anomalies}
    assert "receivables" in metrics_flagged
    receivables_anomaly = next(a for a in anomalies if a["metric"] == "receivables")
    assert receivables_anomaly["z_score"] > 2.0
    assert receivables_anomaly["severity"] == "high"


def test_five_year_dataset_flags_receivables_vs_revenue_relative_growth():
    """This is the spec's headline example: receivables growing unusually
    fast RELATIVE to revenue, not just growing fast in isolation."""
    anomalies = detect_statistical_anomalies(SAMPLE_DATASET_5YR)
    rel = next((a for a in anomalies if a["metric"] == "receivables_vs_revenue"), None)
    assert rel is not None
    assert rel["type"] == "relative_growth_outlier"
    assert rel["z_score"] > 2.0


def test_revenue_alone_is_not_flagged():
    """Revenue growth accelerating isn't inherently a problem — the dataset
    is constructed so revenue's own z-score stays under threshold while
    working-capital metrics (which grew unusually relative to revenue) do
    get flagged. This distinguishes signal from noise."""
    anomalies = detect_statistical_anomalies(SAMPLE_DATASET_5YR)
    metrics_flagged = {a["metric"] for a in anomalies}
    assert "revenue" not in metrics_flagged


def test_higher_threshold_flags_fewer_anomalies():
    lenient = detect_statistical_anomalies(SAMPLE_DATASET_5YR, z_threshold=2.0)
    strict = detect_statistical_anomalies(SAMPLE_DATASET_5YR, z_threshold=8.0)
    assert len(strict) <= len(lenient)


def test_zero_variance_history_does_not_divide_by_zero():
    flat = copy.deepcopy(SAMPLE_DATASET_5YR)
    # Make the first 4 periods' revenue grow by an identical amount each year -> zero variance history
    flat["income_statement"]["revenue"] = [10_000_000, 11_000_000, 12_100_000, 13_310_000, 20_000_000]
    # should not raise, and should skip that metric rather than divide by zero
    result = detect_statistical_anomalies(flat)
    assert isinstance(result, list)


def test_growth_series_returns_none_on_missing_prior_value():
    assert _growth_series([0, 100]) is None


def test_leave_one_out_zscore_requires_minimum_history():
    assert _leave_one_out_zscore([0.05, 0.06]) is None  # too few points
    assert _leave_one_out_zscore([0.05, 0.06, 0.05, 0.30]) is not None
