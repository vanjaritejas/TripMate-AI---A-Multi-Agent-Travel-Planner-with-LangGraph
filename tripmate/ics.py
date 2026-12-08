"""Export an approved plan as an iCalendar (.ics) file: one all-day event per itinerary day."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

BOLD = re.compile(r"\*\*([^*]+?)\*\*")


def _text(value: Any) -> str:
    """Plain text with iCalendar escaping (RFC 5545 §3.3.11)."""
    s = BOLD.sub(r"\1", str(value or "")).strip()
    s = s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return s.replace("\r\n", "\n").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Wrap a content line at 75 octets, continuation lines start with a space."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode()
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode())
            cur = b""
        cur += b
    out.append(cur.decode())
    return "\r\n ".join(out)


def build_trip_ics(state: dict[str, Any], uid_base: str = "trip", url: str | None = None) -> str:
    itinerary = state.get("itinerary") or {}
    place = state.get("destination_place") or {}
    city = place.get("name") or "Trip"
    where = ", ".join(x for x in (place.get("name"), place.get("country")) if x)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TripMate AI//Trip plan//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{_text('TripMate: ' + city)}"]
    for d in itinerary.get("days") or []:
        try:
            day = date.fromisoformat(str(d.get("date")))
        except ValueError:
            continue
        parts = [f"{label}: {_text(d.get(key))}" for label, key in
                 (("Morning", "morning"), ("Afternoon", "afternoon"), ("Evening", "evening"), ("Tip", "tip"))
                 if d.get(key)]
        if url:
            parts.append(f"Full plan: {_text(url)}")
        lines += ["BEGIN:VEVENT", f"UID:{uid_base}-day{d.get('day')}@tripmate-ai", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}",
                  "SUMMARY:" + _text(f"{city} · Day {d.get('day')}: {d.get('title', '')}"),
                  "DESCRIPTION:" + "\\n".join(parts),
                  "TRANSP:TRANSPARENT"]
        if where:
            lines.append(f"LOCATION:{_text(where)}")
        if url:
            lines.append(f"URL:{url}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"
