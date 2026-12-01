"""Weather from Open-Meteo (no API key).

Dates within the 16-day forecast window get a real forecast. Later dates get the
same calendar days from last year as a seasonal guide, labelled as such.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .http import get_json

WMO = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Rime fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Rain showers",
    81: "Rain showers", 82: "Violent showers", 85: "Snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with hail",
}


def _shift_year(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 Feb
        return d.replace(year=d.year + years, day=28)


def get_weather(latitude: float, longitude: float, start_date: str, end_date: str) -> dict[str, Any]:
    start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    today = date.today()
    daily_vars = "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum"
    forecast_window = today + timedelta(days=15)

    if start <= forecast_window and end >= today:
        source, kind = "Open-Meteo forecast", "forecast"
        data = get_json(
            "https://api.open-meteo.com/v1/forecast",
            {
                "latitude": latitude, "longitude": longitude, "timezone": "auto",
                "daily": daily_vars + ",precipitation_probability_max",
                "start_date": max(start, today).isoformat(), "end_date": min(end, forecast_window).isoformat(),
            },
        )
        offset_years = 0
    else:
        source, kind = "Open-Meteo historical (same dates last year)", "seasonal"
        offset_years = -1
        while _shift_year(end, offset_years) >= today - timedelta(days=5):
            offset_years -= 1
        data = get_json(
            "https://archive-api.open-meteo.com/v1/archive",
            {
                "latitude": latitude, "longitude": longitude, "timezone": "auto", "daily": daily_vars,
                "start_date": _shift_year(start, offset_years).isoformat(),
                "end_date": _shift_year(end, offset_years).isoformat(),
            },
        )

    daily = (data or {}).get("daily")
    if not daily:
        return {"available": False, "kind": kind, "source": source, "days": [], "alerts": [],
                "summary": "Weather data is unavailable right now."}

    days, alerts = [], []
    for i, day_str in enumerate(daily["time"]):
        d = _shift_year(date.fromisoformat(day_str), -offset_years).isoformat()
        tmax, tmin = daily["temperature_2m_max"][i], daily["temperature_2m_min"][i]
        rain = daily["precipitation_sum"][i] or 0
        prob = (daily.get("precipitation_probability_max") or [None] * len(daily["time"]))[i]
        code = daily["weather_code"][i]
        days.append({
            "date": d, "condition": WMO.get(code, "Mixed"), "code": code,
            "temp_max_c": tmax, "temp_min_c": tmin, "precip_mm": rain, "precip_prob": prob,
        })
        if (prob or 0) >= 70 or rain >= 8:
            alerts.append(f"{d}: likely rain ({WMO.get(code, 'wet')}) — plan indoor options.")
        if tmax is not None and tmax >= 34:
            alerts.append(f"{d}: very hot ({tmax:.0f}°C) — schedule outdoor sights early or late.")
        if tmin is not None and tmin <= -5:
            alerts.append(f"{d}: very cold ({tmin:.0f}°C) — pack warm layers.")
        if code in (95, 96, 99):
            alerts.append(f"{d}: thunderstorms possible.")

    highs = [x["temp_max_c"] for x in days if x["temp_max_c"] is not None]
    lows = [x["temp_min_c"] for x in days if x["temp_min_c"] is not None]
    wet = sum(1 for x in days if (x["precip_mm"] or 0) >= 1)
    summary = (
        f"Highs {min(highs):.0f}–{max(highs):.0f}°C, lows {min(lows):.0f}–{max(lows):.0f}°C; "
        f"{wet} of {len(days)} days with rain."
        if highs and lows else "Mixed conditions."
    )
    if kind == "seasonal":
        summary = "Seasonal guide (actual weather on these dates last year): " + summary
    elif len(days) < (end - start).days + 1:
        summary += " Forecast covers only the first days; later days are beyond the forecast range."
    return {"available": True, "kind": kind, "source": source, "days": days, "alerts": alerts, "summary": summary}
