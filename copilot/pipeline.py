"""
Full Copilot pipeline:
  Question -> Question Understanding -> Python Engine -> Relevant Metrics -> LLM -> Explanation
"""
from __future__ import annotations
from typing import Any

from .question_understanding import classify_question
from .metrics_gatherer import gather_metrics, gather_brief_metrics
from .narrator import Narrator, get_default_narrator
from .brief import BriefGenerator, get_default_brief_generator


def answer_question(dataset: dict[str, Any], question: str, mode: str = "analyst",
                     narrator: Narrator | None = None) -> dict[str, Any]:
    """
    Returns:
      {
        "question": str,
        "intent": str,
        "mode": str,
        "metrics_used": dict,   # exactly what was handed to the narrator — full transparency
        "answer": str,
      }
    """
    understanding = classify_question(question, mode=mode)
    metrics = gather_metrics(dataset, understanding.intent)
    active_narrator = narrator or get_default_narrator()
    answer = active_narrator.narrate(question, metrics, mode)

    return {
        "question": question,
        "intent": understanding.intent,
        "mode": mode,
        "metrics_used": metrics,
        "answer": answer,
    }


def generate_management_brief(dataset: dict[str, Any],
                                generator: BriefGenerator | None = None) -> dict[str, Any]:
    """
    "Consultant Mode" one-click output. Returns:
      {
        "company_name": str,
        "period": str,
        "metrics_used": dict,   # full transparency — exactly what the generator saw
        "brief": {
          "executive_summary": str,
          "key_findings": [str, ...],
          "risks": [str, ...],
          "recommended_actions": [str, ...],
          "scenario_summary": str,
        }
      }
    """
    metrics = gather_brief_metrics(dataset)
    active_generator = generator or get_default_brief_generator()
    brief = active_generator.generate(metrics)

    return {
        "company_name": metrics.get("company_name"),
        "period": metrics["current_period"],
        "metrics_used": metrics,
        "brief": brief,
    }
