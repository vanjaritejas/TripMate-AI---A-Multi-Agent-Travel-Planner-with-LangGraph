"""Day-level edits: which requests count, and swaps/moves that keep dates in place."""
from tripmate import editing

DAYS = [{"day": i, "date": f"2027-03-{9 + i:02d}", "title": t, "morning": t + " am", "afternoon": "x", "evening": "y",
         "tip": tip} for i, t, tip in [(1, "Arrive", ""), (2, "Old town walk", "Rain expected — indoor sights scheduled."),
                                       (3, "Museums", ""), (4, "Beach", ""), (5, "Depart", "")]]
WET = [{"date": "2027-03-12", "precip_mm": 9}]  # day 3's date


def test_requests_that_are_day_edits():
    for q in ["swap day 2 and 3", "switch days 2 and 4", "move day 4 to day 2", "make day 3 more relaxed",
              "add a beach day", "add a day trip to Sintra", "remove the Colosseum",
              "replace the museum on the second day with a food tour", "on the last day add a cooking class"]:
        assert editing.is_day_edit(q, 5), q
    for q in ["cheaper hotel", "add a day", "make it 7 days", "change my budget to $800", "fly nonstop",
              "more relaxed pace", "skip the flights", "day 2 is too expensive, cheaper hotel"]:
        assert not editing.is_day_edit(q, 5), q


def test_day_refs_and_ordinals():
    assert editing.day_refs("days 2 and 3", 5) == [2, 3]
    assert editing.day_refs("the second day and the last day", 5) == [2, 5]
    assert editing.day_refs("day two to four", 5) == [2, 3, 4]
    assert editing.day_refs("day 9", 5) == []


def test_parse_moves():
    assert editing.parse_day_op("swap day 2 with day 4", 5) == {"op": "swap", "a": 2, "b": 4}
    assert editing.parse_day_op("move day 4 to day 2", 5) == {"op": "move", "from": 4, "to": 2}
    assert editing.parse_day_op("put day 2 after day 4", 5) == {"op": "move", "from": 2, "to": 4}
    assert editing.parse_day_op("put day 4 before day 2", 5) == {"op": "move", "from": 4, "to": 2}
    assert editing.parse_day_op("add a beach day", 5) is None


def test_swap_keeps_dates_and_moves_weather_notes():
    days, changed, summary = editing.apply_day_op(DAYS, {"op": "swap", "a": 2, "b": 4}, WET)
    assert changed == [2, 4] and summary == "Swapped day 2 and day 4."
    assert [d["title"] for d in days] == ["Arrive", "Beach", "Museums", "Old town walk", "Depart"]
    assert [d["date"] for d in days] == [d["date"] for d in DAYS] and [d["day"] for d in days] == [1, 2, 3, 4, 5]
    assert days[3]["tip"] == ""  # the old rain note belonged to day 2's date, not the walk


def test_move_shifts_days_and_warns_about_rain():
    days, changed, _ = editing.apply_day_op(DAYS, {"op": "move", "from": 4, "to": 2}, WET)
    assert [d["title"] for d in days] == ["Arrive", "Beach", "Old town walk", "Museums", "Depart"]
    assert changed == [2, 3, 4]
    assert "Rain is likely" in days[2]["tip"]  # the walk now falls on the wet date


def test_arrival_and_departure_stay_put():
    days, changed, summary = editing.apply_day_op(DAYS, {"op": "swap", "a": 1, "b": 3})
    assert days == DAYS and changed == [] and "arrival" in summary
    _, changed, summary = editing.apply_day_op(DAYS, {"op": "swap", "a": 2, "b": 9})
    assert changed == [] and "5 days" in summary


def test_merge_only_allowed_days():
    edited = [{"day": 3, "title": "Beach day", "morning": "**Praia**", "afternoon": "a", "evening": "b", "tip": ""},
              {"day": 1, "title": "Sneaky change", "morning": "m", "afternoon": "a", "evening": "b"}]
    days, changed = editing.merge_days(DAYS, edited, allowed=[2, 3, 4])
    assert changed == [3] and days[2]["title"] == "Beach day" and days[2]["date"] == DAYS[2]["date"]
    assert days[0] == DAYS[0]


def test_weather_labels_in_titles_stay_with_the_date():
    days = [dict(d) for d in DAYS]
    days[1]["title"] = "Hidden Gems & Indoor Museums (Light Drizzle)"
    days[3]["title"] = "Ancient Rome (Colosseum & Forum)"
    out, changed, _ = editing.apply_day_op(days, {"op": "swap", "a": 2, "b": 4})
    assert out[3]["title"] == "Hidden Gems & Indoor Museums"  # label dropped: it described day 2's date
    assert out[1]["title"] == "Ancient Rome (Colosseum & Forum)"  # ordinary brackets kept
    assert out[2]["title"] == days[2]["title"]  # untouched day unchanged


def test_leading_weather_labels_are_dropped_too():
    for title, clean in [("Light Drizzle Day – Indoor & Gardens", "Indoor & Gardens"),
                         ("Rainy day: Museums", "Museums"), ("Hot – Beach & Gelato", "Beach & Gelato"),
                         ("Cold Morning - Vatican", "Vatican"),
                         ("Hot springs and Onsen", "Hot springs and Onsen"),  # no dash: not a label
                         ("Snowdonia day trip", "Snowdonia day trip"),
                         ("Rainy Day Museums & Hidden Gems", "Museums & Hidden Gems"),
                         ("Sunny day trip to Ostia", "Sunny day trip to Ostia"),
                         ("Rainy day", "Rainy day")]:
        assert editing.WEATHER_LABEL.sub("", title).strip() == clean, title


def test_moved_days_get_their_new_dates_weather_in_the_tip():
    days = [dict(d) for d in DAYS]
    days[1]["tip"] = "Weather: Overcast (8 °C). Book the tower online."
    days[3]["tip"] = "Light rain (18 °C) – keep the umbrella handy; the interior is covered"
    weather = [{"date": d["date"], "condition": c, "temp_min_c": lo, "temp_max_c": hi, "precip_mm": mm}
               for d, (c, lo, hi, mm) in zip(DAYS, [("Clear sky", 6, 15, 0), ("Light rain", 8, 16, 4),
                                                   ("Overcast", 7, 14, 0), ("Mainly clear", 9, 18, 0),
                                                   ("Drizzle", 8, 15, 1)])]
    out, _, _ = editing.apply_day_op(days, {"op": "swap", "a": 2, "b": 4}, weather)
    # day 2's date is wet and the moved-in activities are outdoors ("Beach")
    assert out[1]["tip"] == ("Weather: Light rain, 8–16 °C. Rain is likely on this date — keep an indoor backup. "
                             "The interior is covered.")
    assert out[3]["tip"] == "Weather: Mainly clear, 9–18 °C. Book the tower online."
    assert out[2]["tip"] == days[2]["tip"]  # untouched day unchanged
