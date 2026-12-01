"""Flight research: AviationStack schedules (when a key is set) plus labelled fare estimates.

AviationStack's free plan returns real flights on a route but no prices, so fares are
always estimated from distance and clearly marked as estimates with a link to check
live prices.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote_plus

from ..config import settings
from .geo import distance_km
from .http import get_json


def aviationstack_flights(dep_iata: str, arr_iata: str, limit: int = 30) -> list[dict[str, Any]]:
    if not (settings.aviationstack_api_key and dep_iata and arr_iata):
        return []
    data = get_json(
        "http://api.aviationstack.com/v1/flights",  # free plan is HTTP-only
        {"access_key": settings.aviationstack_api_key, "dep_iata": dep_iata, "arr_iata": arr_iata, "limit": limit},
    )
    seen, flights = set(), []
    for f in (data or {}).get("data") or []:
        number = (f.get("flight") or {}).get("iata")
        airline = (f.get("airline") or {}).get("name")
        if not number or number in seen or not airline:
            continue
        if (f.get("flight") or {}).get("codeshared"):
            continue  # keep the operating carrier only
        seen.add(number)
        flights.append({
            "airline": airline,
            "flight_number": number,
            "departure_time": ((f.get("departure") or {}).get("scheduled") or "")[11:16],
            "arrival_time": ((f.get("arrival") or {}).get("scheduled") or "")[11:16],
            "departure_terminal": (f.get("departure") or {}).get("terminal"),
        })
    return flights


def estimate_round_trip(km: float) -> float:
    return 80 + 0.14 * km if km < 1500 else 150 + 0.085 * km


def search_flights(
    origin: dict, destination: dict, depart_date: str, return_date: str, travelers: int = 1
) -> dict[str, Any]:
    km = distance_km(origin, destination)
    base = estimate_round_trip(km)
    block_hours = km / 820 + 0.6
    scheduled = aviationstack_flights(origin.get("iata", ""), destination.get("iata", ""))
    link = (
        "https://www.google.com/travel/flights?q="
        + quote_plus(f"Flights from {origin['name']} to {destination['name']} on {depart_date} returning {return_date}")
    )

    options = []
    if km < 15500:
        options.append(("Fastest — nonstop", 0, 1.25))
    options += [("Best value — 1 stop", 1, 1.0), ("Lowest fare — 2 stops", 2, 0.88)]
    if km < 700:
        options = [("Nonstop", 0, 1.0)]

    results = []
    for i, (label, stops, mult) in enumerate(options):
        carrier = scheduled[i % len(scheduled)] if scheduled and stops == 0 else None
        per_person = round(base * mult / 5) * 5
        results.append({
            "label": label,
            "stops": stops,
            "duration_hours": round(block_hours + stops * 2.5, 1),
            "price_per_person": per_person,
            "price_total": per_person * travelers,
            "airline": carrier["airline"] if carrier else None,
            "flight_number": carrier["flight_number"] if carrier else None,
            "departure_time": carrier["departure_time"] if carrier else None,
            "price_is_estimate": True,
            "booking_link": link,
        })

    recommended = 1 if len(results) > 1 and km >= 700 else 0
    return {
        "route": f"{origin['name']} ({origin.get('iata') or '—'}) → {destination['name']} ({destination.get('iata') or '—'})",
        "distance_km": round(km),
        "depart_date": depart_date,
        "return_date": return_date,
        "options": results,
        "recommended_index": recommended,
        "scheduled_flights": scheduled[:8],
        "source": "AviationStack schedules + distance-based fare estimate" if scheduled else "Distance-based fare estimate",
        "note": "Fares are round-trip estimates in USD. Check the link for live prices before booking.",
    }
