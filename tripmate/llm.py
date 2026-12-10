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

        extra = {"reasoning_effort": "low"} if "gpt-oss" in name else {}  # much faster, quality is fine for planning
        return ChatGroq(model=name, api_key=settings.groq_api_key, temperature=0.3,
                        max_tokens=MAX_OUTPUT_TOKENS, max_retries=3, timeout=60, **extra)
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(model=name, api_key=settings.anthropic_api_key, base_url="https://api.anthropic.com",
                             temperature=0.3, max_tokens=MAX_OUTPUT_TOKENS, max_retries=3, timeout=60)
    return None


# Groq retires models over time, so the configured names are checked against the
# models the key can actually use. Preference order when choosing automatically:
PREFERRED = ("gpt-oss-120b", "llama-4-maverick", "kimi-k2", "llama-3.3-70b", "qwen3-32b", "llama-4-scout",
             "gpt-oss-20b", "llama")
LIGHT = ("8b-instant", "gpt-oss-20b", "llama-4-scout", "instant", "8b", "20b", "mini")
NOT_CHAT = ("whisper", "tts", "playai", "guard", "distil", "compound", "orpheus", "allam")


def _pick(available: list[str], wanted: str, prefs: tuple[str, ...], exclude: str = "") -> str:
    if wanted in available:
        return wanted
    for key in prefs:
        for name in available:
            if key in name and name != exclude:
                return name
    return next((n for n in available if n != exclude), "")


@lru_cache(maxsize=1)
def _groq_available() -> tuple[str, ...]:
    """Chat models this Groq key can use (empty tuple if the list can't be fetched)."""
    import httpx

    try:
        r = httpx.get("https://api.groq.com/openai/v1/models", timeout=15,
                      headers={"Authorization": f"Bearer {settings.groq_api_key}"})
        r.raise_for_status()
        models = [m["id"] for m in r.json().get("data", [])
                  if m.get("active", True) and not any(x in m["id"].lower() for x in NOT_CHAT)]
        log.info("Groq models available to this key: %s", ", ".join(sorted(models)))
        return tuple(sorted(models))
    except Exception as exc:
        log.warning("Could not list Groq models: %s", _short(exc))
        return ()


@lru_cache(maxsize=1)
def _groq_names() -> tuple[str, ...]:
    available = list(_groq_available())
    if not available:  # listing failed: trust the configuration
        names = [settings.groq_model, settings.groq_fallback_model]
    else:
        main = _pick(available, settings.groq_model, PREFERRED)
        light = _pick(available, settings.groq_fallback_model, LIGHT, exclude=main)
        names = [main, light]
        if main != settings.groq_model:
            log.warning("GROQ_MODEL %s is not available to this key; using %s", settings.groq_model, main)
    return tuple(dict.fromkeys(n for n in names if n))


def _model_names() -> list[str]:
    provider = settings.active_llm
    if provider == "groq":
        return list(_groq_names())
    if provider == "anthropic":
        return [settings.anthropic_model]
    return []


def get_llm():
    names = _model_names()
    return _model(names[0]) if names else None


def llm_label() -> str:
    provider = settings.active_llm
    if provider == "groq":
        names = _model_names()
        return f"Groq · {names[0]}" if names else "Groq · no model available"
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


def _sized(name: str, max_tokens: Optional[int]):
    """The model with a smaller output allowance. Groq counts max_tokens against tokens-per-minute,
    so short extraction calls reserve less and hit rate-limit waits less often."""
    model = _model(name)
    return model.model_copy(update={"max_tokens": max_tokens}) if max_tokens and model is not None else model


def structured(schema: type[T], system: str, user: str, max_tokens: Optional[int] = None) -> Optional[T]:
    names = _model_names()
    if not names:
        return None
    messages = [("system", system), ("human", user)]
    try:
        result = _sized(names[0], max_tokens).with_structured_output(schema).invoke(messages)
        if result is not None:
            return result
    except Exception as exc:  # tool-call validation, rate limit, network
        log.warning("Structured call for %s failed on %s: %s", schema.__name__, names[0], _short(exc))

    json_system = (system + "\n\nRespond with ONLY one JSON object (no prose, no code fences) that matches "
                   "this JSON Schema:\n" + json.dumps(schema.model_json_schema()))
    for name in names:
        llm = _sized(name, max_tokens)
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
