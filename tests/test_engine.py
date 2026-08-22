import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from engine.sample_data import SAMPLE_DATASET
from engine.validation import validate_dataset
from engine.ratios import compute_ratios
from engine.health_score import compute_health_score
from engine.red_flags import detect_red_flags
from engine.scenarios import run_scenario, run_all_scenarios, run_custom_scenario, sensitivity_table
import copy


def test_validate_sample_dataset_is_valid():
    result = validate_dataset(SAMPLE_DATASET)
    assert result.is_valid, [i.message for i in result.errors()]


def test_validate_catches_missing_field():
    bad = copy.deepcopy(SAMPLE_DATASET)
    del bad["income_statement"]["revenue"]
    result = validate_dataset(bad)
    assert not result.is_valid
    assert any("revenue" in i.field for i in result.errors())


def test_validate_catches_mismatched_length():
    bad = copy.deepcopy(SAMPLE_DATASET)
    bad["income_statement"]["revenue"] = [1000]
    result = validate_dataset(bad)
    assert not result.is_valid


def test_compute_ratios_basic_shape():
    r = compute_ratios(SAMPLE_DATASET)
    assert set(r.keys()) == {"periods", "profitability", "liquidity", "leverage",
                              "working_capital", "cash_flow"}
    for category in ["profitability", "liquidity", "leverage", "working_capital", "cash_flow"]:
        for metric, values in r[category].items():
            assert len(values) == len(SAMPLE_DATASET["periods"])


def test_compute_ratios_known_values():
    r = compute_ratios(SAMPLE_DATASET)
    # FY2024 gross margin = (13.5M - 8.3M) / 13.5M
    expected_gm = (13_500_000 - 8_300_000) / 13_500_000
    assert abs(r["profitability"]["gross_margin"][1] - expected_gm) < 1e-9
    # current ratio FY2024
    ca = 1_150_000 + 1_950_000 + 2_200_000 + 320_000
    cl = 1_250_000 + 700_000 + 420_000
    assert abs(r["liquidity"]["current_ratio"][1] - ca / cl) < 1e-9


def test_health_score_in_range():
    h = compute_health_score(SAMPLE_DATASET)
    assert 0 <= h["composite_score"] <= 100
    assert h["grade"] in ("A", "B", "C", "D", "F")
    total_weight = sum(c["weight"] for c in h["components"].values())
    assert abs(total_weight - 1.0) < 1e-9


def test_red_flags_detects_low_liquidity():
    stressed = copy.deepcopy(SAMPLE_DATASET)
    stressed["balance_sheet"]["short_term_debt"][-1] = 5_000_000
    flags = detect_red_flags(stressed)
    codes = {f["code"] for f in flags}
    assert "LOW_LIQUIDITY" in codes


def test_red_flags_detects_revenue_decline():
    declining = copy.deepcopy(SAMPLE_DATASET)
    declining["income_statement"]["revenue"][-1] = 9_000_000
    flags = detect_red_flags(declining)
    codes = {f["code"] for f in flags}
    assert "REVENUE_DECLINE" in codes


def test_red_flags_none_for_healthy_company():
    # sample dataset shouldn't trip the more severe flags
    flags = detect_red_flags(SAMPLE_DATASET)
    codes = {f["code"] for f in flags}
    assert "LOW_LIQUIDITY" not in codes
    assert "REVENUE_DECLINE" not in codes


def test_scenario_bear_worse_than_bull():
    bear = run_scenario(SAMPLE_DATASET, "bear")
    bull = run_scenario(SAMPLE_DATASET, "bull")
    assert bear["projected_net_income"] < bull["projected_net_income"]
    assert bear["health_score"]["composite_score"] <= bull["health_score"]["composite_score"]


def test_run_all_scenarios_returns_three():
    all_s = run_all_scenarios(SAMPLE_DATASET)
    assert set(all_s.keys()) == {"bear", "base", "bull"}


def test_custom_scenario_respects_assumptions():
    s = run_custom_scenario(SAMPLE_DATASET, {"revenue_growth": 0.5})
    assert s["projected_revenue"] > SAMPLE_DATASET["income_statement"]["revenue"][-1] * 1.4


def test_sensitivity_table_shape():
    table = sensitivity_table(
        SAMPLE_DATASET, "revenue_growth", [-0.1, 0.0, 0.1],
        "opex_growth", [0.0, 0.05], output_metric="projected_net_income",
    )
    assert len(table["grid"]) == 2
    assert all(len(row) == 3 for row in table["grid"])
    # monotonic in revenue growth, holding opex fixed
    row0 = table["grid"][0]
    assert row0[0] < row0[1] < row0[2]
