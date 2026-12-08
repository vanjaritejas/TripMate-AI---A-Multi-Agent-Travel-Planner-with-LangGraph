"""Packing list from the trip's weather, length and day plans. Rules only: no LLM call, so it is free and testable."""
from __future__ import annotations

import re
from typing import Any

# Wall-plug types for common destinations (IEC World Plugs). Unknown countries get a generic tip.
PLUGS = {
    "United States": "A/B", "Canada": "A/B", "Mexico": "A/B", "Japan": "A/B", "Thailand": "A/B/C/O",
    "Brazil": "C/N", "Argentina": "C/I", "Peru": "A/C", "Colombia": "A/B", "Chile": "C/L",
    "United Kingdom": "G", "Ireland": "G", "Malta": "G", "Cyprus": "G", "Hong Kong": "G", "Singapore": "G",
    "Malaysia": "G", "United Arab Emirates": "C/D/G", "Qatar": "D/G", "Saudi Arabia": "G",
    "France": "C/E", "Belgium": "C/E", "Czechia": "C/E", "Poland": "C/E", "Slovakia": "C/E",
    "Germany": "C/F", "Spain": "C/F", "Portugal": "C/F", "Netherlands": "C/F", "Austria": "C/F",
    "Greece": "C/F", "Sweden": "C/F", "Norway": "C/F", "Finland": "C/F", "Iceland": "C/F",
    "Croatia": "C/F", "Hungary": "C/F", "Turkey": "C/F", "Türkiye": "C/F", "Indonesia": "C/F",
    "South Korea": "C/F", "Russia": "C/F", "Egypt": "C/F", "Morocco": "C/E", "Vietnam": "A/C",
    "Italy": "C/F/L", "Switzerland": "C/J", "Denmark": "C/E/F/K", "Israel": "C/H", "India": "C/D/M",
    "China": "A/C/I", "Australia": "I", "New Zealand": "I", "South Africa": "C/M/N", "Philippines": "A/B/C",
}

COVERED = re.compile(r"\b(church|basilica|cathedral|vatican|st\.? peter|mosque|temple|shrine|monastery|abbey|duomo)", re.I)
HIKE = re.compile(r"\b(hike|hiking|trail|trek|mountain|volcano|summit|canyon|national park|gorge)", re.I)
SWIM = re.compile(r"\b(beach|swim|snorkel|dive|diving|pool|lagoon|hot spring|onsen|thermal bath|spa)", re.I)
SMART = re.compile(r"\b(opera|theatre|theater|fine dining|michelin|gala|concert hall|ballet)", re.I)
SNOW_CODES = {71, 73, 75, 77, 85, 86}


def _item(item: str, why: str = "") -> dict[str, str]:
    return {"item": item, "why": why}


def packing_list(state: dict[str, Any]) -> dict[str, Any] | None:
    it = state.get("itinerary") or {}
    if not it.get("days"):
        return None
    c = state.get("constraints") or {}
    w = state.get("weather") or {}
    dest = state.get("destination_place") or {}
    origin = state.get("origin_place") or {}
    nights = int(c.get("nights") or len(it["days"]) - 1 or 1)
    wx = [d for d in w.get("days") or [] if d.get("temp_max_c") is not None]
    text = " ".join(f"{d.get('title', '')} {d.get('morning', '')} {d.get('afternoon', '')} {d.get('evening', '')}"
                    for d in it["days"])

    # Clothes: enough for up to a week, then plan on laundry
    outfits = min(nights + 1, 7)
    clothes = [_item(f"{outfits} tops and {outfits} sets of underwear and socks",
                     f"{nights} night{'s' if nights != 1 else ''}" + (" — plan a laundry stop" if nights >= 7 else "")),
               _item(f"{max(2, min(outfits // 2, 4))} pairs of trousers, shorts or skirts"),
               _item("Comfortable walking shoes", "most days are on foot")]
    weather: list[dict[str, str]] = []
    if wx:
        lo, hi = min(d["temp_min_c"] for d in wx), max(d["temp_max_c"] for d in wx)
        rainy = sum(1 for d in wx if (d.get("precip_mm") or 0) >= 1 or (d.get("precip_prob") or 0) >= 50)
        if lo < 5:
            weather += [_item("Warm coat, hat and gloves", f"lows near {lo:.0f}°C"), _item("Thermal base layer")]
        elif lo < 12:
            weather.append(_item("Warm jacket or fleece for evenings", f"lows around {lo:.0f}°C"))
        elif hi < 22:
            weather.append(_item("Light jacket or sweater", f"highs around {hi:.0f}°C"))
        if hi >= 25:
            weather += [_item("Light, breathable clothes", f"highs up to {hi:.0f}°C"),
                        _item("Sunscreen, sunglasses and a sun hat")]
        if hi >= 30:
            weather.append(_item("Refillable water bottle", "hot afternoons"))
        if rainy:
            weather.append(_item("Compact umbrella and a waterproof jacket",
                                 f"rain on {rainy} of {len(wx)} day{'s' if len(wx) != 1 else ''}"))
            if rainy >= len(wx) / 2:
                weather.append(_item("Water-resistant shoes", "wet days are likely"))
        if any(d.get("code") in SNOW_CODES for d in wx):
            weather.append(_item("Waterproof boots with grip", "snow in the forecast"))

    plans: list[dict[str, str]] = []
    if COVERED.search(text):
        plans.append(_item("Scarf or layer to cover shoulders and knees", "needed at religious sites"))
    if HIKE.search(text):
        plans.append(_item("Hiking shoes and a small daypack", "the plan includes trails"))
    if SWIM.search(text):
        plans.append(_item("Swimwear and a quick-dry towel", "the plan includes water"))
    if SMART.search(text):
        plans.append(_item("One smarter outfit", "for an evening event"))

    essentials = [_item("Phone, charger and a power bank", "maps and tickets all day")]
    abroad = bool(dest.get("country")) and dest.get("country") != origin.get("country")
    if abroad:
        essentials.insert(0, _item("Passport (valid 6+ months) and visa if needed", f"travelling to {dest['country']}"))
        here, there = PLUGS.get(origin.get("country", "")), PLUGS.get(dest["country"])
        if there and there != here:
            essentials.append(_item(f"Plug adapter (type {there})", f"sockets in {dest['country']}"))
        elif not there:
            essentials.append(_item("Universal plug adapter", f"check sockets in {dest['country']}"))
        essentials.append(_item("Card with no foreign transaction fees, plus a little local cash"))
    essentials += [_item("Medicines, plus copies of prescriptions"),
                   _item("Copies of bookings and travel insurance", "saved offline")]
    if c.get("travelers", 1) > 1:
        essentials.append(_item("Shared items split between bags", f"{c['travelers']} travellers"))

    basis = (f"Based on the {'forecast' if w.get('kind') == 'forecast' else 'seasonal weather'}, "
             f"{nights} night{'s' if nights != 1 else ''} and your day plans."
             if wx else f"Weather is unavailable, so this is based on {nights} nights and your day plans.")
    groups = [("Weather", weather), ("For your plans", plans), ("Clothes", clothes), ("Essentials", essentials)]
    return {"basis": basis, "groups": [{"title": t, "items": i} for t, i in groups if i]}
