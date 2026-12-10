"""Offline environment: the real agent graph with no model and no network.

Places come from evals/places.json; sights, weather and search results are generated, so every
run gives the same plan. This is what CI scores on every pull request.
"""
from __future__ import annotations

import contextlib
import json
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from tripmate.state import Place

PLACES = {k: v for k, v in json.loads((Path(__file__).with_name("places.json")).read_text()).items()
          if not k.startswith("_")}
SIGHTS = ["Cathedral", "Old Town Square", "National Museum", "Royal Palace", "Botanical Garden", "Central Market",
          "Art Gallery", "Harbour Walk", "Castle", "City Park"]
NET_MODULES = ["tripmate.tools.geo", "tripmate.tools.flights", "tripmate.tools.landmarks", "tripmate.tools.weather",
               "tripmate.tools.search", "tripmate.tools.fx", "tripmate.tools.photos"]


def fake_geocode(name: str):
    from tripmate.tools.geo import ALIASES
    key = ALIASES.get(name.strip().lower(), name).split(",")[0].strip().lower()
    row = PLACES.get(key)
    # Every offline place is a real city; give it a population so it counts as a known town.
    return Place(name=row[0], country=row[1], latitude=row[2], longitude=row[3], iata=row[4],
                 population=row[5] if len(row) > 5 else 200_000) if row else None


def _city_at(lat: float, lon: float) -> str:
    return min(PLACES.values(), key=lambda r: (r[2] - lat) ** 2 + (r[3] - lon) ** 2)[0]


def fake_sights(lat: float, lon: float):
    city = _city_at(lat, lon)
    return [{"name": f"{city} {s}", "description": s.lower(), "url": "https://example.org",
             "lat": lat + 0.004 * i, "lon": lon - 0.003 * i} for i, s in enumerate(SIGHTS)]


def fake_weather(latitude, longitude, start_date, end_date):
    start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    days = []
    for i in range((end - start).days + 1):
        wet = i % 3 == 2  # every third day is rainy
        days.append({"date": (start + timedelta(days=i)).isoformat(), "condition": "Rain" if wet else "Partly cloudy",
                     "code": 63 if wet else 2, "temp_max_c": 18.0, "temp_min_c": 9.0,
                     "precip_mm": 6.0 if wet else 0.0, "precip_prob": None})
    return {"available": True, "kind": "seasonal", "source": "offline", "days": days, "alerts": [],
            "summary": "Offline weather: mild, rain every third day."}


def fake_call_tool(name, **kw):
    if name == "weather_forecast":
        return fake_weather(**kw), "direct"
    from tripmate.tools.flights import search_flights
    return search_flights(**kw), "direct"


@contextlib.contextmanager
def offline():
    """Patch the model and every network call for the duration of the block."""
    import tripmate.agents as agents
    patches = [mock.patch(f"{m}.get_json", lambda *a, **k: None) for m in NET_MODULES] + [
        mock.patch.object(agents.llm, "get_llm", lambda: None),
        mock.patch.object(agents, "geocode", fake_geocode),
        mock.patch.object(agents, "wikipedia_sights", fake_sights),
        mock.patch.object(agents, "tavily_search", lambda q: []),
        mock.patch.object(agents, "call_tool", fake_call_tool),
        mock.patch("tripmate.tools.hotels.tavily_search", lambda q, **kw: []),
        mock.patch.object(agents, "landmark_points", lambda days, d, stops=(): []),
    ]
    with contextlib.ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        from tripmate.tools import fx
        fx._cache.update(at=0.0, ttl=0, data=None)
        yield
        fx._cache.update(at=0.0, ttl=0, data=None)
