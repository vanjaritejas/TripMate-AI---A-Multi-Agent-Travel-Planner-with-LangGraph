"""Web research: Tavily when a key is set, otherwise Wikipedia's free geosearch for sights."""
from __future__ import annotations

import logging
import re
from typing import Any

from ..config import settings
from .http import get_json

log = logging.getLogger(__name__)


def tavily_search(query: str, max_results: int = 6) -> list[dict[str, Any]]:
    if not settings.tavily_api_key:
        return []
    try:
        from tavily import TavilyClient

        res = TavilyClient(api_key=settings.tavily_api_key).search(query, max_results=max_results, search_depth="basic")
        return [
            {"title": r.get("title", ""), "url": r.get("url", ""), "content": (r.get("content") or "")[:700]}
            for r in res.get("results", [])
        ]
    except Exception as exc:
        log.warning("Tavily search failed: %s", exc)
        return []


SIGHT_WORDS = re.compile(
    r"museum|cathedral|church|basilica|temple|shrine|mosque|palace|castle|fort|park|garden|square|"
    r"plaza|monument|memorial|tower|bridge|market|gallery|opera|theatre|theater|zoo|aquarium|"
    r"beach|harbou?r|lake|viewpoint|old town|ruins|abbey|library|landmark|statue|stadium|district",
    re.I,
)


def wikipedia_sights(latitude: float, longitude: float, limit: int = 18) -> list[dict[str, Any]]:
    geo = get_json(
        "https://en.wikipedia.org/w/api.php",
        {"action": "query", "list": "geosearch", "gscoord": f"{latitude}|{longitude}", "gsradius": 10000,
         "gslimit": 80, "format": "json"},
    )
    pages = ((geo or {}).get("query") or {}).get("geosearch") or []
    if not pages:
        return []
    ids = "|".join(str(p["pageid"]) for p in pages[:50])
    info = get_json(
        "https://en.wikipedia.org/w/api.php",
        {"action": "query", "pageids": ids, "prop": "description|info", "inprop": "url", "format": "json"},
    )
    by_id = ((info or {}).get("query") or {}).get("pages") or {}
    sights = []
    for p in pages[:50]:
        meta = by_id.get(str(p["pageid"]), {})
        desc = meta.get("description", "")
        if SIGHT_WORDS.search(p["title"]) or SIGHT_WORDS.search(desc):
            sights.append({
                "name": p["title"], "description": desc, "url": meta.get("fullurl", ""),
                "distance_m": p.get("dist"), "lat": p.get("lat"), "lon": p.get("lon"),
            })
        if len(sights) >= limit:
            break
    return sights
