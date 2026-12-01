"""LLM access with graceful degradation.

Every agent asks this module for output. Calls are tried in order:

1. the main model with native structured output (tool calling),
2. the main model in plain JSON mode, validated with Pydantic,
3. a lighter fallback model in JSON mode (Groq only; helps with free-tier
   rate and size limits).

If everything fails, or no provider key is configured, the helpers return ``None``
and the agent uses its rule-based fallback, so the workflow still runs end to end.
"""
from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from typing import Optional, TypeVar

from pydantic import BaseModel

from .config import settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)
MAX_OUTPUT_TOKENS = 2048  # Groq counts this against tokens-per-minute limits


@lru_cache(maxsize=4)
def _model(name: str):
    provider = settings.active_llm
    if provider == "groq":
        from langchain_groq import ChatGroq

        return ChatGroq(model=name, api_key=settings.groq_api_key, temperature=0.3,
                        max_tokens=MAX_OUTPUT_TOKENS, max_retries=3, timeout=60)
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(model=name, api_key=settings.anthropic_api_key, base_url="https://api.anthropic.com",
                             temperature=0.3, max_tokens=MAX_OUTPUT_TOKENS, max_retries=3, timeout=60)
    return None


def _model_names() -> list[str]:
    provider = settings.active_llm
    if provider == "groq":
        names = [settings.groq_model]
        if settings.groq_fallback_model and settings.groq_fallback_model != settings.groq_model:
            names.append(settings.groq_fallback_model)
        return names
    if provider == "anthropic":
        return [settings.anthropic_model]
    return []


def get_llm():
    names = _model_names()
    return _model(names[0]) if names else None


def llm_label() -> str:
    provider = settings.active_llm
    if provider == "groq":
        return f"Groq · {settings.groq_model}"
    if provider == "anthropic":
        return f"Anthropic · {settings.anthropic_model}"
    return "Rule-based (no LLM key)"


def _content(msg) -> str:
    content = msg.content
    if isinstance(content, list):
        content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return (content or "").strip()


def _extract_json(text: str) -> str:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in response")
    return text[start:end + 1]


def _short(exc: Exception) -> str:
    return f"{exc.__class__.__name__}: {str(exc)[:300]}"


def structured(schema: type[T], system: str, user: str) -> Optional[T]:
    names = _model_names()
    if not names:
        return None
    messages = [("system", system), ("human", user)]
    try:
        result = _model(names[0]).with_structured_output(schema).invoke(messages)
        if result is not None:
            return result
    except Exception as exc:  # tool-call validation, rate limit, network
        log.warning("Structured call for %s failed on %s: %s", schema.__name__, names[0], _short(exc))

    json_system = (system + "\n\nRespond with ONLY one JSON object (no prose, no code fences) that matches "
                   "this JSON Schema:\n" + json.dumps(schema.model_json_schema()))
    for name in names:
        llm = _model(name)
        if settings.active_llm == "groq":
            llm = llm.bind(response_format={"type": "json_object"})
        try:
            out = llm.invoke([("system", json_system), ("human", user)])
            return schema.model_validate_json(_extract_json(_content(out)))
        except Exception as exc:
            log.warning("JSON-mode call for %s failed on %s: %s", schema.__name__, name, _short(exc))
    return None


def text(system: str, user: str) -> Optional[str]:
    for name in _model_names():
        try:
            out = _content(_model(name).invoke([("system", system), ("human", user)]))
            if out:
                return out
        except Exception as exc:
            log.warning("Text call failed on %s: %s", name, _short(exc))
    return None
