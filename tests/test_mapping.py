from tripmate.mapping import day_map

DEST = {"name": "Lisbon", "country": "Portugal", "latitude": 38.72, "longitude": -9.14}
SIGHTS = [
    {"name": "Belém Tower", "lat": 38.69, "lon": -9.21, "url": "https://en.wikipedia.org/wiki/Bel%C3%A9m_Tower"},
    {"name": "Jerónimos Monastery", "lat": 38.69, "lon": -9.20, "url": ""},
    {"name": "Lisbon Cathedral", "lat": 38.71, "lon": -9.13, "url": ""},
    {"name": "São Jorge Castle", "lat": 38.71, "lon": -9.13, "url": ""},
    {"name": "Calouste Gulbenkian Museum", "lat": 38.73, "lon": -9.15, "url": ""},
    {"name": "No coordinates", "lat": None, "lon": None},
]
ITIN = {"sights": SIGHTS, "days": [
    {"day": 1, "title": "Arrival", "morning": "Check in", "afternoon": "Walk up to Sao Jorge Castle",
     "evening": "Fado dinner", "tip": ""},
    {"day": 2, "title": "Belem day", "morning": "Jeronimos Monastery and the Belem Tower",
     "afternoon": "Pasteis de Belem", "evening": "Cathedral area stroll", "tip": ""},
]}


def by_name(m):
    return {p["name"]: p["day"] for p in m["points"]}


def test_sights_matched_to_days_ignoring_accents():
    m = day_map(ITIN, DEST)
    days = by_name(m)
    assert days["São Jorge Castle"] == 1
    assert days["Belém Tower"] == 2 and days["Jerónimos Monastery"] == 2


def test_generic_or_city_words_alone_do_not_match():
    days = by_name(day_map(ITIN, DEST))
    # "Cathedral" alone is generic and "Lisbon" is the city, so this is only a nearby pin.
    assert days["Lisbon Cathedral"] is None
    assert days["Calouste Gulbenkian Museum"] is None


def test_points_sorted_by_day_and_skip_missing_coordinates():
    m = day_map(ITIN, DEST)
    assert [p["day"] for p in m["points"]] == [1, 2, 2, None, None]
    assert "No coordinates" not in by_name(m)
    assert m["center"] == {"lat": 38.72, "lon": -9.14, "name": "Lisbon"}


def test_no_map_without_destination_or_itinerary():
    assert day_map(None, DEST) is None
    assert day_map(ITIN, {"name": "X"}) is None
    assert day_map({"days": []}, DEST)["points"] == []
