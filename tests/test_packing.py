"""Packing list rules: weather, plans and destination drive the items."""
from tripmate.packing import packing_list


def day(n, text=""):
    return {"day": n, "date": f"2027-03-{9 + n:02d}", "title": text, "morning": "", "afternoon": "", "evening": ""}


def wx(tmin, tmax, rain=0.0, code=1):
    return {"date": "2027-03-10", "temp_min_c": tmin, "temp_max_c": tmax, "precip_mm": rain, "code": code}


def items(result):
    return {g["title"]: " | ".join(x["item"] for x in g["items"]) for g in result["groups"]}


BASE = {"constraints": {"nights": 4, "travelers": 2},
        "origin_place": {"country": "United States"}, "destination_place": {"name": "Rome", "country": "Italy"}}


def test_cool_rainy_trip_abroad():
    state = {**BASE, "weather": {"kind": "seasonal", "days": [wx(7, 18, 2), wx(8, 17, 12), wx(6, 16)]},
             "itinerary": {"days": [day(1, "St. Peter's Basilica"), day(2, "Colosseum")]}}
    got = items(packing_list(state))
    assert "Warm jacket" in got["Weather"] and "umbrella" in got["Weather"]
    assert "Water-resistant shoes" in got["Weather"]  # 2 of 3 days wet
    assert "cover shoulders" in got["For your plans"]
    assert "Passport" in got["Essentials"] and "type C/F/L" in got["Essentials"]
    assert "5 tops" in got["Clothes"]


def test_hot_beach_trip_at_home_has_no_passport():
    state = {**BASE, "destination_place": {"name": "Miami", "country": "United States"},
             "weather": {"kind": "forecast", "days": [wx(24, 32), wx(25, 33)]},
             "itinerary": {"days": [day(1, "Beach day and snorkel"), day(2, "Hike the trail")]}}
    got = items(packing_list(state))
    assert "Sunscreen" in got["Weather"] and "water bottle" in got["Weather"]
    assert "umbrella" not in got["Weather"]
    assert "Swimwear" in got["For your plans"] and "Hiking shoes" in got["For your plans"]
    assert "Passport" not in got["Essentials"] and "adapter" not in got["Essentials"]


def test_cold_snow_and_long_trip():
    state = {**BASE, "constraints": {"nights": 10, "travelers": 1},
             "weather": {"days": [wx(-6, 1, 3, code=73)]}, "itinerary": {"days": [day(1)]}}
    got = items(packing_list(state))
    assert "Warm coat" in got["Weather"] and "boots" in got["Weather"]
    assert "7 tops" in got["Clothes"] and "laundry" in str(packing_list(state)["groups"])


def test_no_weather_and_no_plan():
    state = {**BASE, "weather": {"available": False, "days": []}, "itinerary": {"days": [day(1)]}}
    res = packing_list(state)
    assert "unavailable" in res["basis"] and "Weather" not in items(res)
    assert packing_list({**BASE}) is None


def test_unknown_country_gets_universal_adapter():
    state = {**BASE, "destination_place": {"country": "Nepal"}, "itinerary": {"days": [day(1)]}}
    assert "Universal plug adapter" in items(packing_list(state))["Essentials"]
