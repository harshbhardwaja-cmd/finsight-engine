"""
Question Understanding stage. Deliberately NOT an LLM call — routing which
numbers to pull is itself a piece of "calculation" logic (it determines what
data reaches the model), so it stays deterministic and testable like the
rest of engine/*. Keyword/pattern based; easy to extend.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field


INTENTS = [
    "health_score", "red_flags", "profitability", "liquidity", "leverage",
    "working_capital", "cash_flow", "scenario_bear", "scenario_bull",
    "scenario_base", "scenario_all", "overview",
]

_PATTERNS: dict[str, list[str]] = {
    "health_score": [r"\bhealth score\b", r"\boverall health\b", r"\bhow (healthy|strong) is\b", r"\bgrade\b"],
    "red_flags": [r"\bred flags?\b", r"\bwarning signs?\b", r"\brisks?\b", r"\bconcerns?\b", r"\bproblems?\b"],
    "profitability": [r"\bprofit(ability)?\b", r"\bmargins?\b", r"\bROE\b", r"\bROA\b", r"\bearnings\b"],
    "liquidity": [r"\bliquidity\b", r"\bcurrent ratio\b", r"\bquick ratio\b", r"\bcan (it|they|the company) pay\b"],
    "leverage": [r"\bleverage\b", r"\bdebt\b", r"\binterest coverage\b", r"\bsolvency\b"],
    "working_capital": [r"\bworking capital\b", r"\bcash conversion cycle\b", r"\bDSO\b", r"\bDIO\b", r"\bDPO\b",
                         r"\breceivables\b", r"\binventory\b turnover"],
    "cash_flow": [r"\bcash flow\b", r"\bfree cash flow\b", r"\bFCF\b", r"\bcapex\b"],
    "scenario_bear": [r"\bbear\b", r"\bworst case\b", r"\bdownside\b", r"\brecession\b", r"\bstress test\b"],
    "scenario_bull": [r"\bbull\b", r"\bbest case\b", r"\bupside\b", r"\boptimistic\b"],
    "scenario_base": [r"\bbase case\b", r"\bmost likely\b", r"\bexpected\b scenario"],
    "scenario_all": [r"\bscenarios?\b", r"\bwhat[- ]if\b", r"\bprojections?\b", r"\bforecast\b"],
    "overview": [r"\boverview\b", r"\bsummary\b", r"\bhow (is|are) (things|we|the company) doing\b",
                 r"\btell me about\b", r"\bstate of the (business|company)\b"],
}

VALID_MODES = {"analyst", "decision_maker", "consultant"}


@dataclass
class QuestionUnderstanding:
    raw_question: str
    intent: str
    mode: str = "analyst"
    matched_patterns: list[str] = field(default_factory=list)


def classify_question(question: str, mode: str = "analyst") -> QuestionUnderstanding:
    if mode not in VALID_MODES:
        raise ValueError(f"mode must be one of {VALID_MODES}, got {mode!r}")

    q = question.lower()
    matches: list[tuple[str, str]] = []
    for intent, patterns in _PATTERNS.items():
        for pat in patterns:
            if re.search(pat, q):
                matches.append((intent, pat))

    if not matches:
        return QuestionUnderstanding(raw_question=question, intent="overview", mode=mode)

    # Priority: scenarios > red flags > specific ratio categories > health score > overview
    priority = ["scenario_bear", "scenario_bull", "scenario_base", "scenario_all",
                "red_flags", "working_capital", "cash_flow", "leverage",
                "liquidity", "profitability", "health_score", "overview"]
    matched_intents = {m[0] for m in matches}
    chosen = next((i for i in priority if i in matched_intents), matches[0][0])

    return QuestionUnderstanding(
        raw_question=question, intent=chosen, mode=mode,
        matched_patterns=[p for i, p in matches if i == chosen],
    )
