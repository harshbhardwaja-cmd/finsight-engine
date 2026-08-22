"""
Management Brief generator ("Consultant Mode" one-click output).

Same narration-only discipline as narrator.py: the generator receives a
pre-computed metrics dict (from metrics_gatherer.gather_brief_metrics) and
is only allowed to narrate/structure it into five sections — it never
computes a new figure.

Output shape (both implementations return exactly this):
{
  "executive_summary": str,
  "key_findings": [str, ...],
  "risks": [str, ...],
  "recommended_actions": [str, ...],
  "scenario_summary": str,
}
"""
from __future__ import annotations
import json
import os
import re
from abc import ABC, abstractmethod
from typing import Any

BRIEF_SYSTEM_PROMPT = """You are Finsight's Management Brief generator. You will be given a JSON \
object of financial metrics that a separate, already-verified calculation engine computed \
(health score, period-over-period KPI deltas, red flags, and Bear/Base/Bull scenarios).

Produce a management brief with exactly five sections. Respond with ONLY a JSON object, no \
other text, no markdown fences, matching this shape:

{
  "executive_summary": "2-3 sentences, the single most important takeaway",
  "key_findings": ["3-5 short bullet points on what's driving performance"],
  "risks": ["2-4 short bullet points, only risks actually evidenced in the metrics"],
  "recommended_actions": ["2-4 short, concrete, actionable bullet points"],
  "scenario_summary": "1-2 sentences comparing Bear/Base/Bull outcomes"
}

STRICT RULES:
- Only reference numbers present in the provided JSON. Never invent or recompute a figure.
- If prior-period data isn't available, don't claim a trend that isn't there.
- Keep every bullet concrete and specific to the numbers given, not generic business advice.
- Respond with ONLY the JSON object — no preamble, no markdown code fences.
"""

REQUIRED_KEYS = ["executive_summary", "key_findings", "risks", "recommended_actions", "scenario_summary"]


class BriefGenerator(ABC):
    @abstractmethod
    def generate(self, metrics: dict[str, Any]) -> dict[str, Any]:
        ...


class LLMBriefGenerator(BriefGenerator):
    def __init__(self, model: str = "claude-sonnet-4-6", api_key: str | None = None):
        import anthropic
        self.client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))
        self.model = model

    def generate(self, metrics: dict[str, Any]) -> dict[str, Any]:
        user_content = f"Metrics JSON (the only numbers you may use):\n{json.dumps(metrics, indent=2, default=str)}"
        response = self.client.messages.create(
            model=self.model,
            max_tokens=800,
            system=BRIEF_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_content}],
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        cleaned = re.sub(r"^```(json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError:
            # Fall back to the deterministic generator rather than ship malformed output
            return TemplateBriefGenerator().generate(metrics)
        for key in REQUIRED_KEYS:
            parsed.setdefault(key, "" if key in ("executive_summary", "scenario_summary") else [])
        return parsed


class TemplateBriefGenerator(BriefGenerator):
    """Deterministic, offline brief generator — no network calls. Default
    fallback and used directly in tests."""

    def generate(self, metrics: dict[str, Any]) -> dict[str, Any]:
        return {
            "executive_summary": self._executive_summary(metrics),
            "key_findings": self._key_findings(metrics),
            "risks": self._risks(metrics),
            "recommended_actions": self._recommended_actions(metrics),
            "scenario_summary": self._scenario_summary(metrics),
        }

    def _executive_summary(self, m: dict[str, Any]) -> str:
        hs = m["health_score"]
        deltas = m["kpi_deltas"]
        rev = deltas["revenue"]
        parts = [f"{m.get('company_name', 'The company')}'s financial health score is "
                 f"{hs['composite_score']}/100 (grade {hs['grade']}) as of {m['current_period']}."]
        if rev.get("growth_pct") is not None:
            direction = "grew" if rev["growth_pct"] >= 0 else "declined"
            parts.append(f"Revenue {direction} {abs(rev['growth_pct']):.1%} vs {m['prior_period']}.")
        ebitda = deltas.get("ebitda", {})
        if ebitda.get("growth_pct") is not None:
            direction = "grew" if ebitda["growth_pct"] >= 0 else "declined"
            parts.append(f"EBITDA {direction} {abs(ebitda['growth_pct']):.1%} over the same period.")
        return " ".join(parts)

    def _key_findings(self, m: dict[str, Any]) -> list[str]:
        findings = []
        deltas = m["kpi_deltas"]
        if deltas.get("cogs_growth_pct") is not None:
            findings.append(f"COGS grew {deltas['cogs_growth_pct']:.1%} vs {m['prior_period']}.")
        if deltas.get("opex_growth_pct") is not None:
            findings.append(f"Operating expenses grew {deltas['opex_growth_pct']:.1%} vs {m['prior_period']}.")
        if deltas.get("gross_margin_change_pts") is not None:
            pts = deltas["gross_margin_change_pts"]
            direction = "expanded" if pts >= 0 else "compressed"
            findings.append(f"Gross margin {direction} {abs(pts):.1%} pts vs {m['prior_period']}.")
        cr = m["current_ratios"]
        findings.append(f"Net margin stands at {cr['net_margin']:.1%}, current ratio at {cr['current_ratio']:.2f}x.")
        if cr.get("cash_conversion_cycle") is not None:
            findings.append(f"Cash conversion cycle is {cr['cash_conversion_cycle']:.0f} days.")
        return findings[:5]

    def _risks(self, m: dict[str, Any]) -> list[str]:
        flags = m.get("red_flags", [])
        if not flags:
            return ["No material risks flagged by the Red Flag Radar this period."]
        severity_order = {"high": 0, "medium": 1, "low": 2}
        top = sorted(flags, key=lambda f: severity_order.get(f["severity"], 3))[:4]
        return [f"[{f['severity'].upper()}] {f['message']}" for f in top]

    def _recommended_actions(self, m: dict[str, Any]) -> list[str]:
        actions = []
        codes = {f["code"] for f in m.get("red_flags", [])}
        if "RISING_DSO" in codes or "LONG_CASH_CYCLE" in codes:
            actions.append("Tighten receivables collection to reduce Days Sales Outstanding.")
        if "MARGIN_COMPRESSION" in codes:
            actions.append("Review pricing and input costs driving gross margin compression.")
        if "RISING_LEVERAGE" in codes or "LOW_INTEREST_COVERAGE" in codes:
            actions.append("Reassess debt levels and near-term financing needs.")
        if "NEGATIVE_FCF" in codes or "EARNINGS_QUALITY" in codes:
            actions.append("Investigate the gap between reported earnings and operating cash flow.")
        if "LOW_LIQUIDITY" in codes:
            actions.append("Build a short-term liquidity buffer; current liabilities exceed current assets.")
        if not actions:
            hs = m["health_score"]["components"]
            weakest = min(hs, key=lambda k: hs[k]["score"])
            actions.append(f"Prioritize {weakest.replace('_', ' ')}, the weakest component of the health score.")
        return actions[:4]

    def _scenario_summary(self, m: dict[str, Any]) -> str:
        s = m.get("scenarios", {})
        if not s:
            return "No scenario data available."
        bear_ni = s["bear"]["projected_net_income"]
        base_ni = s["base"]["projected_net_income"]
        bull_ni = s["bull"]["projected_net_income"]
        return (f"Projected net income ranges from {bear_ni:,.0f} in the bear case to "
                f"{bull_ni:,.0f} in the bull case, with a base case of {base_ni:,.0f}.")


def get_default_brief_generator() -> BriefGenerator:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return LLMBriefGenerator()
    return TemplateBriefGenerator()
