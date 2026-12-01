"""Runtime settings loaded from environment variables (and a local .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


@dataclass(frozen=True)
class Settings:
    groq_api_key: str = field(default_factory=lambda: _env("GROQ_API_KEY"))
    groq_model: str = field(default_factory=lambda: _env("GROQ_MODEL", "llama-3.3-70b-versatile"))
    # Lighter model tried when the main one fails (rate/size limits on the free tier).
    groq_fallback_model: str = field(default_factory=lambda: _env("GROQ_FALLBACK_MODEL", "llama-3.1-8b-instant"))
    anthropic_api_key: str = field(default_factory=lambda: _env("ANTHROPIC_API_KEY"))
    anthropic_model: str = field(default_factory=lambda: _env("ANTHROPIC_MODEL", "claude-sonnet-5-5"))
    # "groq", "anthropic" or "" (auto: first provider with a key)
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER").lower())
    tavily_api_key: str = field(default_factory=lambda: _env("TAVILY_API_KEY"))
    aviationstack_api_key: str = field(default_factory=lambda: _env("AVIATIONSTACK_API_KEY"))
    # postgres://... for PostgreSQL; empty means a local SQLite file.
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL"))
    sqlite_path: str = field(default_factory=lambda: _env("SQLITE_PATH", str(ROOT / "data" / "tripmate.db")))
    # Route weather and flight tools through the local MCP servers (Part 2).
    use_mcp: bool = field(default_factory=lambda: _env("USE_MCP", "0") in {"1", "true", "yes"})
    max_revisions: int = field(default_factory=lambda: int(_env("MAX_REVISIONS", "5")))
    http_timeout: float = field(default_factory=lambda: float(_env("HTTP_TIMEOUT", "15")))

    @property
    def active_llm(self) -> str:
        if self.llm_provider == "groq" and self.groq_api_key:
            return "groq"
        if self.llm_provider == "anthropic" and self.anthropic_api_key:
            return "anthropic"
        if not self.llm_provider:
            if self.groq_api_key:
                return "groq"
            if self.anthropic_api_key:
                return "anthropic"
        return ""


settings = Settings()

USER_AGENT = "TripMate-AI/0.1 (travel planner demo)"
