import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from engine.sample_data import SAMPLE_DATASET
from copilot.metrics_gatherer import gather_brief_metrics
from copilot.brief import TemplateBriefGenerator, REQUIRED_KEYS
from copilot.pipeline import generate_management_brief


def test_gather_brief_metrics_shape():
    m = gather_brief_metrics(SAMPLE_DATASET)
    assert m["current_period"] == "FY2024"
    assert m["prior_period"] == "FY2023"
    assert "health_score" in m
    assert "kpi_deltas" in m
    assert "scenarios" in m
    assert set(m["scenarios"].keys()) == {"bear", "base", "bull"}


def test_gather_brief_metrics_deltas_are_correct():
    m = gather_brief_metrics(SAMPLE_DATASET)
    expected_rev_growth = (13_500_000 - 12_000_000) / 12_000_000
    assert abs(m["kpi_deltas"]["revenue"]["growth_pct"] - expected_rev_growth) < 1e-9


def test_gather_brief_metrics_single_period_handles_missing_prior():
    import copy
    single = copy.deepcopy(SAMPLE_DATASET)
    single["periods"] = [single["periods"][-1]]
    for section in ["income_statement", "balance_sheet", "cash_flow"]:
        for k in single[section]:
            single[section][k] = [single[section][k][-1]]
    m = gather_brief_metrics(single)
    assert m["prior_period"] is None
    assert m["kpi_deltas"]["revenue"]["growth_pct"] is None


def test_template_brief_generator_returns_all_required_keys():
    m = gather_brief_metrics(SAMPLE_DATASET)
    brief = TemplateBriefGenerator().generate(m)
    for key in REQUIRED_KEYS:
        assert key in brief
    assert isinstance(brief["key_findings"], list) and len(brief["key_findings"]) > 0
    assert isinstance(brief["risks"], list) and len(brief["risks"]) > 0
    assert isinstance(brief["recommended_actions"], list) and len(brief["recommended_actions"]) > 0
    assert isinstance(brief["executive_summary"], str) and len(brief["executive_summary"]) > 0
    assert isinstance(brief["scenario_summary"], str) and len(brief["scenario_summary"]) > 0


def test_template_brief_references_real_health_score():
    m = gather_brief_metrics(SAMPLE_DATASET)
    brief = TemplateBriefGenerator().generate(m)
    assert str(m["health_score"]["composite_score"]) in brief["executive_summary"]


def test_template_brief_no_risks_message_when_no_flags():
    m = gather_brief_metrics(SAMPLE_DATASET)
    m["red_flags"] = []
    brief = TemplateBriefGenerator().generate(m)
    assert "No material risks" in brief["risks"][0]


def test_full_pipeline_management_brief():
    result = generate_management_brief(SAMPLE_DATASET, generator=TemplateBriefGenerator())
    assert result["company_name"] == SAMPLE_DATASET["company_name"]
    assert result["period"] == "FY2024"
    assert set(result["brief"].keys()) == set(REQUIRED_KEYS)


def test_pipeline_brief_defaults_to_template_without_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    result = generate_management_brief(SAMPLE_DATASET)
    assert set(result["brief"].keys()) == set(REQUIRED_KEYS)
