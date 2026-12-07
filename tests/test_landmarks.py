from tripmate.mapping import day_map
from tripmate.tools import landmarks
from tripmate.tools.landmarks import landmark_points, named_places

ROME = {"name": "Rome", "country": "Italy", "latitude": 41.89, "longitude": 12.49}
DAYS = [
    {"day": 1, "title": "Arrival", "morning": "Check in at **Hotel Principe Amedeo**", "afternoon": "", "evening": "**Dinner:** pasta"},
    {"day": 2, "title": "Ancient Rome", "morning": "**Colosseum**, **Roman Forum** and **Palatine Hill**",
     "afternoon": "Lunch at **Trattoria al 19**", "evening": "Back to the **colosseum** at night", "tip": ""},
    {"day": 3, "title": "Vatican", "morning": "**Vatican Museums** then **Pantheon**", "afternoon": "", "evening": ""},
]

# What Wikipedia returns: normalisation, a redirect, a disambiguation page without coordinates,
# a same-name page on another continent, and a restaurant with no page.
FAKE = {"query": {
    "normalized": [{"from": "Pantheon, Rome", "to": "Pantheon, Rome"}],
    "redirects": [{"from": "Roman Forum", "to": "Forum Romanum"}],
    "pages": {
        "1": {"title": "Colosseum", "coordinates": [{"lat": 41.8902, "lon": 12.4922}], "description": "Amphitheatre",
              "fullurl": "https://en.wikipedia.org/wiki/Colosseum"},
        "2": {"title": "Forum Romanum", "coordinates": [{"lat": 41.8925, "lon": 12.4853}], "fullurl": "u2"},
        "3": {"title": "Pantheon", "description": "disambiguation page"},
        "4": {"title": "Pantheon, Rome", "coordinates": [{"lat": 41.8986, "lon": 12.4768}], "fullurl": "u4"},
        "5": {"title": "Palatine Hill", "coordinates": [{"lat": 41.8894, "lon": 12.4875}], "fullurl": "u5"},
        "6": {"title": "Vatican Museums", "coordinates": [{"lat": 41.9065, "lon": 12.4536}], "fullurl": "u6"},
        "7": {"title": "Hotel Principe Amedeo", "coordinates": [{"lat": 40.7, "lon": -74.0}], "fullurl": "far"},
        "-1": {"title": "Trattoria al 19", "missing": ""},
    }}}


def test_named_places_first_day_and_skips_labels():
    names = named_places(DAYS)
    assert ("Colosseum", 2) in names and ("Pantheon", 3) in names
    assert not any(n.lower().startswith("dinner") for n, _ in names)
    assert sum(n.lower() == "colosseum" for n, _ in names) == 1  # case-insensitive de-duplication


def test_landmark_points_resolve_redirects_variants_and_distance(monkeypatch):
    landmarks._lookup.cache_clear()
    monkeypatch.setattr(landmarks, "get_json", lambda url, params: FAKE)
    pts = {p["name"]: p for p in landmark_points(DAYS, ROME)}
    assert pts["Colosseum"]["day"] == 2 and pts["Colosseum"]["url"].endswith("/Colosseum")
    assert pts["Roman Forum"]["lat"] == 41.8925           # followed the redirect
    assert pts["Pantheon"]["lat"] == 41.8986              # "Pantheon, Rome" variant, not the disambiguation page
    assert "Hotel Principe Amedeo" not in pts             # too far away: a different place with that name
    assert "Trattoria al 19" not in pts                   # no Wikipedia page
    landmarks._lookup.cache_clear()


def test_lookup_failure_gives_no_points(monkeypatch):
    landmarks._lookup.cache_clear()
    monkeypatch.setattr(landmarks, "get_json", lambda url, params: None)
    assert landmark_points(DAYS, ROME) == []
    assert landmark_points([{"day": 1, "morning": "no bold names"}], ROME) == []
    landmarks._lookup.cache_clear()


def test_day_map_puts_landmarks_first_and_drops_duplicate_sights():
    itin = {"days": DAYS, "landmarks": [
        {"name": "Colosseum", "title": "Colosseum", "lat": 41.8902, "lon": 12.4922, "url": "", "description": "", "day": 2}],
        "sights": [{"name": "Colosseum", "lat": 41.8903, "lon": 12.4921},
                   {"name": "Arch of Constantine", "lat": 41.8898, "lon": 12.4906}]}
    pts = day_map(itin, ROME)["points"]
    assert [p["name"] for p in pts] == ["Colosseum", "Arch of Constantine"]
    assert pts[0]["day"] == 2 and pts[1]["day"] is None


def test_many_names_are_looked_up_in_batches_of_50(monkeypatch):
    landmarks._lookup.cache_clear()
    calls = []
    monkeypatch.setattr(landmarks, "get_json", lambda url, params: calls.append(params["titles"].split("|")) or FAKE)
    many = [{"day": 1, "morning": " ".join(f"**Place number {i}**" for i in range(20)) + " **Colosseum**"}]
    pts = landmark_points(many, ROME)
    assert len(calls) == 2 and all(len(c) <= 50 for c in calls)
    assert [p["name"] for p in pts] == ["Colosseum"]  # the 21st name was still looked up
    landmarks._lookup.cache_clear()
