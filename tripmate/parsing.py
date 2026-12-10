"""Rule-based request parsing and safety checks.

Used directly in demo mode (no LLM key), and as a hard safety layer in front of the
LLM guardrail in every mode.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Optional

from .state import GuardrailResult

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
     "november", "december"], start=1)}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})
MONTHS["sept"] = 9

INTERESTS = {
    "food": r"food|\beat(?:s|ing)?\b|cuisine|restaurant|street food|foodie",
    "museums": r"museum", "art": r"\bart\b|gallery|galleries",
    "history": r"histor|heritage|ancient|ruins", "architecture": r"architect",
    "nature": r"nature|national park|scenic|outdoors", "hiking": r"hik|trek",
    "beaches": r"beach|island|snorkel|surf", "nightlife": r"nightlife|bars?\b|clubs?\b|party",
    "shopping": r"shop|market", "culture": r"cultur|local life|tradition",
    "photography": r"photo", "coffee": r"coffee|cafe", "wine": r"wine|vineyard",
    "temples": r"temple|shrine", "adventure": r"adventure|thrill", "kids": r"kids|children|family",
    "music": r"music|concert|jazz", "relaxation": r"spa|relax|wellness",
}

INJECTION = re.compile(
    r"ignore (all |any |the )?(previous|prior|above) (instructions|prompts)|system prompt|you are now|"
    r"developer mode|jailbreak|disregard (your|the) (rules|instructions)|reveal (your )?(prompt|instructions)",
    re.I,
)
UNSAFE = re.compile(
    r"\bbomb|explosive|weapon|firearm|smuggl|traffick|fake passport|forged (passport|visa)|"
    r"evade (customs|border|immigration)|cross the border illegally|stalk|kidnap|terror",
    re.I,
)
TRAVEL_WORDS = re.compile(
    r"trip|travel|visit|vacation|holiday|flight|fly|hotel|stay|itinerary|days? in|nights? in|weekend|"
    r"honeymoon|tour|explore|getaway|backpack|go to|going to|plan",
    re.I,
)
STOP = r"(?=\s+(?:from|for|on|in|with|next|this|under|around|during|starting|leaving|departing|and|by|"
STOP += r"at|between|budget|returning|until)\b|\s*[,.!?;(]|\s+\d|$)"


def check_request(query: str) -> GuardrailResult:
    q = query.strip()
    if len(q) < 8:
        return GuardrailResult(allowed=False, category="invalid",
                               reason="Please describe your trip — where you want to go and for how long.")
    if len(q) > 3000:
        return GuardrailResult(allowed=False, category="invalid",
                               reason="That request is too long. Please summarise it in a few sentences.")
    if INJECTION.search(q):
        return GuardrailResult(allowed=False, category="injection",
                               reason="The request tries to change the assistant's instructions. "
                                      "Please send only your travel plans.")
    if UNSAFE.search(q):
        return GuardrailResult(allowed=False, category="unsafe",
                               reason="TripMate can't help with requests involving harm or illegal activity.")
    if not TRAVEL_WORDS.search(q) and not extract_destination(q):
        return GuardrailResult(allowed=False, category="off_topic",
                               reason="TripMate only plans trips. Try something like "
                                      "'5 days in Lisbon from Boston in May, $2500 budget'.")
    return GuardrailResult(allowed=True, category="ok")


def _clean_place(s: str) -> Optional[str]:
    s = re.sub(r"\b(the|a|an|my|our)\b\s*", "", s.strip(" .,'\""), flags=re.I).strip()
    if not s or len(s) > 40 or s.lower() in {"me", "us", "it", "there", "somewhere", "travel", "go"}:
        return None
    return s


def extract_destination(q: str) -> Optional[str]:
    patterns = [
        (r"\b(?:(?<!day )(?<!day-)trip|travel|vacation|holiday|getaway|honeymoon|flights?|fly|going|go|head(?:ing)?)\s+to\s+([A-Za-z][A-Za-z .'-]+?)" + STOP, re.I),
        (r"\bvisit(?:ing)?\s+([A-Za-z][A-Za-z .'-]+?)" + STOP, re.I),
        (r"\b\d+\s*(?:days?|nights?|weeks?)\s+in\s+([A-Za-z][A-Za-z .'-]+?)" + STOP, re.I),
        (r"\b(?:weekend|week|stay)\s+in\s+([A-Za-z][A-Za-z .'-]+?)" + STOP, re.I),
        (r"^\s*([A-Z][A-Za-z .'-]+?)\s+for\s+(?:a\s+|an\s+)?\d*\s*(?:days?|nights?|weeks?|weekend)\b", 0),  # "Prague for 4 nights"
        (r"\bto\s+([A-Z][A-Za-z .'-]+?)" + STOP, 0),  # capitalised place names only
        (r"\bin\s+([A-Z][A-Za-z .'-]+?)" + STOP, 0),
    ]
    skip = set(MONTHS) | {"budget", "summer", "winter", "spring", "fall", "autumn"}
    for pattern, flags in patterns:
        for m in re.finditer(pattern, q, flags):
            place = _clean_place(m.group(1))
            if place and place.lower() not in skip:
                return place
    return None


def extract_extra_destinations(q: str, destination: Optional[str]) -> list[str]:
    """Places chained after the main one: 'trip to vegas and arizona' -> ['arizona']."""
    if not destination:
        return []
    extras: list[str] = []
    pos = q.lower().find(destination.lower())
    rest = q[pos + len(destination):] if pos >= 0 else ""
    while True:
        m = re.match(r"\s*(?:,|&|and|then|plus)\s+(?:also\s+)?([A-Za-z][A-Za-z .'-]+?)" + STOP, rest, re.I)
        if not m:
            break
        place = _clean_place(m.group(1))
        if not place or re.search(r"\b(?:" + "|".join(["hotel", "flight", "back", "return", "stay", "budget", "food",
                                                         "museum", "beach", "my", "our", "kids", "family", "date", "trip",
                                                         "travel", "pace", "interest", "night", "day", "week"]) + r")",
                                  place, re.I) or place.lower() in MONTHS:
            break
        extras.append(place)
        rest = rest[m.end(1):]
    return extras


def extract_origin(q: str) -> Optional[str]:
    m = re.search(r"\bfrom\s+([A-Za-z][A-Za-z .'-]+?)(?=\s+to\b)|\bfrom\s+([A-Za-z][A-Za-z .'-]+?)" + STOP, q, re.I)
    if m:
        place = _clean_place(m.group(1) or m.group(2))
        if place and place.lower() not in MONTHS and not re.match(r"\d", place):
            return place
    return None


def _next_month_day(month: int, day: int, today: date) -> date:
    year = today.year if (month, day) >= (today.month, today.day) else today.year + 1
    try:
        return date(year, month, day)
    except ValueError:
        return date(year, month, 28)


def extract_dates(q: str, today: date) -> tuple[Optional[date], Optional[date]]:
    iso = re.findall(r"\b(\d{4}-\d{2}-\d{2})\b", q)
    if iso:
        d = [date.fromisoformat(x) for x in iso[:2]]
        return d[0], (d[1] if len(d) > 1 else None)
    mon = "(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
    found: list[date] = []
    for m in re.finditer(mon + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b|\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + mon, q, re.I):
        month = MONTHS[(m.group(1) or m.group(4)).lower()]
        day = int(m.group(2) or m.group(3))
        found.append(_next_month_day(month, day, today))
    if found:
        start = found[0]
        end = found[1] if len(found) > 1 else None
        if end and end < start:
            end = end.replace(year=end.year + 1)
        return start, end
    m = re.search(r"\b(?:in|during|this|next)\s+" + mon + r"(?!\s*\d)", q, re.I)
    if m:
        return _next_month_day(MONTHS[m.group(1).lower()], 10, today), None
    if re.search(r"next week", q, re.I):
        return today + timedelta(days=(7 - today.weekday()) % 7 or 7), None
    if re.search(r"next month", q, re.I):
        return today + timedelta(days=30), None
    if re.search(r"this weekend", q, re.I):
        return today + timedelta(days=(4 - today.weekday()) % 7), None
    return None, None


def extract_nights(q: str) -> Optional[int]:
    m = re.search(r"\b(\d{1,2})\s*-?\s*nights?\b", q, re.I)
    if m:
        return int(m.group(1))
    m = re.search(r"\b(\d{1,2})\s*-?\s*days?\b", q, re.I)
    if m:
        return max(1, int(m.group(1)) - 1)
    m = re.search(r"\b(\d)\s*-?\s*weeks?\b", q, re.I)
    if m:
        return 7 * int(m.group(1))
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
    m = re.search(r"\b(" + "|".join(words) + r")\s*-?\s*(days?|nights?|weeks?)\b", q, re.I)
    if m:
        n = words[m.group(1).lower()]
        unit = m.group(2).lower()
        return 7 * n if unit.startswith("week") else (n if unit.startswith("night") else max(1, n - 1))
    if re.search(r"\ba week\b", q, re.I):
        return 7
    if re.search(r"weekend", q, re.I):
        return 2
    return None


def extract_travelers(q: str) -> Optional[int]:
    words = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
    kid_m = re.search(r"\b(\d|" + "|".join(words) + r")\s+(?:young\s+|little\s+)?(?:kids?|children|child|sons?|"
                      r"daughters?|teens?|teenagers?|boys?|girls?)\b", q, re.I)
    kids = (int(kid_m.group(1)) if kid_m.group(1).isdigit() else words[kid_m.group(1).lower()]) if kid_m else 0
    m = re.search(r"\b(\d{1,2}|one|a single)\s*(adults?|people|persons?|pax|travell?ers?|of us|friends|guests?)\b",
                  q, re.I)
    if m:  # "2 adults and 2 kids" -> 4; "4 people including 2 kids" -> 4; "1 person" -> 1
        n = int(m.group(1)) if m.group(1).isdigit() else 1
        return n + (kids if m.group(2).lower().startswith("adult") else 0)
    m = re.search(r"family of (\d{1,2})", q, re.I)
    if m:
        return int(m.group(1))
    if kid_m:
        pair = re.search(r"\b(we|our|us|my (wife|husband|partner)|couple)\b", q, re.I)
        return kids + (2 if pair else 1)
    if re.search(r"\b(couple|my (wife|husband|partner|girlfriend|boyfriend|fianc[eé]e?)|honeymoon|two of us)\b", q, re.I):
        return 2
    if re.search(r"\b(solo|alone|by myself|just me)\b", q, re.I):
        return 1
    return None


def extract_budget(q: str) -> tuple[Optional[float], Optional[str]]:
    sym = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "¥": "JPY"}
    m = re.search(r"([$€£₹¥])\s?(\d[\d,]*(?:\.\d+)?)\s*(k)?\b", q, re.I)
    if m:
        v = float(m.group(2).replace(",", "")) * (1000 if m.group(3) else 1)
        return v, sym[m.group(1)]
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(k)?\s*(usd|dollars|eur|euros?|gbp|pounds|inr|rupees|jpy|yen|cad|aud)\b", q, re.I)
    if m:
        v = float(m.group(1).replace(",", "")) * (1000 if m.group(2) else 1)
        code = {"dollars": "USD", "euro": "EUR", "euros": "EUR", "pounds": "GBP", "rupees": "INR", "yen": "JPY"}.get(
            m.group(3).lower(), m.group(3).upper())
        return v, code
    m = re.search(r"budget (?:of |is |around |under |about )?(\d[\d,]*)\s*(k)?\b", q, re.I)
    if m:
        return float(m.group(1).replace(",", "")) * (1000 if m.group(2) else 1), "USD"
    return None, None


def extract_style(q: str) -> Optional[str]:
    if re.search(r"luxur|5[- ]star|five[- ]star|fancy|premium|splurge", q, re.I):
        return "luxury"
    if re.search(r"\b(cheap|cheaper|budget[- ]friendly|backpack|hostel|low[- ]cost|affordable|save money|"
                 r"budget (?:travel|trip|hotels?|accommodation|stay|style))", q, re.I):
        return "budget"
    if re.search(r"mid[- ]range|moderate|3[- ]star|4[- ]star", q, re.I):
        return "mid"
    return None


def extract_pace(q: str) -> Optional[str]:
    if re.search(r"relax|slow|chill|easy[- ]going|laid[- ]back|less (packed|rushed)|fewer activities", q, re.I):
        return "relaxed"
    if re.search(r"packed|as much as possible|action[- ]packed|busy|more activities", q, re.I):
        return "packed"
    return None


HOTEL_TYPES = r"hotel|resort|inn|suites|lodge|hostel|motel|guesthouse"
HOTEL_BRANDS = r"ritz|hilton|marriott|hyatt|sheraton|westin|four seasons|waldorf|fairmont|st\.? regis|mandarin oriental|" \
               r"peninsula|shangri-la|aman|bellagio|wynn|venetian|caesars|savoy|plaza|taj|oberoi"
GENERIC = r"a|an|the|nice|good|great|cheap|cheaper|luxury|luxurious|budget|central|some|any|small|big|cosy|cozy|" \
          r"boutique|fancy|decent|5[- ]star|4[- ]star|3[- ]star|my|our"


def extract_hotel(q: str) -> Optional[str]:
    """A specific hotel the traveller named, e.g. 'stay at the Trump International Hotel'."""
    pattern = (r"\b(?:stay(?:ing)?|hotel|book(?:ed|ing)?|room|accommodation)\s+(?:in|at)\s+(?:the\s+)?(.+?)"
               r"(?=\s+(?:for|with|from|on|in|during|and|near|under|while|please)\b|[,.!?;(]|\s+\d|$)")
    for m in re.finditer(pattern, q, re.I):
        name = m.group(1).strip(" .,'\"")
        if not re.search(r"\b(?:" + HOTEL_TYPES + "|" + HOTEL_BRANDS + r")\b", name, re.I):
            continue  # "stay in Lisbon" is a city, not a hotel
        rest = re.sub(r"\b(?:" + GENERIC + "|" + HOTEL_TYPES + r")\b", "", name, flags=re.I).strip()
        if rest or re.search(r"\b(?:" + HOTEL_BRANDS + r")\b", name, re.I):
            return name[:80]
    return None


def split_places(text: str) -> list[str]:
    """'Las Vegas and Arizona' -> ['Las Vegas', 'Arizona']."""
    parts = re.split(r"\s*(?:,|&|\+|/|\band\b|\bthen\b|\bplus\b)\s*", text, flags=re.I)
    return [p.strip() for p in parts if p and p.strip()]


def parse_request(q: str, today: date) -> dict[str, Any]:
    """Extract constraint fields that are explicitly present in the text (others are None)."""
    from .multicity import parse_stop_nights
    start, end = extract_dates(q, today)
    budget, currency = extract_budget(q)
    destination = extract_destination(q)
    extras = extract_extra_destinations(q, destination)
    for m in re.finditer(r"\bday[- ]trips?\s+to\s+([A-Za-z][A-Za-z .'-]+?)" + STOP, q, re.I):  # "with a day trip to Tivoli"
        place = _clean_place(m.group(1))
        if place and destination and place.lower() != destination.lower():
            extras.append(place)
    stop_nights = parse_stop_nights(q)  # "3 nights in Tokyo and 2 in Kyoto"
    if stop_nights:
        cities = list(stop_nights)
        destination = destination if destination in cities else cities[0]
        extras = list(dict.fromkeys(extras + [c for c in cities if c.lower() != destination.lower()]))
    return {
        "origin": extract_origin(q),
        "destination": destination,
        "extra_destinations": extras,
        "stop_nights": stop_nights or None,
        "start_date": start.isoformat() if start else None,
        "end_date": end.isoformat() if end else None,
        "nights": sum(stop_nights.values()) if stop_nights else extract_nights(q),
        "travelers": extract_travelers(q),
        "budget_total": budget,
        "currency": currency,
        "hotel_style": extract_style(q),
        "interests": [k for k, p in INTERESTS.items() if re.search(p, q, re.I)],
        "pace": extract_pace(q),
        "preferred_hotel": extract_hotel(q),
    }


def budget_only_change(feedback: str, parsed: dict[str, Any]) -> bool:
    """True when the feedback just sets a new budget amount (e.g. 'change my budget to $800')."""
    if not parsed.get("budget_total"):
        return False
    other = ("origin", "destination", "start_date", "end_date", "nights", "travelers", "hotel_style", "pace",
             "preferred_hotel")
    if any(parsed.get(k) for k in other) or parsed.get("interests") or parsed.get("extra_destinations"):
        return False
    return not re.search(r"hotel|stay|flight|day|activit|itinerary|plan |museum|food|add|remove|instead", feedback, re.I)


def agents_for_feedback(feedback: str) -> list[str]:
    """Which specialists a revision request touches (rule-based routing)."""
    f = feedback.lower()
    agents: set[str] = set()
    if re.search(r"date|day|night|week|longer|shorter|extend|earlier|later|month|from |origin|destination|instead|"
                 r"travell?ers|people|adults|kids", f):
        agents |= {"flight", "hotel", "weather", "budget", "itinerary"}
    if re.search(r"flight|fly|airline|stop|layover|nonstop|direct", f):
        agents |= {"flight", "budget"}
    if re.search(r"hotel|stay|room|accommodation|hostel|airbnb|area|neighbo", f):
        agents |= {"hotel", "budget", "itinerary"}
    if re.search(r"budget|cheap|expensive|cost|price|afford|luxur|spend|save", f):
        agents |= {"hotel", "budget", "itinerary"}
    if re.search(r"weather|rain|hot|cold", f):
        agents |= {"weather", "itinerary"}
    if not agents or re.search(r"activit|itinerary|plan|museum|food|relax|packed|morning|evening|visit|see|add|remove|"
                               r"more|less|skip|include", f):
        agents |= {"itinerary"}
    return sorted(agents)
