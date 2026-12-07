"""Map data for a plan: which Wikipedia sights (with coordinates) each day visits.

The itinerary is free text, so a sight is linked to a day when its name, or the distinctive words of its
name, appear in that day's plan. Sights not mentioned on any day are still returned (day = None) and
shown as "nearby" pins.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Optional

# Words too common to identify a place on their own ("Museum", "National", "of"...).
GENERIC = {
    "the", "of", "and", "de", "da", "do", "dos", "das", "del", "la", "le", "les", "el", "di", "du", "des", "san",
    "santa", "saint", "st", "museum", "museu", "musee", "museo", "national", "nacional", "church", "cathedral",
    "basilica", "temple", "shrine", "palace", "palacio", "castle", "park", "parque", "garden", "gardens", "square",
    "praca", "plaza", "place", "tower", "torre", "bridge", "market", "mercado", "gallery", "art", "arts",
    "monument", "memorial", "old", "new", "city", "town", "street", "avenue", "house", "center", "centre",
    "station", "building", "hall", "theatre", "theater", "library", "royal", "great", "grand", "little", "upper",
    "lower", "north", "south", "east", "west", "central", "historic", "district", "quarter", "viewpoint",
    "miradouro", "convent", "monastery", "abbey", "chapel", "fort", "fortress",
}


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _key_words(name: str, city: str) -> list[str]:
    base = re.sub(r"\(.*?\)", " ", name)
    city_words = set(_norm(city).split())
    return [w for w in _norm(base).split() if len(w) >= 4 and w not in GENERIC and w not in city_words]


def _mentions(day_text: str, name: str, city: str) -> bool:
    text = f" {_norm(day_text)} "
    full = _norm(re.sub(r"\(.*?\)", " ", name))
    if full and f" {full} " in text:
        return True
    words = _key_words(name, city)
    return bool(words) and all(f" {w} " in text for w in words)


def day_map(itinerary: Optional[dict[str, Any]], destination: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """{"center": {lat, lon, name}, "points": [{name, lat, lon, url, description, day}]} or None."""
    if not itinerary or not destination or destination.get("latitude") is None:
        return None
    city = destination.get("name", "")
    days = itinerary.get("days") or []
    texts = [(d.get("day"), " ".join(str(d.get(k) or "") for k in ("title", "morning", "afternoon", "evening", "tip")))
             for d in days]
    # Landmarks the plan names in bold (already tied to a day) come first; nearby sights fill in around them.
    points = [{k: lm.get(k) for k in ("name", "lat", "lon", "url", "description", "day")}
              for lm in itinerary.get("landmarks") or [] if lm.get("lat") is not None]
    landmark_pins = list(points)
    taken = {_norm(lm.get("title") or lm.get("name", "")) for lm in itinerary.get("landmarks") or []}
    for s in itinerary.get("sights") or []:
        if s.get("lat") is None or s.get("lon") is None:
            continue
        if _norm(s.get("name", "")) in taken or any(
                abs(s["lat"] - p["lat"]) < 0.0006 and abs(s["lon"] - p["lon"]) < 0.0008 for p in landmark_pins):
            continue  # same place as a landmark pin
        day = next((n for n, text in texts if _mentions(text, s.get("name", ""), city)), None)
        points.append({"name": s.get("name", ""), "lat": s["lat"], "lon": s["lon"], "url": s.get("url", ""),
                       "description": s.get("description", ""), "day": day})
    points.sort(key=lambda p: (p["day"] is None, p["day"] or 0))
    return {"center": {"lat": destination["latitude"], "lon": destination["longitude"], "name": city},
            "points": points}
