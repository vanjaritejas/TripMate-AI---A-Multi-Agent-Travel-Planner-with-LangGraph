"""LLM access with graceful degradation.

Every agent asks this module for output. When no provider key is configured, or a
call fails, the helpers return ``None`` and the agent uses its rule-based fallback,
so the whole workflow still runs end to end (\"demo mode\").
"""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Optional, TypeVar

from pydantic import BaseModel

from .config import settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


@lru_cache(maxsize=1)
def get_llm():
    provider = settings.active_llm
    if provider == "groq":
        from langchain_groq import ChatGroq

        return ChatGroq(model=settings.groq_model, api_key=settings.groq_api_key, temperature=0.3, max_retries=2)
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=settings.anthropic_model,
            api_key=settings.anthropic_api_key,
            base_url="https://api.anthropic.com",
            temperature=0.3,
            max_tokens=4096,
            max_retries=2,
        )
    return None


def llm_label() -> str:
    provider = settings.active_llm
    if provider == "groq":
        return f"Groq · {settings.groq_model}"
    if provider == "anthropic":
        return f"Anthropic · {settings.anthropic_model}"
    return "Rule-based (no LLM key)"


def structured(schema: type[T], system: str, user: str) -> Optional[T]:
    llm = get_llm()
    if llm is None:
        return None
    try:
        return llm.with_structured_output(schema).invoke([("system", system), ("human", user)])
    except Exception as exc:  # network, rate limit, schema mismatch
        log.warning("Structured LLM call for %s failed: %s", schema.__name__, exc)
        return None


def text(system: str, user: str) -> Optional[str]:
    llm = get_llm()
    if llm is None:
        return None
    try:
        out = llm.invoke([("system", system), ("human", user)])
        content = out.content
        if isinstance(content, list):
            content = "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
        return content.strip() or None
    except Exception as exc:
        log.warning("Text LLM call failed: %s", exc)
        return None
