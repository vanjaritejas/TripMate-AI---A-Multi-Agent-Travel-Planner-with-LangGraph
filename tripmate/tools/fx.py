"""Exchange rates from Frankfurter (European Central Bank reference rates, no API key).

Rates are cached for a few hours. If the service is down we fall back to rough built-in
rates and say so, so a plan never fails because of currency conversion.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Optional

from .http import get_json

URL = "https://api.frankfurter.dev/v1/latest"
TTL, RETRY = 6 * 3600, 600

# Rough USD per unit, used only when the live rates are unavailable.
FALLBACK_TO_USD = {"USD": 1.0, "EUR": 1.08, "GBP": 1.27, "INR": 0.012, "JPY": 0.0067, "CAD": 0.73, "AUD": 0.66,
                   "CHF": 1.13, "SGD": 0.74, "AED": 0.27}

COUNTRY_CURRENCY = {
    "United States": "USD", "Canada": "CAD", "Mexico": "MXN", "Brazil": "BRL", "United Kingdom": "GBP",
    "Ireland": "EUR", "France": "EUR", "Germany": "EUR", "Italy": "EUR", "Spain": "EUR", "Portugal": "EUR",
    "Netherlands": "EUR", "Belgium": "EUR", "Austria": "EUR", "Greece": "EUR", "Finland": "EUR", "Croatia": "EUR",
    "Slovakia": "EUR", "Slovenia": "EUR", "Estonia": "EUR", "Latvia": "EUR", "Lithuania": "EUR", "Malta": "EUR",
    "Cyprus": "EUR", "Luxembourg": "EUR", "Monaco": "EUR", "Switzerland": "CHF", "Denmark": "DKK", "Sweden": "SEK",
    "Norway": "NOK", "Iceland": "ISK", "Poland": "PLN", "Czechia": "CZK", "Czech Republic": "CZK", "Hungary": "HUF",
    "Romania": "RON", "Turkey": "TRY", "Türkiye": "TRY", "Israel": "ILS", "India": "INR", "Japan": "JPY",
    "China": "CNY", "Hong Kong": "HKD", "South Korea": "KRW", "Singapore": "SGD", "Malaysia": "MYR",
    "Thailand": "THB", "Indonesia": "IDR", "Philippines": "PHP", "Australia": "AUD", "New Zealand": "NZD",
    "South Africa": "ZAR",
}

_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "ttl": 0, "data": None}


def _fallback() -> dict[str, Any]:
    return {"rates": {k: 1 / v for k, v in FALLBACK_TO_USD.items()}, "date": None,
            "source": "approximate built-in rates (live rates unavailable)", "live": False}


def usd_rates() -> dict[str, Any]:
    """Units of each currency per 1 USD, e.g. {"EUR": 0.92, ...}, plus date and source."""
    with _lock:
        if _cache["data"] and time.time() - _cache["at"] < _cache["ttl"]:
            return _cache["data"]
        raw = get_json(URL, {"base": "USD"})
        if raw and isinstance(raw.get("rates"), dict) and raw["rates"]:
            data = {"rates": {"USD": 1.0, **{k: float(v) for k, v in raw["rates"].items()}},
                    "date": raw.get("date"), "source": "European Central Bank via Frankfurter", "live": True}
            ttl = TTL
        else:
            data, ttl = _fallback(), RETRY
        _cache.update(at=time.time(), ttl=ttl, data=data)
        return data


def to_usd(code: str) -> float:
    """USD value of one unit of `code`; 1.0 for unknown codes."""
    code = (code or "USD").upper()
    per_usd = usd_rates()["rates"].get(code)
    return 1 / per_usd if per_usd else FALLBACK_TO_USD.get(code, 1.0)


def money_info(state: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Which currencies to show prices in: home (budget or origin country), local (destination) and USD."""
    dest = state.get("destination_place") or {}
    if not dest:
        return None
    c = state.get("constraints") or {}
    origin = state.get("origin_place") or {}
    fx = usd_rates()
    rates = fx["rates"]
    home = (c.get("currency") or "USD").upper() if c.get("budget_total") else \
        COUNTRY_CURRENCY.get(origin.get("country", ""), "USD")
    local = COUNTRY_CURRENCY.get(dest.get("country", ""))
    home = home if home in rates else "USD"
    codes = list(dict.fromkeys(x for x in (home, local, "USD") if x and x in rates))
    return {"home": home, "local": local if local in rates else None, "local_known": bool(local),
            "country": dest.get("country"), "rates": {k: rates[k] for k in codes},
            "date": fx["date"], "source": fx["source"], "live": fx["live"]}
