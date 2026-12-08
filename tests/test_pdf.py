from tripmate.pdf import _summary_and_tips, build_trip_pdf, clean

FINAL = """# Paris getaway

Spend four relaxed nights in the City of Light with **museums** and long dinners by the Seine.

## Flights
No departure city was given, so flights were not included.

## Before you go
- Buy a Navigo Easy card for the metro.
- Tipping is optional; round up for good service.
1. Pack layers → evenings are cold.
"""

STATE = {
    "constraints": {"start_date": "2026-12-31", "end_date": "2027-01-04", "nights": 4, "travelers": 2,
                    "hotel_style": "mid", "pace": "relaxed", "extra_destinations": ["Versailles"]},
    "destination_place": {"name": "Paris", "country": "France"},
    "assumptions": ["No departure city given — flights skipped."],
    "hotel_results": {"nights": 4, "recommended_index": 0, "options": [
        {"name": "Hôtel Lutetia ★★★★★", "area": "Saint-Germain", "price_per_night": 520, "total": 2080}]},
    "weather": {"summary": "Cold.", "days": [{"date": "2026-12-31", "condition": "Overcast", "temp_max_c": 4,
                                              "temp_min_c": -2, "precip_mm": 0}]},
    "itinerary": {"overview": "Four calm days.", "days": [
        {"day": 1, "date": "2026-12-31", "title": "Arrival & Seine walk", "morning": "Check‑in",
         "afternoon": "Louvre <b>timed</b> entry", "evening": "Dinner \U0001F37D at Le Comptoir", "tip": ""}]},
    "budget": {"lines": [{"category": "Accommodation", "amount": 2080}], "total_usd": 2300, "per_person_usd": 1150,
               "status": "no_budget", "suggestions": []},
    "final_response": FINAL,
}


def test_summary_and_tips_parsed():
    summary, tips = _summary_and_tips(FINAL)
    assert summary.startswith("Spend four relaxed nights")
    assert tips[0].startswith("Buy a Navigo") and len(tips) == 3


def test_clean_escapes_and_drops_unsupported_glyphs():
    out = clean("A <script> & **bold** → \U0001F37D 3–4★")
    assert "&lt;script&gt;" in out and "<b>bold</b>" in out and "-&gt;" in out
    assert "\U0001F37D" not in out and "3–4-star" in out
    assert clean("Lutetia \u2605\u2605\u2605\u2605\u2605") == "Lutetia 5-star"


def test_pdf_builds_without_flights():
    pdf = build_trip_pdf(STATE)
    assert pdf.startswith(b"%PDF") and len(pdf) > 3000


def test_summary_ignores_later_sections():
    md = """# Lisbon trip

## Stay
The Memmo Alfama hotel sits on a quiet lane with river views from the rooftop terrace and pool.

## Before you go
- Book Belem tower tickets online.
"""
    summary, tips = _summary_and_tips(md)
    assert summary == "" and tips == ["Book Belem tower tickets online."]


def test_summary_from_opening_without_title():
    md = "Five easy days of trams, tiles and pastel de nata in Lisbon's oldest neighbourhoods and viewpoints.\n\n## Stay\nHotel text that is long enough to be picked up as a paragraph by mistake."
    assert _summary_and_tips(md)[0].startswith("Five easy days")


def test_pdf_falls_back_to_itinerary_overview():
    state = {**STATE, "final_response": "## Stay\nOnly a hotel paragraph that is long enough to be mistaken for a summary."}
    assert build_trip_pdf(state)[:4] == b"%PDF"


def test_summary_after_bold_label():
    md = ("# Lisbon, Portugal - 4-Day Getaway  \n*January 6 - 9 2027 | 2 travelers*\n\n**Summary**  \n"
          "Enjoy a short, indulgent escape to Lisbon with markets, tasca lunches and world-class museums.\n\n---\n\n"
          "## Stay  \nBoth hotels are centrally located, offering easy access to the sights on your itinerary.")
    assert _summary_and_tips(md)[0].startswith("Enjoy a short, indulgent escape")


def test_pdf_builds_with_packing_list():
    from tripmate.pdf import build_trip_pdf
    state = {"destination_place": {"name": "Rome", "country": "Italy"},
             "constraints": {"start_date": "2027-03-10", "end_date": "2027-03-13", "nights": 3, "travelers": 2},
             "packing": {"basis": "Based on <the> weather & plans.",
                         "groups": [{"title": "Weather", "items": [{"item": "Umbrella", "why": "rain on 3 of 4 days"}]}]}}
    assert build_trip_pdf(state).startswith(b"%PDF")
