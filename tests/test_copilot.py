import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from engine.sample_data import SAMPLE_DATASET
from copilot.question_understanding import classify_question
from copilot.metrics_gatherer import gather_metrics
from copilot.narrator import TemplateNarrator
from copilot.pipeline import answer_question


def test_classify_health_score_question():
    u = classify_question("What's the overall health score for this company?")
    assert u.intent == "health_score"


def test_classify_red_flags_question():
    u = classify_question("Are there any red flags or risks I should know about?")
    assert u.intent == "red_flags"


def test_classify_scenario_bear_question():
    u = classify_question("What happens in a worst case / bear scenario?")
    assert u.intent == "scenario_bear"


def test_classify_liquidity_question():
    u = classify_question("Can the company pay its short-term bills? What's the current ratio?")
    assert u.intent == "liquidity"


def test_classify_falls_back_to_overview():
    u = classify_question("blah blah nonsense unrelated text")
    assert u.intent == "overview"


def test_invalid_mode_raises():
    import pytest
    with __import__("pytest").raises(ValueError):
        classify_question("health score?", mode="not_a_real_mode")


def test_gather_metrics_health_score():
    m = gather_metrics(SAMPLE_DATASET, "health_score")
    assert "health_score" in m
    assert 0 <= m["health_score"]["composite_score"] <= 100


def test_gather_metrics_red_flags():
    m = gather_metrics(SAMPLE_DATASET, "red_flags")
    assert "red_flags" in m
    assert isinstance(m["red_flags"], list)


def test_gather_metrics_scenario():
    m = gather_metrics(SAMPLE_DATASET, "scenario_bear")
    assert m["scenario"]["scenario"] == "bear"


def test_gather_metrics_only_contains_computed_numbers():
    """The metrics dict is the ceiling on what the LLM can say — it must
    only ever contain what the engine actually produced."""
    m = gather_metrics(SAMPLE_DATASET, "profitability")
    ratios_from_engine = m["metrics"]
    assert set(ratios_from_engine.keys()) <= {
        "gross_margin", "operating_margin", "net_margin", "ebitda_margin",
        "return_on_assets", "return_on_equity",
    }


def test_template_narrator_health_score():
    metrics = gather_metrics(SAMPLE_DATASET, "health_score")
    text = TemplateNarrator().narrate("health score?", metrics, "analyst")
    assert str(metrics["health_score"]["composite_score"]) in text
    assert metrics["health_score"]["grade"] in text


def test_template_narrator_no_flags():
    metrics = {"period": "FY2024", "red_flags": []}
    text = TemplateNarrator().narrate("any risks?", metrics, "analyst")
    assert "No red flags" in text


def test_full_pipeline_offline():
    result = answer_question(SAMPLE_DATASET, "How healthy is this company overall?",
                              mode="decision_maker", narrator=TemplateNarrator())
    assert result["intent"] == "health_score"
    assert result["mode"] == "decision_maker"
    assert "answer" in result and len(result["answer"]) > 0
    assert "health_score" in result["metrics_used"]


def test_pipeline_defaults_to_template_narrator_without_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    result = answer_question(SAMPLE_DATASET, "What are the red flags?", mode="analyst")
    assert isinstance(result["answer"], str) and len(result["answer"]) > 0
