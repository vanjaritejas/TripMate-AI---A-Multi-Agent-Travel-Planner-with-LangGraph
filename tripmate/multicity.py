"""Multi-city trips: which extra places are stops (own hotel and nights) and which are day trips,
how the nights are split, each stop's dates, and the travel between stops."""
from __future__ import annotations

import math
import re
from datetime import date, timedelta
from typing import Any, Callable, Optional

DAY_TRIP_KM = 120      # a city closer than this is a day trip from the base
REGION_DAY_TRIP_KM = 600  # a region or state (e.g. Arizona from Las Vegas) is a day trip unless it is this far
MAX_STOPS = 4
REGION_CODES = ("ADM", "PCL", "RGN", "ISL", "AREA", "CONT")
MAJOR_POPULATION = 100_000
MAJOR_CODES = ("PPLC", "PPLA")  # capitals and regional seats (PPLA, PPLA2...)


def is_major(place: dict[str, Any]) -> bool:
    return (place.get("population") or 0) >= MAJOR_POPULATION or (place.get("feature") or "").upper().startswith(MAJOR_CODES)


def _km(a: dict[str, Any], b: dict[str, Any]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a["latitude"], a["longitude"], b["latitude"], b["longitude"]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def is_region(place: dict[str, Any]) -> bool:
    return (place.get("feature") or "").upper().startswith(REGION_CODES)


def parse_stop_nights(text: str) -> dict[str, int]:
    """'3 nights in Tokyo and 2 in Kyoto' -> {'Tokyo': 3, 'Kyoto': 2}. Only returned for 2+ cities."""
    found: dict[str, int] = {}
    city = r"([A-Z][A-Za-z'-]+(?:\s+[A-Z][A-Za-z'-]+){0,2})"
    for m in re.finditer(r"\b(\d{1,2})\s*(?:nights?\s+)?in\s+" + city, text):
        if "night" in m.group(0) or found:  # "2 in Kyoto" only counts after a "N nights in X"
            found.setdefault(m.group(2), int(m.group(1)))
    for m in re.finditer(city + r"\s+for\s+(\d{1,2})\s*nights?\b", text):
        found.setdefault(m.group(1), int(m.group(2)))
    return found if len(found) >= 2 else {}


def classify(base: dict[str, Any], extras: list[tuple[str, Optional[dict[str, Any]]]]):
    """Split extra places into stops and day trips. extras: [(name, place or None)]."""
    stops, day_trips = [], []
    for name, place in extras:
        if place is None:
            day_trips.append(name)
            continue
        km = _km(base, place)
        if km > REGION_DAY_TRIP_KM or (km > DAY_TRIP_KM and not is_region(place)):
            stops.append(place)
        else:
            day_trips.append(name)
    return stops, day_trips


def split_nights(total: int, cities: list[str], stated: dict[str, int]) -> list[int]:
    """Nights per city: stated splits where they fit, the rest shared out evenly (at least 1 each)."""
    n = len(cities)
    stated_l = {k.lower(): v for k, v in (stated or {}).items()}
    fixed = [stated_l.get(c.lower()) for c in cities]
    known = sum(x for x in fixed if x)
    free = [i for i, x in enumerate(fixed) if not x]
    if any(fixed) and known <= total - len(free) and (free or known == total):
        out = [x or 0 for x in fixed]
        rest = total - known
        for j, i in enumerate(free):
            out[i] = rest // len(free) + (1 if j < rest % len(free) else 0)
        return out
    base, extra = divmod(total, n)
    return [base + (1 if i < extra else 0) for i in range(n)]


def build_stops(cities: list[dict[str, Any]], nights: list[int], start: str) -> list[dict[str, Any]]:
    """Each stop with its dates. The changeover day belongs to the city you arrive in."""
    day = date.fromisoformat(start)
    out = []
    for place, n in zip(cities, nights):
        end = day + timedelta(days=n)
        out.append({**place, "nights": n, "start_date": day.isoformat(), "end_date": end.isoformat()})
        day = end
    return out


def transfers(stops: list[dict[str, Any]], travelers: int) -> list[dict[str, Any]]:
    """Distance-based estimate of getting from one stop to the next."""
    from .tools.flights import estimate_round_trip
    out = []
    for a, b in zip(stops, stops[1:]):
        km = round(_km(a, b))
        if km <= 150:
            mode, hours, pp = "Train or bus", km / 70 + 0.5, max(10, km * 0.15)
        elif km <= 700:
            mode, hours, pp = "Train", km / 130 + 0.7, max(20, km * 0.13)
        else:
            mode, hours, pp = "Flight", km / 750 + 2.5, estimate_round_trip(km) * 0.55
        out.append({"from": a["name"], "to": b["name"], "date": b["start_date"], "km": km, "mode": mode,
                    "hours": round(hours, 1), "cost_per_person": round(pp), "cost_total": round(pp * travelers)})
    return out


def city_on(stops: list[dict[str, Any]], day_iso: str) -> Optional[str]:
    """Where you sleep on a given date: the last stop that has started by then."""
    city = None
    for s in stops:
        if s["start_date"] <= day_iso:
            city = s["name"]
    return city


def _as_dict(found: Any) -> Optional[dict[str, Any]]:
    return found.model_dump() if hasattr(found, "model_dump") else found


def _find_stop(name: str, base: dict[str, Any], geocode: Callable[[str], Any]) -> Optional[dict[str, Any]]:
    """A place to stay in, or None. The geocoder knows towns, not states or regions, so 'Arizona' comes back as a
    village in Honduras: a place counts if it is a known town in the base city's country, or a major place elsewhere."""
    country = base.get("country") or ""

    def ok(p: Optional[dict[str, Any]]) -> bool:
        # A hamlet with no population on record is more likely a name clash than the place meant.
        return bool(p) and (is_major(p) or (p.get("country") == country and bool(p.get("population"))))
    if country:
        same = _as_dict(geocode(f"{name}, {country}"))
        if ok(same) and same.get("country") == country:
            return same
    found = _as_dict(geocode(name))
    return found if ok(found) else None


def plan_stops(dest: dict[str, Any], constraints: dict[str, Any], previous: list[dict[str, Any]],
               geocode: Callable[[str], Any]) -> tuple[list[dict[str, Any]], list[str], Optional[str]]:
    """(stops, day trips, note). One-city trips return no stops."""
    known = {s["name"].lower(): s for s in previous or []}
    extras = []
    for name in constraints.get("extra_destinations") or []:
        place = known.get(name.lower())
        if place is None:
            place = _find_stop(name, dest, geocode)
        extras.append((name, place))
    stop_places, day_trips = classify(dest, extras)
    seen, cities = {dest["name"].lower()}, [dest]
    for p in stop_places:
        if p["name"].lower() not in seen:
            seen.add(p["name"].lower())
            cities.append({k: p.get(k) for k in ("name", "country", "latitude", "longitude", "timezone", "iata",
                                                 "feature")})
    if len(cities) < 2:
        return [], day_trips, None
    total = constraints["nights"]
    dropped = []
    if len(cities) > min(MAX_STOPS, total):  # at least one night per city
        keep = min(MAX_STOPS, total)
        dropped = [c["name"] for c in cities[keep:]]
        cities = cities[:keep]
        if len(cities) < 2:
            return [], day_trips + dropped, None
    nights = split_nights(total, [c["name"] for c in cities], constraints.get("stop_nights") or {})
    stops = build_stops(cities, nights, constraints["start_date"])
    note = (f"Staying in {len(stops)} cities: " + ", ".join(f"{s['name']} {s['nights']} night{'s' if s['nights'] != 1 else ''}"
                                                       for s in stops) + "."
            + (f" Not enough nights for {', '.join(dropped)}." if dropped else ""))
    return stops, day_trips, note
