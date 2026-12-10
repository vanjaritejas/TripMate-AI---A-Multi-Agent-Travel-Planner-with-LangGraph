"""Day-level plan edits: change only the days a request is about, instead of re-planning the whole trip.

Swaps and moves are applied by rules (instant, no model call). Other day edits ("add a beach day",
"replace the museum on day 2 with a food tour") are sent to the model with only those days in play.
"""
from __future__ import annotations

import re
from typing import Any, Optional

ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
            "ninth": 9, "tenth": 10}
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
           "ten": 10}
TRIP_LEVEL = re.compile(r"\b(flights?|fly|airline|hotel|room|budget|cheap\w*|expensive|price|cost|nights?|dates?|"
                        r"travell?ers?|people|adults|kids|week|longer|shorter|extend|month|origin|destination)\b",
                        re.I)
# Tip sentences about the weather describe the date, not the activities.
WEATHER_TALK = re.compile(r"\b(?:rain\w*|drizzl\w*|showers?|storm\w*|thunder\w*|snow\w*|sun|sunny|sunshine|clear|"
                          r"overcast|cloud\w*|fog\w*|mist\w*|wet|dry|umbrella|weather|forecast|heat\w*|hot|cold|"
                          r"chilly|warm|humid\w*|wind\w*|breez\w*|skies|temperatures?)\b|°", re.I)
# A weather label in a title, e.g. "(Light Drizzle)", "[Rainy Day]", " – rainy day", "Light Drizzle Day – ",
# "Rainy Day Museums". The planner is told to keep weather out of titles; this catches older plans.
# It describes the date, so it is dropped when the day's activities move to another date.
WEATHER_LABEL = re.compile(r"\s*(?:[(\[][^)\]]*\b(?:rain\w*|drizzle|showers?|storm\w*|thunder\w*|snow\w*|sunny|sunshine|"
                           r"wet|hot|heat\w*|cold|chilly|fog\w*|cloud\w*|overcast|weather|forecast)\b[^)\]]*[)\]]|"
                           r"\s[-–—:]\s*(?:rainy|wet|sunny|hot|cold|snowy)(?:\s+day)?\s*$|"
                           r"^(?:light\s+|heavy\s+)?(?:rain\w*|drizzl\w*|showers?|storm\w*|snow\w*|sunny|wet|hot|cold|"
                           r"chilly|foggy|cloudy|overcast)(?:\s+(?:day|morning|weather))?\s*[-–—:]\s*|"
                           r"^(?:rainy|wet|drizzly|snowy|stormy|sunny)\s+day\s+(?!trip\b)(?=\S))", re.I)
INDOOR = re.compile(r"museum|gallery|church|basilica|cathedral|palace|market|indoor|class|spa|aquarium|theat", re.I)


def normalise(text: str, n_days: int) -> str:
    """'the second day' -> 'day 2', 'day two' -> 'day 2', 'last day' -> 'day N'."""
    t = text.lower()
    t = re.sub(r"\b(?:the\s+)?(last|final)\s+day\b", f"day {n_days}", t)
    t = re.sub(r"\b(?:the\s+)?(" + "|".join(ORDINALS) + r")\s+day\b", lambda m: f"day {ORDINALS[m.group(1)]}", t)
    t = re.sub(r"\b(" + "|".join(NUMBERS) + r")\b", lambda m: str(NUMBERS[m.group(1)]), t)
    t = re.sub(r"\b(\d+)(st|nd|rd|th)\s+day\b", r"day \1", t)
    return t


def day_refs(text: str, n_days: int) -> list[int]:
    """Day numbers a request mentions, e.g. 'days 2 and 3' -> [2, 3]."""
    t = normalise(text, n_days)
    found: list[int] = []
    for m in re.finditer(r"\bdays?\s+(\d+(?:\s*(?:,|and|&|or|-|to)\s*\d+)*)", t):
        nums = [int(x) for x in re.findall(r"\d+", m.group(1))]
        if re.search(r"\d\s*(?:-|to)\s*\d", m.group(1)) and len(nums) == 2:
            nums = list(range(nums[0], nums[1] + 1))
        found += nums
    return sorted({d for d in found if 1 <= d <= n_days})


def parse_day_op(text: str, n_days: int) -> Optional[dict[str, Any]]:
    """Swap or move days, e.g. 'swap day 2 and 3', 'move day 4 to day 2', 'put day 3 before day 2'."""
    t = normalise(text, n_days)
    m = re.search(r"\b(?:swap|switch|exchange|flip|trade)\s+(?:the\s+)?(?:days?\s*)?(\d+)\s*(?:and|with|&|,|for)\s*"
                  r"(?:day\s*)?(\d+)", t)
    if m:
        return {"op": "swap", "a": int(m.group(1)), "b": int(m.group(2))}
    m = re.search(r"\b(?:move|put|shift)\s+day\s*(\d+)\s+(to|before|after)\s+(?:day\s*)?(\d+)", t)
    if m:
        src, where, dst = int(m.group(1)), m.group(2), int(m.group(3))
        if where == "before":
            dst = dst if src > dst else dst - 1
        elif where == "after":
            dst = dst + 1 if src > dst else dst
        return {"op": "move", "from": src, "to": dst}
    return None


def is_day_edit(text: str, n_days: int) -> bool:
    """True when the request only changes what happens on some days, not the trip itself."""
    if parse_day_op(text, n_days):
        return True
    if TRIP_LEVEL.search(text):
        return False
    t = normalise(text, n_days)
    return bool(day_refs(text, n_days)
                or re.search(r"\badd\s+(?:a|an)\s+(?:[a-z'-]+\s+){1,3}day\b", t)
                or re.search(r"\bday[\s-]?trip\b", t)
                or re.search(r"\b(?:remove|skip|drop|cut|replace)\b", t))


def _strip_weather(tip: str) -> str:
    """Drop the sentences of a tip that talk about the weather; keep the rest."""
    parts = re.split(r"(?<=[.!?])\s+|\s*;\s*", tip or "")
    kept = [p.strip() for p in parts if p.strip() and not WEATHER_TALK.search(p)]
    return " ".join(k[0].upper() + k[1:] + ("" if k[-1] in ".!?" else ".") for k in kept)


def weather_line(w: Optional[dict[str, Any]]) -> str:
    """'Weather: Light rain, 8–16 °C.' for one day of the weather agent's data."""
    if not w or w.get("temp_max_c") is None:
        return ""
    return f"Weather: {w.get('condition') or 'Mixed'}, {w['temp_min_c']:.0f}–{w['temp_max_c']:.0f} °C."


def _wet(day_weather: Optional[dict[str, Any]]) -> bool:
    return bool(day_weather and ((day_weather.get("precip_mm") or 0) >= 3 or (day_weather.get("precip_prob") or 0) >= 60))


def apply_day_op(days: list[dict[str, Any]], op: dict[str, Any],
                 weather_days: list[dict[str, Any]] | None = None) -> tuple[list[dict[str, Any]], list[int], str]:
    """Return (new days, changed day numbers, summary). Day numbers and dates stay with their positions."""
    n = len(days)
    picks = [op["a"], op["b"]] if op["op"] == "swap" else [op["from"], op["to"]]
    if any(not 1 <= p <= n for p in picks):
        return days, [], f"This plan has {n} days, so I couldn't find day {max(picks)}. Nothing was changed."
    if len(set(picks)) == 1:
        return days, [], "Those are the same day, so nothing was changed."
    span = range(min(picks), max(picks) + 1) if op["op"] == "move" else picks
    cities = {days[i - 1].get("city") for i in span}
    if len(cities) > 1 and None not in cities:  # multi-city trips: a day can't move to another city's nights
        a, b = days[picks[0] - 1].get("city"), days[picks[1] - 1].get("city")
        return days, [], (f"Day {picks[0]} is in {a} and day {picks[1]} in {b}, so they can't be "
                          f"{'swapped' if op['op'] == 'swap' else 'moved'}. Try days within the same city."
                          if a != b else f"Moving day {picks[0]} would cross into another city. "
                                         "Try days within the same city.")
    if 1 in picks or n in picks:
        return days, [], (f"Day 1 is your arrival and day {n} your departure, so they stay in place. "
                          f"Try moving days 2–{n - 1} instead." if n > 3 else
                          "This trip is too short to rearrange: the first and last days are travel days.")
    content = [{k: v for k, v in d.items() if k not in ("day", "date", "city")} for d in days]
    if op["op"] == "swap":
        a, b = op["a"] - 1, op["b"] - 1
        content[a], content[b] = content[b], content[a]
        changed = sorted([a + 1, b + 1])
        summary = f"Swapped day {op['a']} and day {op['b']}."
    else:
        src, dst = op["from"] - 1, op["to"] - 1
        content.insert(dst, content.pop(src))
        changed = list(range(min(src, dst) + 1, max(src, dst) + 2))
        summary = f"Moved day {op['from']} to day {op['to']}" + (
            f"; days {changed[0]}–{changed[-1]} shifted to make room." if len(changed) > 2 else ".")
    by_date = {w["date"]: w for w in weather_days or []}
    out = []
    for i, d in enumerate(days):
        new = {"day": d["day"], "date": d["date"], **({"city": d["city"]} if d.get("city") else {}), **content[i]}
        if i + 1 in changed:  # weather notes belong to the date, not the activities
            new["title"] = WEATHER_LABEL.sub("", new.get("title") or "").strip() or new.get("title")
            w = by_date.get(d["date"])
            text = " ".join(str(new.get(k, "")) for k in ("title", "morning", "afternoon", "evening"))
            parts = [weather_line(w)]
            if _wet(w) and not INDOOR.search(text):
                parts.append("Rain is likely on this date — keep an indoor backup.")
            parts.append(_strip_weather(new.get("tip") or ""))
            new["tip"] = " ".join(p for p in parts if p)
        out.append(new)
    return out, changed, summary


def merge_days(days: list[dict[str, Any]], edited: list[dict[str, Any]], allowed: list[int]) -> tuple[list, list]:
    """Replace only the allowed days with the model's versions; keep day numbers and dates."""
    by_num = {d["day"]: d for d in days}
    changed = []
    for e in edited:
        num = int(e.get("day") or 0)
        if num in by_num and num in allowed:
            old = by_num[num]
            new = {**old, **{k: e[k] for k in ("title", "morning", "afternoon", "evening", "tip") if e.get(k) is not None}}
            if new != old:
                by_num[num] = new
                changed.append(num)
    return [by_num[d["day"]] for d in days], sorted(changed)
