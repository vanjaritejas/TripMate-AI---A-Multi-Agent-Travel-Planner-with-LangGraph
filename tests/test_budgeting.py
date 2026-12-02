from datetime import date

import pytest

from tripmate import budgeting
from tripmate.parsing import parse_request

LISBON = {"name": "Lisbon", "country": "Portugal", "latitude": 38.72, "longitude": -9.14}
BOSTON = {"name": "Boston", "country": "United States", "latitude": 42.36, "longitude": -71.06}
C = {"start_date": "2027-03-10", "nights": 4, "travelers": 2, "hotel_style": "mid", "pace": "balanced",
     "budget_total": 100, "currency": "USD", "interests": ["food"]}


def test_hundred_dollars_stops_with_options():
    check = budgeting.precheck(C, LISBON, BOSTON, 100, 1.0)
    assert check and "too low" in check["reason"] and check["cheapest_usd"] > 1000
    labels = [o["label"] for o in check["options"]]
    assert "Skip the flights" in labels and any(l.startswith("Budget of about") for l in labels)


def test_reasonable_budget_passes():
    assert budgeting.precheck({**C, "budget_total": 3000}, LISBON, BOSTON, 3000, 1.0) is None


@pytest.mark.parametrize("total,limit,status", [
    (800, 1000, "within"), (950, 1000, "tight"), (1080, 1000, "slightly_over"),
    (1250, 1000, "over"), (1390, 1000, "over"), (1500, 1000, "far_over"),
])
def test_over_budget_tiers(total, limit, status):
    assert budgeting.over_budget_tier(total, limit)[0] == status


def test_option_queries_parse_back():
    for o in budgeting.alternatives(C, LISBON, BOSTON, 900, 1.0):
        c = parse_request(o["query"], date(2026, 12, 1))
        assert c["destination"] == "Lisbon" and c["start_date"] == "2027-03-10" and c["travelers"] == 2
        if o["label"] == "Skip the flights":
            assert c["origin"] is None
        else:
            assert c["origin"] == "Boston"


def test_unaffordable_option_gets_a_runnable_budget():
    skip = next(o for o in budgeting.alternatives(C, LISBON, BOSTON, 100, 1.0) if o["label"] == "Skip the flights")
    c = parse_request(skip["query"], date(2026, 12, 1))
    assert c["origin"] is None and c["budget_total"] >= 500
    assert budgeting.precheck({**C, "budget_total": c["budget_total"]}, LISBON, None, c["budget_total"], 1.0) is None
