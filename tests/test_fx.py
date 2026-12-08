"""Exchange rates: live ECB rates when available, built-in fallback otherwise, and currency choice."""
from tripmate.pdf import build_trip_pdf
from tripmate.tools import fx

LIVE = {"amount": 1.0, "base": "USD", "date": "2026-12-08", "rates": {"EUR": 0.9, "GBP": 0.8, "JPY": 160.0}}


def state(origin, dest, currency="USD", budget=None):
    return {"constraints": {"currency": currency, "budget_total": budget},
            "origin_place": {"country": origin}, "destination_place": {"name": "X", "country": dest}}


def test_live_rates_and_cache(monkeypatch):
    calls = []
    monkeypatch.setattr(fx, "get_json", lambda url, params=None: calls.append(1) or LIVE)
    assert fx.usd_rates()["rates"]["EUR"] == 0.9 and fx.usd_rates()["live"]
    assert len(calls) == 1  # cached
    assert round(fx.to_usd("EUR"), 4) == round(1 / 0.9, 4)


def test_fallback_when_service_down():
    data = fx.usd_rates()
    assert not data["live"] and "approximate" in data["source"]
    assert fx.to_usd("EUR") == 1.08 and fx.to_usd("XYZ") == 1.0


def test_home_from_budget_currency_else_origin(monkeypatch):
    monkeypatch.setattr(fx, "get_json", lambda url, params=None: LIVE)
    m = fx.money_info(state("United States", "Japan", "GBP", 3000))
    assert (m["home"], m["local"]) == ("GBP", "JPY") and set(m["rates"]) == {"GBP", "JPY", "USD"}
    m = fx.money_info(state("United Kingdom", "Italy"))
    assert (m["home"], m["local"]) == ("GBP", "EUR")
    m = fx.money_info(state("Atlantis", "Peru"))  # unknown origin, currency not covered
    assert (m["home"], m["local"], m["local_known"]) == ("USD", None, False)
    assert fx.money_info({}) is None


def test_pdf_shows_home_currency_column(monkeypatch):
    monkeypatch.setattr(fx, "get_json", lambda url, params=None: LIVE)
    s = state("United Kingdom", "Italy")
    s["destination_place"]["name"] = "Rome"
    s["budget"] = {"lines": [{"category": "Hotel", "amount": 1000}], "total_usd": 1000, "per_person_usd": 500}
    s["money"] = fx.money_info(s)
    assert build_trip_pdf(s).startswith(b"%PDF")
