"""Calendar export: one all-day event per day, valid escaping and line folding."""
from tripmate.ics import build_trip_ics

STATE = {
    "destination_place": {"name": "Rome", "country": "Italy"},
    "itinerary": {"days": [
        {"day": 1, "date": "2027-03-01", "title": "Ancient Rome", "morning": "**Colosseum**, then the Forum",
         "afternoon": "Palatine Hill; gelato", "evening": "Dinner in Monti", "tip": "Book tickets online."},
        {"day": 2, "date": "2027-03-02", "title": "Vatican " + "x" * 120, "morning": "Vatican Museums",
         "afternoon": "St Peter's", "evening": "Trastevere", "tip": ""},
        {"day": 3, "date": "not a date", "title": "Bad", "morning": "", "afternoon": "", "evening": ""},
    ]},
}


def unfold(ics):
    return ics.replace("\r\n ", "")


def test_one_event_per_valid_day():
    ics = build_trip_ics(STATE, uid_base="t1", url="https://example.com/trip/t1")
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert ics.count("BEGIN:VEVENT") == 2
    flat = unfold(ics)
    assert "DTSTART;VALUE=DATE:20270301" in flat and "DTEND;VALUE=DATE:20270302" in flat
    assert "UID:t1-day1@tripmate-ai" in flat and "LOCATION:Rome\\, Italy" in flat
    assert "URL:https://example.com/trip/t1" in flat


def test_escaping_and_bold_removed():
    flat = unfold(build_trip_ics(STATE))
    assert "Morning: Colosseum\\, then the Forum" in flat
    assert r"Palatine Hill\; gelato" in flat
    assert "**" not in flat


def test_lines_folded_to_75_octets():
    ics = build_trip_ics(STATE)
    assert all(len(line.encode()) <= 75 for line in ics.split("\r\n"))
    assert "Vatican " + "x" * 120 in unfold(ics)


def test_no_itinerary_gives_empty_calendar():
    ics = build_trip_ics({})
    assert "BEGIN:VEVENT" not in ics and "END:VCALENDAR" in ics
