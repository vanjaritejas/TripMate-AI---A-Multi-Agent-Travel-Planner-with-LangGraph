"""The LLM helper falls back from tool calling to JSON mode to a lighter model."""
from types import SimpleNamespace

from pydantic import BaseModel

from tripmate import llm


class Answer(BaseModel):
    city: str
    days: int


class FakeModel:
    def __init__(self, name, replies):
        self.name, self.replies, self.calls = name, list(replies), []

    def with_structured_output(self, schema):
        def invoke(_):
            raise ValueError("tool_use_failed")
        return SimpleNamespace(invoke=invoke)

    def bind(self, **_):
        return self

    def invoke(self, messages):
        self.calls.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(content=reply)


def use(monkeypatch, models):
    monkeypatch.setattr(llm, "_model_names", lambda: [m.name for m in models])
    monkeypatch.setattr(llm, "_model", lambda name: next(m for m in models if m.name == name))


def test_json_mode_after_tool_call_failure(monkeypatch):
    main = FakeModel("big", ['```json\n{"city": "Lisbon", "days": 4}\n```'])
    use(monkeypatch, [main])
    assert llm.structured(Answer, "sys", "user") == Answer(city="Lisbon", days=4)
    assert "JSON Schema" in main.calls[0][0][1]


def test_lighter_model_after_main_fails(monkeypatch):
    main = FakeModel("big", [RuntimeError("413 request too large")])
    light = FakeModel("small", ['Sure: {"city": "Rome", "days": 3}'])
    use(monkeypatch, [main, light])
    assert llm.structured(Answer, "sys", "user").city == "Rome"
    assert llm_text_falls_back(monkeypatch)


def llm_text_falls_back(monkeypatch):
    main = FakeModel("big", [RuntimeError("429 rate limit")])
    light = FakeModel("small", ["# Plan"])
    use(monkeypatch, [main, light])
    return llm.text("sys", "user") == "# Plan"


def test_all_fail_returns_none(monkeypatch):
    use(monkeypatch, [FakeModel("big", [RuntimeError("down")])])
    assert llm.structured(Answer, "sys", "user") is None


def _names_with(monkeypatch, available, main="llama-3.3-70b-versatile", light="llama-3.1-8b-instant"):
    import dataclasses
    monkeypatch.setattr(llm, "settings", dataclasses.replace(llm.settings, groq_model=main, groq_fallback_model=light))
    monkeypatch.setattr(llm, "_groq_available", lambda: tuple(available))
    llm._groq_names.cache_clear()
    try:
        return llm._groq_names()
    finally:
        llm._groq_names.cache_clear()


def test_configured_models_kept_when_available(monkeypatch):
    names = _names_with(monkeypatch, ["llama-3.1-8b-instant", "llama-3.3-70b-versatile", "openai/gpt-oss-120b"])
    assert names == ("llama-3.3-70b-versatile", "llama-3.1-8b-instant")


def test_retired_models_replaced(monkeypatch):
    names = _names_with(monkeypatch, ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3-32b"])
    assert names == ("openai/gpt-oss-120b", "openai/gpt-oss-20b")


def test_unknown_catalog_uses_any_model(monkeypatch):
    names = _names_with(monkeypatch, ["future-model-x"])
    assert names == ("future-model-x",)


def test_listing_failure_trusts_config(monkeypatch):
    assert _names_with(monkeypatch, []) == ("llama-3.3-70b-versatile", "llama-3.1-8b-instant")
