"""Optional LLM judge: rates a finished plan 1–5 on a short rubric.

Runs only when a model is configured where the suite runs (GROQ_API_KEY or ANTHROPIC_API_KEY).
"""
from __future__ import annotations

import json
from typing import Any, Optional

from pydantic import BaseModel, Field

from tripmate import llm

RUBRIC = ("relevance", "feasibility", "specificity", "constraints")


class JudgeScores(BaseModel):
    relevance: int = Field(ge=1, le=5, description="Does the plan answer what the traveller asked for?")
    feasibility: int = Field(ge=1, le=5, description="Realistic travel times, opening hours, sensible daily load?")
    specificity: int = Field(ge=1, le=5, description="Real, named places rather than generic filler?")
    constraints: int = Field(ge=1, le=5, description="Respects dates, pace, interests, travellers and budget?")
    notes: str = Field("", description="One sentence on the biggest weakness")


def judge_plan(query: str, state: dict[str, Any]) -> Optional[dict[str, Any]]:
    if llm.get_llm() is None:
        return None
    it = state.get("itinerary") or {}
    scores = llm.structured(
        JudgeScores,
        "You are a strict travel-plan reviewer. Score the plan from 1 (poor) to 5 (excellent) on each criterion. "
        "Use 3 for acceptable. Judge only what is written.",
        json.dumps({
            "request": query,
            "constraints": state.get("constraints"),
            "budget": {k: (state.get("budget") or {}).get(k) for k in ("total_usd", "budget_usd", "status")},
            "days": [{k: d.get(k) for k in ("day", "date", "title", "morning", "afternoon", "evening")}
                     for d in it.get("days") or []],
        }, default=str),
    )
    if scores is None:
        return None
    out = scores.model_dump()
    out["average"] = round(sum(out[k] for k in RUBRIC) / len(RUBRIC), 2)
    return out
