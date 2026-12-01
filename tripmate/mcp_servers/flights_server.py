"""Local AviationStack MCP server (Part 2). Run: python -m tripmate.mcp_servers.flights_server"""
from mcp.server.fastmcp import FastMCP

from tripmate.tools.flights import search_flights

mcp = FastMCP("tripmate-flights")


@mcp.tool()
def flight_search(origin: dict, destination: dict, depart_date: str, return_date: str, travelers: int = 1) -> dict:
    """Round-trip flight options between two places.

    origin/destination: {name, latitude, longitude, iata}. Dates are YYYY-MM-DD.
    Uses AviationStack schedules when configured; fares are labelled estimates.
    """
    return search_flights(origin, destination, depart_date, return_date, travelers)


if __name__ == "__main__":
    mcp.run()
