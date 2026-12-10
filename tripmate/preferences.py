"""Preference memory: learn how someone usually travels from their approved trips.

Nothing is asked up front and nothing is stored about the person beyond their trips: the
preferences are worked out from the last few approved plans each time they are needed. They fill
in only what a new request leaves out, and the plan says what was filled in.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Optional

DEFAULTS = {"hotel_style": "mid", "pace": "balanced", "travelers": 1}
STYLE_WORDS = {"budget": "budget hotels", "mid": "mid-range hotels", "luxury": "luxury hotels"}
LEARN_FROM = 5


def learn(trips: list[dict[str, Any]]) -> dict[str, Any]:
    """trips: newest first, each {"constraints": {...}, "origin": "Boston" | None}."""
    trips = trips[:LEARN_FROM]
    prefs: dict[str, Any] = {}
    origins = [t["origin"] for t in trips if t.get("origin")]
    if origins:  # home city: the most common departure city, newest wins a tie
        counts = Counter(origins)
        prefs["origin"] = max(origins, key=lambda o: (counts[o], -origins.index(o)))
    for key in ("travelers", "hotel_style", "pace"):
        values = [t["constraints"].get(key) for t in trips if t["constraints"].get(key) is not None]
        if values:
            value, n = Counter(values).most_common(1)[0]
            if n >= 2 and value != DEFAULTS[key]:
                prefs[key] = value
    interests = Counter(i.lower() for t in trips for i in set(t["constraints"].get("interests") or []))
    common = [i for i, n in interests.most_common(4) if n >= 2]
    if common:
        prefs["interests"] = common
    return prefs


def describe(prefs: dict[str, Any]) -> list[str]:
    """Short phrases, e.g. ['from Boston', '2 travellers', 'budget hotels']."""
    out = []
    if prefs.get("origin"):
        out.append(f"from {prefs['origin']}")
    if prefs.get("travelers"):
        out.append(f"{prefs['travelers']} traveller{'s' if prefs['travelers'] != 1 else ''}")
    if prefs.get("hotel_style"):
        out.append(STYLE_WORDS[prefs["hotel_style"]])
    if prefs.get("pace"):
        out.append(f"{prefs['pace']} pace")
    if prefs.get("interests"):
        out.append(", ".join(prefs["interests"]))
    return out


def apply(constraints: dict[str, Any], stated: dict[str, Any], prefs: Optional[dict[str, Any]]) -> list[str]:
    """Fill in what the request left out. `stated` is what the rules found in the request text.
    Changes `constraints` in place and returns what was used, for the plan's notes."""
    if not prefs:
        return []
    used: dict[str, Any] = {}
    if prefs.get("origin") and not constraints.get("origin"):
        if (prefs["origin"] or "").lower() != (constraints.get("destination") or "").lower():
            constraints["origin"] = used["origin"] = prefs["origin"]
    for key in ("travelers", "hotel_style", "pace"):
        if prefs.get(key) and not stated.get(key) and constraints.get(key, DEFAULTS[key]) == DEFAULTS[key]:
            constraints[key] = used[key] = prefs[key]
    if prefs.get("interests") and not constraints.get("interests"):
        constraints["interests"] = used["interests"] = list(prefs["interests"])
    return describe(used)
