"""Coordinates for the places a plan names, so famous landmarks get map pins.

The planner writes place names in **bold**. All of them are looked up in one Wikipedia request (plain name,
"Name, City" and "Name (City)"); a name gets a pin only if one of those pages has coordinates close to the
destination. Restaurants and other places without a Wikipedia page simply get no pin.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
import re
from functools import lru_cache
from typing import Any, Optional

from .http import get_json

API = "https://en.wikipedia.org/w/api.php"
BOLD = re.compile(r"\*\*([^*\n]{3,60}?)\*\*")
MAX_KM = 120          # day trips can be this far from the city centre
MAX_NAMES = 32        # plans also bold restaurants, so allow plenty of names
BATCH = 50            # Wikipedia's titles-per-request limit
SKIP = re.compile(r"^(day|morning|afternoon|evening|tip|note|lunch|dinner|breakfast|brunch|optional)\b", re.I)


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2, dl, dp = map(math.radians, (lat1, lat2, lon2 - lon1, lat2 - lat1))
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def named_places(days: list[dict[str, Any]]) -> list[tuple[str, int]]:
    """(name, first day it appears) for every **bold** name in the plan, in order."""
    seen: dict[str, int] = {}
    for d in days:
        text = " ".join(str(d.get(k) or "") for k in ("title", "morning", "afternoon", "evening", "tip"))
        for raw in BOLD.findall(text):
            name = re.sub(r"\s+", " ", raw).strip(" .,:;!-–—")
            if len(name) < 3 or SKIP.match(name) or re.fullmatch(r"[\d\s:.$€£%-]+", name):
                continue
            if name.lower() not in {k.lower() for k in seen}:
                seen[name] = d.get("day")
    return list(seen.items())[:MAX_NAMES]


def variants(name: str, city: str) -> list[str]:
    return [name] + ([f"{name}, {city}", f"{name} ({city})"] if city and city.lower() not in name.lower() else [])


def resolve(responses: list[Optional[dict[str, Any]]]) -> dict[str, Any]:
    """Wikipedia responses -> pages with coordinates, plus a function that follows normalisation and redirects."""
    step: dict[str, str] = {}
    pages = {}
    for data in responses:
        q = (data or {}).get("query") or {}
        step.update({x["from"]: x["to"] for x in (q.get("normalized") or []) + (q.get("redirects") or [])})
        for p in (q.get("pages") or {}).values():
            coords = (p.get("coordinates") or [None])[0]
            if coords and "missing" not in p:
                pages[p["title"]] = {"title": p["title"], "lat": coords["lat"], "lon": coords["lon"],
                                     "description": p.get("description", ""), "url": p.get("fullurl", "")}

    def follow(title: str) -> str:
        for _ in range(3):
            title = step.get(title, title)
        return title

    return {"__lookup__": pages, "__follow__": follow}


def pick(name: str, city: str, center: tuple[float, float], found: dict[str, Any]) -> Optional[dict[str, Any]]:
    """The nearest matching page within MAX_KM of the destination, if any."""
    pages, follow = found["__lookup__"], found["__follow__"]
    best = None
    for title in variants(name, city):
        page = pages.get(follow(title))
        if not page:
            continue
        km = _km(center[0], center[1], page["lat"], page["lon"])
        if km <= MAX_KM and (best is None or km < best[0]):
            best = (km, page)
    return best[1] if best else None


@lru_cache(maxsize=256)
def _lookup(titles: tuple[str, ...]) -> Optional[dict[str, Any]]:
    return get_json(API, {"action": "query", "titles": "|".join(titles), "prop": "coordinates|description|info",
                          "inprop": "url", "colimit": "max", "redirects": 1, "format": "json"})


def landmark_points(days: list[dict[str, Any]], destination: dict[str, Any],
                    stops: tuple = ()) -> list[dict[str, Any]]:
    """Map points for the bold places in the plan: {name, lat, lon, url, description, day}.
    stops: ((city, lat, lon), ...) for multi-city trips; each place is looked up near its day's city."""
    if destination.get("latitude") is None:
        return []
    names = named_places(days)
    if not names:
        return []
    city = destination.get("name", "")
    centres = {s[0]: (s[1], s[2]) for s in stops}
    day_city = {d.get("day"): d.get("city") for d in days if d.get("city") in centres}

    def near(day):  # (city name, centre) for a day
        c = day_city.get(day)
        return (c, centres[c]) if c else (city, (destination["latitude"], destination["longitude"]))
    titles = list(dict.fromkeys(t for n, day in names for t in variants(n, near(day)[0])))
    batches = [tuple(titles[i:i + BATCH]) for i in range(0, len(titles), BATCH)]
    with ThreadPoolExecutor(max_workers=len(batches)) as pool:  # at most 2 requests, at the same time
        found = resolve(list(pool.map(_lookup, batches)))
    points, used = [], set()
    for name, day in names:
        page = pick(name, *near(day), found)
        if page and page["title"] not in used:
            used.add(page["title"])
            points.append({"name": name, "title": page["title"], "lat": page["lat"], "lon": page["lon"],
                           "url": page["url"], "description": page["description"], "day": day})
    return points
