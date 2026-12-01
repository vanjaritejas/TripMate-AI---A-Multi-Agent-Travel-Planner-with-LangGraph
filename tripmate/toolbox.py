"""One entry point for agent tools: direct Python calls (Part 1) or MCP servers (Part 2).

Set USE_MCP=1 to route weather and flight calls through the local MCP servers over
stdio. If an MCP call fails the direct implementation is used, so the app keeps working.
Web search uses the Tavily API directly.
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
from typing import Any

from .config import ROOT, settings
from .tools.flights import search_flights
from .tools.weather import get_weather

log = logging.getLogger(__name__)

SERVERS = {
    "weather": {"command": sys.executable, "args": ["-m", "tripmate.mcp_servers.weather_server"],
                "transport": "stdio", "cwd": str(ROOT)},
    "flights": {"command": sys.executable, "args": ["-m", "tripmate.mcp_servers.flights_server"],
                "transport": "stdio", "cwd": str(ROOT)},
}
DIRECT = {"weather_forecast": get_weather, "flight_search": search_flights}
SERVER_FOR = {"weather_forecast": "weather", "flight_search": "flights"}


async def _call_mcp(tool_name: str, args: dict[str, Any]) -> Any:
    from langchain_mcp_adapters.client import MultiServerMCPClient

    server = SERVER_FOR[tool_name]
    client = MultiServerMCPClient({server: SERVERS[server]})
    tools = {t.name: t for t in await client.get_tools(server_name=server)}
    raw = await tools[tool_name].ainvoke(args)
    if isinstance(raw, list):  # content blocks
        raw = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in raw)
    return json.loads(raw) if isinstance(raw, str) else raw


def call_tool(tool_name: str, **args: Any) -> tuple[Any, str]:
    """Returns (result, transport) where transport is 'mcp' or 'direct'."""
    if settings.use_mcp:
        try:
            return asyncio.run(_call_mcp(tool_name, args)), "mcp"
        except Exception as exc:
            log.warning("MCP call %s failed, using direct tool: %s", tool_name, exc)
    return DIRECT[tool_name](**args), "direct"
