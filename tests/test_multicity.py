"""Multi-city trips: stops vs day trips, night splits, dates, transfers and city-safe edits."""
from tripmate import editing, multicity as mc

ROME = {"name": "Rome", "country": "Italy", "latitude": 41.89, "longitude": 12.49, "feature": "PPLC"}
FLORENCE = {"name": "Florence", "country": "Italy", "latitude": 43.77, "longitude": 11.25, "feature": "PPLA"}
VENICE = {"name": "Venice", "country": "Italy", "latitude": 45.44, "longitude": 12.32, "feature": "PPLA"}
TIVOLI = {"name": "Tivoli", "country": "Italy", "latitude": 41.96, "longitude": 12.80, "feature": "PPL"}
VEGAS = {"name": "Las Vegas", "latitude": 36.17, "longitude": -115.14, "feature": "PPLA2"}
ARIZONA = {"name": "Arizona", "latitude": 34.5, "longitude": -111.5, "feature": "ADM1"}
SINGAPORE = {"name": "Singapore", "latitude": 1.29, "longitude": 103.85, "feature": "PPLC"}
BALI = {"name": "Bali", "latitude": -8.4, "longitude": 115.2, "feature": "ADM1"}


def test_parse_night_splits():
    assert mc.parse_stop_nights("3 nights in Tokyo and 2 in Kyoto from Seattle") == {"Tokyo": 3, "Kyoto": 2}
    assert mc.parse_stop_nights("Tokyo for 4 nights and Osaka for 2 nights") == {"Tokyo": 4, "Osaka": 2}
    assert mc.parse_stop_nights("3 nights in New York and 2 in Washington") == {"New York": 3, "Washington": 2}
    assert mc.parse_stop_nights("5 nights in Lisbon") == {}  # one city is not a split
    assert mc.parse_stop_nights("2 in Kyoto") == {}


def test_stops_versus_day_trips():
    stops, trips = mc.classify(ROME, [("Florence", FLORENCE), ("Tivoli", TIVOLI), ("Atlantis", None)])
    assert [s["name"] for s in stops] == ["Florence"] and trips == ["Tivoli", "Atlantis"]
    assert mc.classify(VEGAS, [("Arizona", ARIZONA)]) == ([], ["Arizona"])  # a nearby region: day trip
    assert [s["name"] for s in mc.classify(SINGAPORE, [("Bali", BALI)])[0]] == ["Bali"]  # too far for a day trip


def test_split_nights():
    assert mc.split_nights(7, ["Rome", "Florence", "Venice"], {}) == [3, 2, 2]
    assert mc.split_nights(5, ["Tokyo", "Kyoto"], {"Tokyo": 3, "Kyoto": 2}) == [3, 2]
    assert mc.split_nights(7, ["Rome", "Florence", "Venice"], {"rome": 4}) == [4, 2, 1]
    assert mc.split_nights(4, ["Tokyo", "Kyoto"], {"Tokyo": 3, "Kyoto": 2}) == [2, 2]  # stated split no longer fits


def test_stop_dates_and_city_for_each_day():
    stops = mc.build_stops([ROME, FLORENCE, VENICE], [3, 2, 2], "2027-03-01")
    assert [(s["start_date"], s["end_date"]) for s in stops] == [
        ("2027-03-01", "2027-03-04"), ("2027-03-04", "2027-03-06"), ("2027-03-06", "2027-03-08")]
    assert [mc.city_on(stops, f"2027-03-0{d}") for d in range(1, 9)] == [
        "Rome", "Rome", "Rome", "Florence", "Florence", "Venice", "Venice", "Venice"]


def test_transfers_by_distance():
    stops = mc.build_stops([ROME, FLORENCE, TIVOLI, SINGAPORE], [2, 2, 1, 1], "2027-03-01")
    legs = mc.transfers(stops, travelers=2)
    assert [t["mode"] for t in legs] == ["Train", "Train", "Flight"]
    assert legs[0]["date"] == "2027-03-03" and legs[0]["cost_total"] == 2 * legs[0]["cost_per_person"]


def test_plan_stops_caps_and_notes():
    geo = {"florence": FLORENCE, "venice": VENICE}
    c = {"extra_destinations": ["Florence", "Venice"], "nights": 2, "start_date": "2027-03-01"}
    stops, trips, note = mc.plan_stops(ROME, c, [], lambda n: geo.get(n.lower()))
    assert [s["name"] for s in stops] == ["Rome", "Florence"] and "Not enough nights for Venice" in note
    assert mc.plan_stops(ROME, {**c, "extra_destinations": []}, [], geo.get) == ([], [], None)


def test_edits_stay_within_a_city():
    days = [{"day": i, "date": f"2027-03-0{i}", "city": city, "title": f"T{i}", "morning": "m", "afternoon": "a",
             "evening": "e", "tip": ""} for i, city in enumerate(["Rome", "Rome", "Rome", "Rome", "Florence", "Florence"], 1)]
    out, changed, msg = editing.apply_day_op(days, {"op": "swap", "a": 2, "b": 5})
    assert changed == [] and out == days and "Rome" in msg and "Florence" in msg
    out, changed, _ = editing.apply_day_op(days, {"op": "swap", "a": 2, "b": 3})
    assert changed == [2, 3] and out[1]["title"] == "T3" and out[1]["city"] == "Rome"
    _, changed, msg = editing.apply_day_op(days, {"op": "move", "from": 4, "to": 5})
    assert changed == [] and ("another city" in msg or "can't" in msg)


def test_regions_the_geocoder_turns_into_far_away_towns_stay_day_trips():
    honduras = {"name": "Arizona", "country": "Honduras", "latitude": 15.6, "longitude": -87.3, "feature": "PPL",
                "population": 25320}
    london = {"name": "London", "country": "United Kingdom", "latitude": 51.5, "longitude": -0.13, "feature": "PPLC",
              "population": 8961989}
    positano = {"name": "Positano", "country": "Italy", "latitude": 40.63, "longitude": 14.48, "feature": "PPL",
                "population": 3900}
    geo = {"arizona": honduras, "arizona, united states": honduras, "london": london,
           "london, france": london, "positano, italy": positano, "positano": positano}
    look = lambda n: geo.get(n.lower())  # noqa: E731
    vegas = {**VEGAS, "country": "United States"}
    stops, trips, _ = mc.plan_stops(vegas, {"extra_destinations": ["Arizona"], "nights": 4,
                                            "start_date": "2027-03-01"}, [], look)
    assert stops == [] and trips == ["Arizona"]
    paris = {"name": "Paris", "country": "France", "latitude": 48.86, "longitude": 2.35, "feature": "PPLC"}
    stops, _, _ = mc.plan_stops(paris, {"extra_destinations": ["London"], "nights": 4, "start_date": "2027-03-01"}, [], look)
    assert [x["name"] for x in stops] == ["Paris", "London"]  # another country, but a major city
    stops, _, _ = mc.plan_stops(ROME, {"extra_destinations": ["Positano"], "nights": 4, "start_date": "2027-03-01"}, [], look)
    assert [x["name"] for x in stops] == ["Rome", "Positano"]  # small town, same country
    hamlet = {"name": "Bavaria", "country": "Italy", "latitude": 44.0, "longitude": 11.0, "feature": "PPL", "population": 0}
    stops, trips, _ = mc.plan_stops(ROME, {"extra_destinations": ["Bavaria"], "nights": 4, "start_date": "2027-03-01"},
                                    [], lambda n: hamlet)
    assert stops == [] and trips == ["Bavaria"]  # same-country name clash with no population: not a stop
