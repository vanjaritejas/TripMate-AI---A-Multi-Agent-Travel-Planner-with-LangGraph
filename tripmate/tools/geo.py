"""Geocoding (Open-Meteo, no key), airport codes and rough cost levels."""
from __future__ import annotations

import math
from typing import Optional

from ..state import Place
from .http import get_json

# Main airport (or metro code) for common cities. Used to query flight APIs.
CITY_IATA = {
    "new york": "JFK", "nyc": "JFK", "boston": "BOS", "chicago": "ORD", "los angeles": "LAX",
    "san francisco": "SFO", "seattle": "SEA", "miami": "MIA", "washington": "IAD", "atlanta": "ATL",
    "dallas": "DFW", "houston": "IAH", "denver": "DEN", "las vegas": "LAS", "orlando": "MCO",
    "philadelphia": "PHL", "phoenix": "PHX", "san diego": "SAN", "austin": "AUS", "honolulu": "HNL",
    "toronto": "YYZ", "vancouver": "YVR", "montreal": "YUL", "mexico city": "MEX", "cancun": "CUN",
    "london": "LHR", "paris": "CDG", "rome": "FCO", "milan": "MXP", "venice": "VCE", "florence": "FLR",
    "madrid": "MAD", "barcelona": "BCN", "lisbon": "LIS", "porto": "OPO", "amsterdam": "AMS",
    "berlin": "BER", "munich": "MUC", "frankfurt": "FRA", "vienna": "VIE", "prague": "PRG",
    "budapest": "BUD", "zurich": "ZRH", "geneva": "GVA", "brussels": "BRU", "dublin": "DUB",
    "edinburgh": "EDI", "copenhagen": "CPH", "stockholm": "ARN", "oslo": "OSL", "helsinki": "HEL",
    "reykjavik": "KEF", "athens": "ATH", "istanbul": "IST", "dubai": "DXB", "abu dhabi": "AUH",
    "doha": "DOH", "cairo": "CAI", "marrakech": "RAK", "cape town": "CPT", "nairobi": "NBO",
    "delhi": "DEL", "new delhi": "DEL", "mumbai": "BOM", "bangalore": "BLR", "bengaluru": "BLR",
    "chennai": "MAA", "hyderabad": "HYD", "kolkata": "CCU", "pune": "PNQ", "goa": "GOI", "jaipur": "JAI",
    "kathmandu": "KTM", "colombo": "CMB", "male": "MLE", "bangkok": "BKK", "phuket": "HKT",
    "singapore": "SIN", "kuala lumpur": "KUL", "bali": "DPS", "denpasar": "DPS", "jakarta": "CGK",
    "hanoi": "HAN", "ho chi minh city": "SGN", "manila": "MNL", "hong kong": "HKG", "taipei": "TPE",
    "seoul": "ICN", "tokyo": "HND", "osaka": "KIX", "kyoto": "KIX", "beijing": "PEK", "shanghai": "PVG",
    "sydney": "SYD", "melbourne": "MEL", "auckland": "AKL", "rio de janeiro": "GIG", "sao paulo": "GRU",
    "buenos aires": "EZE", "lima": "LIM", "bogota": "BOG", "santiago": "SCL",
}

# Rough mid-range daily costs in USD: (hotel per night, per-person daily spend).
COUNTRY_COST = {
    "US": (190, 110), "CA": (170, 95), "GB": (190, 105), "FR": (170, 95), "IT": (150, 85),
    "ES": (130, 75), "PT": (115, 65), "NL": (175, 95), "DE": (140, 85), "AT": (140, 85),
    "CH": (230, 140), "IE": (180, 100), "DK": (180, 110), "SE": (160, 100), "NO": (180, 115),
    "IS": (210, 125), "GR": (120, 70), "TR": (90, 50), "CZ": (100, 55), "HU": (90, 50),
    "AE": (170, 95), "QA": (160, 90), "JP": (140, 75), "KR": (110, 65), "CN": (90, 50),
    "HK": (170, 90), "SG": (190, 95), "TH": (65, 40), "VN": (50, 30), "ID": (60, 35),
    "MY": (60, 35), "PH": (60, 35), "IN": (60, 30), "NP": (35, 22), "LK": (50, 30),
    "MV": (300, 120), "AU": (170, 100), "NZ": (160, 95), "MX": (90, 55), "BR": (85, 50),
    "AR": (70, 45), "PE": (70, 40), "CO": (60, 40), "CL": (90, 55), "EG": (60, 35),
    "MA": (70, 40), "ZA": (90, 50), "KE": (90, 50),
}
DEFAULT_COST = (130, 75)
STYLE_MULTIPLIER = {"budget": 0.55, "mid": 1.0, "luxury": 2.4}


ALIASES = {"vegas": "Las Vegas", "nyc": "New York", "ny": "New York", "la": "Los Angeles", "sf": "San Francisco",
           "dc": "Washington", "rio": "Rio de Janeiro", "bombay": "Mumbai", "kl": "Kuala Lumpur", "saigon": "Ho Chi Minh City"}


def geocode(name: str) -> Optional[Place]:
    name = ALIASES.get(name.strip().lower(), name)
    data = get_json(
        "https://geocoding-api.open-meteo.com/v1/search",
        {"name": name.split(",")[0].strip(), "count": 5, "language": "en", "format": "json"},
    )
    results = (data or {}).get("results") or []
    if not results:
        return None
    # Prefer a result whose country matches a ", Country" hint, else the most populous.
    hint = name.split(",")[1].strip().lower() if "," in name else ""
    query = name.split(",")[0].strip().lower()
    # Results whose own name matches come first ("Venice" also matches Dayton, Ohio, by an alternate name).
    named = [r for r in results if (r.get("name") or "").lower() == query] or results
    pick = next((r for r in named if hint and hint in (r.get("country", "") + r.get("country_code", "")).lower()), None)
    pick = pick or max(named, key=lambda r: r.get("population") or 0)
    return Place(
        name=pick.get("name", name),
        country=pick.get("country", ""),
        latitude=pick["latitude"],
        longitude=pick["longitude"],
        timezone=pick.get("timezone", ""),
        iata=CITY_IATA.get(pick.get("name", name).lower()) or CITY_IATA.get(name.lower().split(",")[0].strip(), ""),
        feature=pick.get("feature_code") or "",
        population=int(pick.get("population") or 0),
    ) if pick else None


def search_places(query: str, count: int = 6) -> list[dict]:
    """City suggestions for the search form (Open-Meteo geocoding, no key)."""
    q = ALIASES.get(query.strip().lower(), query.strip())
    if len(q) < 2:
        return []
    data = get_json("https://geocoding-api.open-meteo.com/v1/search",
                    {"name": q, "count": count * 2, "language": "en", "format": "json"})
    results = sorted((data or {}).get("results") or [], key=lambda r: -(r.get("population") or 0))
    out, seen, coded = [], set(), set()
    for r in results:
        key = (r.get("name"), r.get("country"))
        if key in seen or not r.get("feature_code", "PPL").startswith("PPL"):
            continue
        seen.add(key)
        code = CITY_IATA.get(r["name"].lower(), "")
        if code in coded:  # only the largest city with this name gets the airport code
            code = ""
        coded.add(code)
        out.append({"name": r["name"], "country": r.get("country", ""), "region": r.get("admin1", ""),
                    "iata": code, "population": r.get("population") or 0})
    out.sort(key=lambda x: (not x["iata"], -x["population"]))
    return out[:count]


def country_code(place: dict) -> str:
    from_name = {
        "united states": "US", "canada": "CA", "united kingdom": "GB", "france": "FR", "italy": "IT",
        "spain": "ES", "portugal": "PT", "netherlands": "NL", "germany": "DE", "austria": "AT",
        "switzerland": "CH", "ireland": "IE", "denmark": "DK", "sweden": "SE", "norway": "NO",
        "iceland": "IS", "greece": "GR", "turkey": "TR", "türkiye": "TR", "czechia": "CZ", "hungary": "HU",
        "united arab emirates": "AE", "qatar": "QA", "japan": "JP", "south korea": "KR", "china": "CN",
        "hong kong": "HK", "singapore": "SG", "thailand": "TH", "vietnam": "VN", "indonesia": "ID",
        "malaysia": "MY", "philippines": "PH", "india": "IN", "nepal": "NP", "sri lanka": "LK",
        "maldives": "MV", "australia": "AU", "new zealand": "NZ", "mexico": "MX", "brazil": "BR",
        "argentina": "AR", "peru": "PE", "colombia": "CO", "chile": "CL", "egypt": "EG",
        "morocco": "MA", "south africa": "ZA", "kenya": "KE",
    }
    return from_name.get((place or {}).get("country", "").lower(), "")


def cost_level(place: dict) -> tuple[float, float]:
    return COUNTRY_COST.get(country_code(place), DEFAULT_COST)


def distance_km(a: dict, b: dict) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a["latitude"], a["longitude"], b["latitude"], b["longitude"]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))
