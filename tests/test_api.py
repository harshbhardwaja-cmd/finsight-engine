import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
from api.main import app

client = TestClient(app)
TEMPLATE_PATH = os.path.join(os.path.dirname(__file__), "..", "finsight_input_template.xlsx")


def _sample_session():
    r = client.post("/api/sample")
    assert r.status_code == 200
    return r.json()["session_id"]


def test_health_check():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_sample_session_creates_and_validates():
    r = client.post("/api/sample")
    assert r.status_code == 200
    body = r.json()
    assert "session_id" in body
    assert body["validation"]["is_valid"] is True


def test_upload_real_template_file():
    with open(TEMPLATE_PATH, "rb") as f:
        r = client.post("/api/upload", files={"file": ("finsight_input_template.xlsx", f,
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                         data={"company_name": "Test Uploads Inc."})
    assert r.status_code == 200
    body = r.json()
    assert body["company_name"] == "Test Uploads Inc."
    assert body["load_report"]["unmapped_count"] == 0
    assert body["validation"]["is_valid"] is True


def test_ratios_endpoint():
    sid = _sample_session()
    r = client.get("/api/ratios", params={"session_id": sid})
    assert r.status_code == 200
    body = r.json()
    assert "profitability" in body


def test_health_score_endpoint():
    sid = _sample_session()
    r = client.get("/api/health-score", params={"session_id": sid})
    assert r.status_code == 200
    body = r.json()
    assert 0 <= body["composite_score"] <= 100


def test_red_flags_endpoint():
    sid = _sample_session()
    r = client.get("/api/red-flags", params={"session_id": sid})
    assert r.status_code == 200
    assert "flags" in r.json()


def test_validation_endpoint():
    sid = _sample_session()
    r = client.get("/api/validation", params={"session_id": sid})
    assert r.status_code == 200
    assert r.json()["is_valid"] is True


def test_overview_endpoint():
    sid = _sample_session()
    r = client.get("/api/overview", params={"session_id": sid})
    assert r.status_code == 200
    body = r.json()
    assert "health_score" in body
    assert "top_kpis" in body


def test_default_scenarios_endpoint():
    sid = _sample_session()
    r = client.get("/api/scenarios/default", params={"session_id": sid})
    assert r.status_code == 200
    body = r.json()
    assert set(body.keys()) == {"bear", "base", "bull"}


def test_custom_scenario_endpoint():
    sid = _sample_session()
    r = client.post("/api/scenarios/custom", params={"session_id": sid},
                     json={"revenue_growth": 0.2})
    assert r.status_code == 200
    body = r.json()
    assert body["scenario"] == "custom"


def test_sensitivity_endpoint():
    sid = _sample_session()
    r = client.post("/api/sensitivity", json={
        "session_id": sid,
        "driver_x": "revenue_growth", "values_x": [-0.1, 0.0, 0.1],
        "driver_y": "opex_growth", "values_y": [0.0, 0.05],
    })
    assert r.status_code == 200
    body = r.json()
    assert len(body["grid"]) == 2


def test_missing_session_returns_404():
    r = client.get("/api/ratios", params={"session_id": "does-not-exist"})
    assert r.status_code == 404


def test_assumptions_schema_endpoint():
    r = client.get("/api/scenarios/assumptions-schema")
    assert r.status_code == 200
    assert "drivers" in r.json()


def test_copilot_ask_health_score(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    sid = _sample_session()
    r = client.post("/api/copilot/ask", json={
        "session_id": sid, "question": "How healthy is this company?", "mode": "decision_maker",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["intent"] == "health_score"
    assert len(body["answer"]) > 0


def test_copilot_ask_invalid_mode():
    sid = _sample_session()
    r = client.post("/api/copilot/ask", json={
        "session_id": sid, "question": "How healthy is this company?", "mode": "bogus",
    })
    assert r.status_code == 400


def test_copilot_ask_missing_session():
    r = client.post("/api/copilot/ask", json={
        "session_id": "nope", "question": "health score?", "mode": "analyst",
    })
    assert r.status_code == 404


def test_copilot_brief_endpoint(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    sid = _sample_session()
    r = client.post("/api/copilot/brief", params={"session_id": sid})
    assert r.status_code == 200
    body = r.json()
    assert body["period"] == "FY2024"
    assert set(body["brief"].keys()) == {
        "executive_summary", "key_findings", "risks", "recommended_actions", "scenario_summary",
    }


def test_copilot_brief_missing_session():
    r = client.post("/api/copilot/brief", params={"session_id": "nope"})
    assert r.status_code == 404


def test_sample_five_year_session():
    r = client.post("/api/sample", params={"five_year": True})
    assert r.status_code == 200
    body = r.json()
    assert len(body["periods"]) == 5


def test_anomalies_insufficient_history_on_default_sample():
    sid = _sample_session()
    r = client.get("/api/anomalies", params={"session_id": sid})
    assert r.status_code == 200
    body = r.json()
    assert body["coverage"]["has_sufficient_history"] is False
    assert body["anomalies"] == []


def test_anomalies_detected_on_five_year_sample():
    r = client.post("/api/sample", params={"five_year": True})
    sid = r.json()["session_id"]
    r2 = client.get("/api/anomalies", params={"session_id": sid})
    assert r2.status_code == 200
    body = r2.json()
    assert body["coverage"]["has_sufficient_history"] is True
    assert len(body["anomalies"]) > 0
    assert any(a["metric"] == "receivables_vs_revenue" for a in body["anomalies"])


def test_anomalies_missing_session():
    r = client.get("/api/anomalies", params={"session_id": "nope"})
    assert r.status_code == 404


def test_drivers_endpoint():
    sid = _sample_session()
    r = client.get("/api/drivers", params={"session_id": sid})
    assert r.status_code == 200
    body = r.json()
    assert body["has_driver_data"] is True
    assert len(body["decomposition"]) == 1  # 2 periods -> 1 transition


def test_drivers_endpoint_missing_session():
    r = client.get("/api/drivers", params={"session_id": "nope"})
    assert r.status_code == 404


def test_forecast_endpoint_default_revenue():
    r = client.post("/api/sample", params={"five_year": True})
    sid = r.json()["session_id"]
    r2 = client.get("/api/forecast", params={"session_id": sid, "periods_ahead": 2})
    assert r2.status_code == 200
    body = r2.json()
    assert "methods" in body
    assert len(body["forecast_periods"]) == 2


def test_forecast_endpoint_invalid_section():
    sid = _sample_session()
    r = client.get("/api/forecast", params={"session_id": sid, "section": "not_a_section"})
    assert r.status_code == 400


def test_forecast_endpoint_missing_field():
    sid = _sample_session()
    r = client.get("/api/forecast", params={"session_id": sid, "field": "nonexistent"})
    assert r.status_code == 400


def test_custom_scenario_accepts_driver_assumptions():
    r = client.post("/api/sample", params={"five_year": True})
    sid = r.json()["session_id"]
    r2 = client.post("/api/scenarios/custom", params={"session_id": sid},
                      json={"customer_growth": 0.08, "arpu_growth": 0.03})
    assert r2.status_code == 200
    body = r2.json()
    assert body["driver_projection"] is not None
