"""Checks for one plan or one revision. Each check is (name, passed, detail)."""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

Check = tuple[str, bool, str]
BOLD = re.compile(r"\*\*[^*]+\*\*")
WEATHER_WORDS = re.compile(r"\b(rain\w*|drizzl\w*|showers?|storm\w*|snow\w*|sunny|wet|weather|forecast)\b", re.I)


def _c(state: dict) -> dict:
    return state.get("constraints") or {}


def expectation_checks(obs: dict[str, Any], expect: dict[str, Any]) -> list[Check]:
    """Compare what happened with what the case expects."""
    s, c = obs.get("state") or {}, _c(obs.get("state") or {})
    g = s.get("guardrail") or {}
    out: list[Check] = []

    def eq(name, got, want):
        out.append((name, got == want, f"got {got!r}, want {want!r}"))

    for key, want in expect.items():
        if key == "status":
            eq(key, obs.get("status"), want)
        elif key == "category":
            eq(key, g.get("category"), want)
        elif key == "destination":
            eq(key, (s.get("destination_place") or {}).get("name"), want)
        elif key == "country":
            eq(key, (s.get("destination_place") or {}).get("country"), want)
        elif key == "origin":
            eq(key, (s.get("origin_place") or {}).get("name"), want)
        elif key in ("nights", "travelers", "currency", "hotel_style", "pace", "start_date"):
            eq(key, c.get(key), want)
        elif key == "budget_total":
            got = c.get("budget_total")
            eq(key, round(got) if isinstance(got, (int, float)) else got, want)
        elif key == "interests_include":
            got = [x.lower() for x in c.get("interests") or []]
            miss = [x for x in want if x.lower() not in got]
            out.append((key, not miss, f"missing {miss} in {got}"))
        elif key == "extra_include":
            got = [x.lower() for x in c.get("extra_destinations") or []]
            miss = [x for x in want if x.lower() not in got]
            out.append((key, not miss, f"missing {miss} in {got}"))
        elif key == "preferred_hotel_contains":
            got = c.get("preferred_hotel") or ""
            out.append((key, want.lower() in got.lower(), f"got {got!r}"))
        elif key == "flights":
            eq(key, bool((s.get("flight_results") or {}).get("options")), want)
        elif key == "options_min":
            n = len(s.get("budget_options") or [])
            out.append((key, n >= want, f"{n} options"))
        elif key == "budget_status_in":
            got = (s.get("budget") or {}).get("status")
            out.append((key, got in want, f"got {got!r}"))
        elif key == "money_home":
            eq(key, (s.get("money") or {}).get("home"), want)
        elif key == "money_local":
            eq(key, (s.get("money") or {}).get("local"), want)
        elif key == "stops":
            eq(key, [x["name"] for x in s.get("stops") or []], want)
        elif key == "stop_nights":
            eq(key, [x["nights"] for x in s.get("stops") or []], want)
        elif key == "transfers":
            eq(key, len(s.get("transfers") or []), want)
        elif key == "budget_line":
            cats = [x["category"] for x in (s.get("budget") or {}).get("lines") or []]
            out.append((key, want in cats, f"lines {cats}"))
        elif key == "route":
            eq(key, obs.get("nodes"), want)
        elif key == "route_includes":
            miss = [x for x in want if x not in (obs.get("nodes") or [])]
            out.append((key, not miss, f"ran {obs.get('nodes')}"))
        elif key == "route_excludes":
            extra = [x for x in want if x in (obs.get("nodes") or [])]
            out.append((key, not extra, f"ran {obs.get('nodes')}"))
        elif key == "changed_days":
            eq(key, ((s.get("itinerary") or {}).get("last_edit") or {}).get("days"), want)
        elif key == "budget_unchanged":
            before = (obs.get("before") or {}).get("budget") or {}
            eq(key, (s.get("budget") or {}).get("total_usd") == before.get("total_usd"), want)
        else:
            out.append((key, False, "unknown expectation"))
    if "changed_days" in expect and obs.get("before"):
        old = ((obs["before"].get("itinerary") or {}).get("days")) or []
        new = ((s.get("itinerary") or {}).get("days")) or []
        moved = set(expect["changed_days"])
        others_same = [o == n for o, n in zip(old, new) if o.get("day") not in moved]
        out.append(("other_days_unchanged", all(others_same), f"{others_same.count(False)} other days changed"))
    return out


def quality_checks(obs: dict[str, Any], live: bool) -> list[Check]:
    """Checks every finished plan should pass, whatever the request."""
    s = obs.get("state") or {}
    if obs.get("status") != "awaiting_review" or not s.get("itinerary"):
        return []
    c, it = _c(s), s["itinerary"]
    days = it.get("days") or []
    # The departure day may legitimately end early ("—" in the evening), so only its title must be set.
    empty = [f"day {d.get('day')} {k}={d.get(k)!r}" for i, d in enumerate(days)
             for k in (("title", "morning", "afternoon", "evening") if i < len(days) - 1 else ("title",))
             if not str(d.get(k) or "").strip(" -—–")]
    out: list[Check] = [
        ("q_day_count", len(days) == c.get("nights", -1) + 1, f"{len(days)} days for {c.get('nights')} nights"),
        ("q_no_empty_slots", not empty, "; ".join(empty)),
    ]
    try:
        start = date.fromisoformat(c["start_date"])
        ok = [d.get("date") for d in days] == [(start + timedelta(days=i)).isoformat() for i in range(len(days))]
    except (KeyError, ValueError):
        ok = False
    out.append(("q_dates_consecutive", ok, "day dates don't follow the trip dates"))
    pins = len(((it.get("map") or {}).get("points")) or [])
    out.append(("q_map_pins", pins >= 3, f"{pins} pins"))
    b = s.get("budget") or {}
    if b.get("lines"):
        total = sum(x["amount"] for x in b["lines"])
        out.append(("q_budget_adds_up", abs(total - b.get("total_usd", 0)) <= 1, f"lines {total} vs total {b.get('total_usd')}"))
    has_flights = bool((s.get("flight_results") or {}).get("options"))
    out.append(("q_flights_only_with_origin", has_flights == bool(s.get("origin_place")),
                f"flights={has_flights}, origin={bool(s.get('origin_place'))}"))
    out.append(("q_packing_list", bool((s.get("packing") or {}).get("groups")), "no packing list"))
    stops = s.get("stops") or []
    if stops:  # multi-city: every day, hotel list and weather day belongs to one of the cities
        names = {x["name"] for x in stops}
        out.append(("q_day_cities", all(d.get("city") in names for d in days),
                    f"{[d.get('city') for d in days]}"))
        by_stop = (s.get("hotel_results") or {}).get("by_stop") or []
        out.append(("q_hotels_per_city", [h["city"] for h in by_stop] == [x["name"] for x in stops],
                    f"hotels for {[h['city'] for h in by_stop]}"))
        out.append(("q_nights_add_up", sum(x["nights"] for x in stops) == c.get("nights"),
                    f"{[x['nights'] for x in stops]} vs {c.get('nights')}"))
    out.append(("q_money_info", bool((s.get("money") or {}).get("rates")), "no currency info"))
    if live:
        middle = days[1:-1] or days
        bold = sum(1 for d in middle if BOLD.search(" ".join(str(d.get(k, "")) for k in ("morning", "afternoon", "evening"))))
        out.append(("q_named_places", bold == len(middle), f"{bold}/{len(middle)} middle days name a place in bold"))
        bad = [d["title"] for d in days if WEATHER_WORDS.search(d.get("title") or "")]
        out.append(("q_titles_without_weather", not bad, f"{bad}"))
        out.append(("q_speed", (obs.get("seconds") or 0) <= 30, f"{obs.get('seconds', 0):.1f}s to the review step"))
    return out
