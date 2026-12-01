"""Custom local Weather MCP server (Part 2). Run: python -m tripmate.mcp_servers.weather_server"""
from mcp.server.fastmcp import FastMCP

from tripmate.tools.weather import get_weather

mcp = FastMCP("tripmate-weather")


@mcp.tool()
def weather_forecast(latitude: float, longitude: float, start_date: str, end_date: str) -> dict:
    """Daily weather (forecast, or same dates last year when beyond 16 days) with travel alerts.

    Dates are YYYY-MM-DD.
    """
    return get_weather(latitude, longitude, start_date, end_date)


if __name__ == "__main__":
    mcp.run()
