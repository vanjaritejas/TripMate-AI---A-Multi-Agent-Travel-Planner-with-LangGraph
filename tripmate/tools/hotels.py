"""Hotel research: Tavily results (summarised by the LLM) or labelled price-tier estimates."""
from __future__ import annotations

from typing import Any, Optional
from urllib.parse import quote_plus

from pydantic import BaseModel, Field

from .. import llm
from .geo import STYLE_MULTIPLIER, cost_level
from .search import tavily_search


class HotelOption(BaseModel):
    name: str
    area: str = ""
    price_per_night: float = Field(description="Estimated USD per room per night")
    rating_note: str = ""
    why: str = Field("", description="One sentence on why it fits the traveler")
    url: str = ""


class HotelList(BaseModel):
    hotels: list[HotelOption]


def booking_link(city: str, check_in: str, check_out: str, travelers: int) -> str:
    return (
        f"https://www.booking.com/searchresults.html?ss={quote_plus(city)}"
        f"&checkin={check_in}&checkout={check_out}&group_adults={travelers}&no_rooms={max(1, (travelers + 1) // 2)}"
    )


def _requested_hotel(name: str, city: str, check_in: str, check_out: str, travelers: int,
                     fallback_price: float) -> tuple[dict[str, Any], int]:
    """Details for a hotel the traveller named. Returns (option, llm_calls)."""
    link = booking_link(f"{name}, {city}", check_in, check_out, travelers)
    option = {"name": name, "area": "", "price_per_night": fallback_price, "rating_note": "",
              "why": "The hotel you asked for.", "url": link}
    results = tavily_search(f"{name} {city} hotel location nightly rate reviews", max_results=4)
    if not results:
        option["rating_note"] = "Price is an estimate for this hotel's category."
        return option, 0
    found: Optional[HotelOption] = llm.structured(
        HotelOption,
        f"Extract details for the hotel '{name}' in {city} from the search results: its exact name, area or "
        "neighbourhood, a realistic USD price per night (estimate from its class if not stated), and one "
        "sentence on what it is like. If the results show the hotel doesn't exist or has closed or been "
        "renamed, say so in 'why'.",
        "\n\n".join(f"[{r['title']}]({r['url']})\n{r['content']}" for r in results),
    )
    if found:
        option.update({k: v for k, v in found.model_dump().items() if v not in (None, "", 0)})
        option["why"] = "The hotel you asked for. " + (found.why or "")
        option["url"] = link  # booking search for this hotel, not the article
    return option, 1


def search_hotels(
    destination: dict, check_in: str, check_out: str, nights: int, travelers: int, style: str, interests: list[str],
    preferred: Optional[str] = None,
) -> dict[str, Any]:
    rooms = max(1, (travelers + 1) // 2)
    base_night, _ = cost_level(destination)
    tier_price = base_night * STYLE_MULTIPLIER.get(style, 1.0)
    link = booking_link(destination["name"], check_in, check_out, travelers)
    city = f"{destination['name']}, {destination.get('country', '')}".strip(", ")

    hotels: list[dict[str, Any]] = []
    source = "Price-tier estimate"
    results = tavily_search(f"best {style} hotels in {city} {' '.join(interests[:2])} price per night")
    calls = 0
    if results:
        source = "Tavily web search"
        parsed: Optional[HotelList] = llm.structured(
            HotelList,
            "You extract real hotel options from web search results. Only include hotels named in the "
            "results. Estimate a realistic USD nightly price if the text lacks one. Return 3-5 hotels.",
            f"Traveler style: {style}. Interests: {', '.join(interests) or 'general sightseeing'}.\n"
            f"Typical {style} nightly price here: about ${tier_price:.0f}.\n\nResults:\n"
            + "\n\n".join(f"[{r['title']}]({r['url']})\n{r['content']}" for r in results),
        )
        calls = 1 if parsed is not None else 0
        if parsed and parsed.hotels:
            source = "Tavily web search + LLM summary"
            hotels = [h.model_dump() for h in parsed.hotels[:5]]

    if not hotels:
        tiers = [("budget", "Well-reviewed budget hotel or guesthouse"), ("mid", "Central 3–4★ hotel"),
                 ("luxury", "4–5★ hotel with full amenities")]
        hotels = [
            {
                "name": f"{label} in central {destination['name']}",
                "area": "City centre / near transit",
                "price_per_night": round(base_night * STYLE_MULTIPLIER[t]),
                "rating_note": "Filter for 8.0+ guest rating",
                "why": "Matches your requested style." if t == style else f"Alternative ({t}) for comparison.",
                "url": link,
            }
            for t, label in tiers
        ]
        hotels.sort(key=lambda h: h["why"] != "Matches your requested style.")

    if preferred:
        key = preferred.lower().replace("hotel", "").strip()
        match = next((h for h in hotels if key and key in h["name"].lower()), None)
        if match:
            hotels.remove(match)
            match["why"] = "The hotel you asked for. " + match.get("why", "")
        else:
            match, extra_calls = _requested_hotel(preferred, city, check_in, check_out, travelers,
                                                  base_night * STYLE_MULTIPLIER["luxury"])
            calls += extra_calls
        hotels = [match] + hotels[:4]

    for h in hotels:
        h["price_per_night"] = float(h.get("price_per_night") or tier_price)
        h["total"] = round(h["price_per_night"] * nights * rooms)
        h.setdefault("url", link)
        h["url"] = h["url"] or link
    return {
        "check_in": check_in, "check_out": check_out, "nights": nights, "rooms": rooms, "style": style,
        "options": hotels, "recommended_index": 0, "search_link": link, "source": source,
        "requested": preferred,
        "note": "Prices are estimates per room per night in USD; confirm on the booking site.",
        "_llm_calls": calls,
    }
