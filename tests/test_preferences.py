"""Preference memory: what is learned from approved trips, and how it fills in new requests."""
from tripmate import preferences as p


def trip(origin=None, **c):
    return {"origin": origin, "constraints": {"travelers": 1, "hotel_style": "mid", "pace": "balanced", **c}}


def test_learns_only_repeated_choices():
    trips = [trip("Boston", travelers=2, hotel_style="budget", interests=["food", "museums"]),
             trip("Boston", travelers=2, hotel_style="budget", pace="relaxed", interests=["food"]),
             trip("New York", travelers=4, hotel_style="luxury", interests=["hiking"])]
    assert p.learn(trips) == {"origin": "Boston", "travelers": 2, "hotel_style": "budget", "interests": ["food"]}
    assert p.describe(p.learn(trips)) == ["from Boston", "2 travellers", "budget hotels", "food"]


def test_one_trip_teaches_only_the_home_city():
    assert p.learn([trip("Boston", travelers=2, hotel_style="luxury", interests=["art"])]) == {"origin": "Boston"}
    assert p.learn([]) == {}
    assert p.learn([trip(), trip()]) == {}  # defaults are not preferences


def test_home_city_is_most_common_newest_wins_ties():
    assert p.learn([trip("Chicago"), trip("Boston"), trip("Boston")])["origin"] == "Boston"
    assert p.learn([trip("Chicago"), trip("Boston")])["origin"] == "Chicago"


def test_fills_only_what_the_request_left_out():
    prefs = {"origin": "Boston", "travelers": 2, "hotel_style": "budget", "pace": "relaxed", "interests": ["food"]}
    c = {"destination": "Lisbon", "travelers": 1, "hotel_style": "mid", "pace": "balanced", "interests": []}
    used = p.apply(c, {}, prefs)
    assert c["origin"] == "Boston" and c["travelers"] == 2 and c["hotel_style"] == "budget" and c["interests"] == ["food"]
    assert used == ["from Boston", "2 travellers", "budget hotels", "relaxed pace", "food"]


def test_request_always_wins():
    prefs = {"origin": "Boston", "travelers": 2, "hotel_style": "budget", "interests": ["food"]}
    c = {"destination": "Paris", "origin": "London", "travelers": 1, "hotel_style": "mid", "interests": ["art"]}
    used = p.apply(c, {"travelers": 1, "hotel_style": "mid"}, prefs)  # "solo trip, mid-range hotel"
    assert c == {"destination": "Paris", "origin": "London", "travelers": 1, "hotel_style": "mid", "interests": ["art"]}
    assert used == []
    c = {"destination": "Boston"}  # no flights from Boston to Boston
    assert p.apply(c, {}, {"origin": "Boston"}) == [] and not c.get("origin")
    assert p.apply({"destination": "Rome"}, {}, None) == []
