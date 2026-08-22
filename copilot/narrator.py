"""
Narration layer — the ONLY place in this codebase that talks to an LLM.

Two implementations behind one interface:
  - LLMNarrator: calls Claude via the Anthropic API. Used when
    ANTHROPIC_API_KEY is set.
  - TemplateNarrator: deterministic, offline, no network/API key required.
    Used automatically as a fallback (and directly in tests, so the test
    suite never depends on network access or burns API credits).

Both are given the EXACT SAME contract: a dict of pre-computed metrics + the
user's question + a mode. Neither is allowed to introduce a number that
isn't already in the metrics dict — the LLM system prompt states this
explicitly, and the template narrator can only ever reference the dict's
own keys because it's built from an f-string over that dict.
"""
from __future__ import annotations
import json
import os
from abc import ABC, abstractmethod
from typing import Any

MODE_STYLE = {
    "analyst": (
        "Write like a financial analyst briefing another analyst: precise, "
        "uses correct terminology, cites exact figures, flags data caveats. "
        "2-4 sentences."
    ),
    "decision_maker": (
        "Write like you're briefing a busy executive: lead with the "
        "bottom line, plain language, no jargon, action-oriented. "
        "2-3 short sentences."
    ),
    "consultant": (
        "Write like a consultant advising a client: contextualize the "
        "numbers, note what's driving them, and suggest what to watch next. "
        "3-5 sentences, advisory tone."
    ),
}

SYSTEM_PROMPT = """You are Finsight Copilot, a narration layer over a deterministic financial \
analysis engine. You will be given:
1. The user's question.
2. A JSON object of metrics that a separate, already-verified calculation engine computed.
3. A style instruction for how to write the answer.

STRICT RULES:
- You may only reference numbers that appear in the provided JSON. Never invent, estimate, \
or recompute a figure that isn't there.
- If the JSON doesn't contain what's needed to answer the question, say so plainly instead \
of guessing.
- Do not perform arithmetic beyond simple restatement (e.g. you may say "a 5.8% net margin", \
you may not derive a new ratio not present in the JSON).
- Be concise and follow the requested style exactly.
"""


class Narrator(ABC):
    @abstractmethod
    def narrate(self, question: str, metrics: dict[str, Any], mode: str) -> str:
        ...


class LLMNarrator(Narrator):
    def __init__(self, model: str = "claude-sonnet-4-6", api_key: str | None = None):
        import anthropic
        self.client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))
        self.model = model

    def narrate(self, question: str, metrics: dict[str, Any], mode: str) -> str:
        style = MODE_STYLE.get(mode, MODE_STYLE["analyst"])
        user_content = (
            f"User question: {question}\n\n"
            f"Style instruction: {style}\n\n"
            f"Metrics JSON (the only numbers you may use):\n{json.dumps(metrics, indent=2, default=str)}"
        )
        response = self.client.messages.create(
            model=self.model,
            max_tokens=500,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_content}],
        )
        return "".join(block.text for block in response.content if block.type == "text")


class TemplateNarrator(Narrator):
    """Deterministic, offline narrator. No network calls. Used as the default
    fallback and in tests so CI never depends on an API key."""

    def narrate(self, question: str, metrics: dict[str, Any], mode: str) -> str:
        if "health_score" in metrics:
            hs = metrics["health_score"]
            lines = [f"Health score for {hs['period']}: {hs['composite_score']}/100 (grade {hs['grade']})."]
            if mode != "decision_maker":
                comp = hs["components"]
                lines.append(
                    "Breakdown — profitability {p}, liquidity {l}, leverage {lev}, cash flow {cf}.".format(
                        p=comp["profitability"]["score"], l=comp["liquidity"]["score"],
                        lev=comp["leverage"]["score"], cf=comp["cash_flow"]["score"],
                    )
                )
            return " ".join(lines)

        if "red_flags" in metrics:
            flags = metrics["red_flags"]
            if not flags:
                return f"No red flags detected as of {metrics['period']}."
            top = flags[0]
            summary = f"{len(flags)} red flag(s) detected as of {metrics['period']}. Most severe: {top['message']}"
            return summary

        if "scenario" in metrics:
            s = metrics["scenario"]
            return (
                f"{s['scenario'].title()} case for {s['projected_period']}: projected net income "
                f"{s['projected_net_income']:,.0f} on revenue {s['projected_revenue']:,.0f}, "
                f"health score {s['health_score']['composite_score']}/100."
            )

        if "scenarios" in metrics:
            s = metrics["scenarios"]
            parts = [f"{name}: net income {v['projected_net_income']:,.0f}" for name, v in s.items()]
            return "Scenario comparison — " + "; ".join(parts) + "."

        if "metrics" in metrics and "category" in metrics:
            cat = metrics["category"]
            vals = metrics["metrics"]
            formatted = ", ".join(f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in vals.items() if v is not None)
            return f"{cat.replace('_', ' ').title()} metrics for {metrics['period']}: {formatted}."

        if "top_kpis" in metrics:
            kpis = metrics["top_kpis"]
            hs = metrics.get("health_score", {})
            return (
                f"{metrics.get('company_name', 'The company')} — {metrics['period']}: "
                f"health score {hs.get('composite_score', 'n/a')}/100, "
                f"net margin {kpis.get('net_margin'):.1%}, current ratio {kpis.get('current_ratio'):.2f}."
            )

        return "I don't have the metrics needed to answer that question."


def get_default_narrator() -> Narrator:
    """Returns an LLMNarrator if an API key is configured, else the offline TemplateNarrator."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return LLMNarrator()
    return TemplateNarrator()
