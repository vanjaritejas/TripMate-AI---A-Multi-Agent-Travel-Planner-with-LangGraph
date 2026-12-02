"""Budget feasibility: cheapest-possible estimates, over-budget tiers, and alternative plans.

Used twice:
- by the supervisor, before any research, to stop early when the budget is far too low;
- by the budget agent, after research, to grade how far over budget the plan is.

Every alternative carries a ready-to-run request (`query`) so the UI can start it in one click.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Optional

from .tools.flights import estimate_round_trip
from .tools.geo import STYLE_MULTIPLIER, cost_level, distance_km  # noqa: F401 (distance_km re-exported)

STYLE_SPEND = {"budget": 0.6, "mid": 1.0, "luxury": 1.9}
TOO_LOW = 0.6          # stop early when the budget covers less than 60% of the cheapest version
SLIGHTLY_OVER = 0.10   # up to 10% over: small tweaks
FAR_OVER = 0.40        # more than 40% over: suggest a different plan


def rooms_for(travelers: int) -> int:
    return max(1, (travelers + 1) // 2)


def estimate_trip(dest: dict, origin: Optional[dict], nights: int, travelers: int, style: str = "budget",
                  cheapest_flight: bool = True) -> dict[str, Any]:
    """Rough USD cost of a trip, using the same model as the budget agent."""
    base_night, daily = cost_level(dest)
    days = nights + 1
    spend = STYLE_SPEND.get(style, 1.0)
    flights = 0.0
    if origin:
        per_person = estimate_round_trip(distance_km(origin, dest)) * (0.88 if cheapest_flight else 1.0)
        flights = round(per_person / 5) * 5 * travelers
    hotel = base_night * STYLE_MULTIPLIER.get(style, 1.0) * nights * rooms_for(travelers)
    food = daily * 0.55 * spend * days * travelers
    activities = daily * 0.30 * spend * days * travelers
    transport = daily * 0.15 * days * travelers
    subtotal = flights + hotel + food + activities + transport
    total = round(subtotal * 1.1)
    return {"total": total, "flights": round(flights), "stay": round(hotel),
            "daily": round(food + activities + transport), "contingency": round(subtotal * 0.1)}


def _round_up(x: float, step: int = 50) -> int:
    return int(math.ceil(x / step) * step)


def plan_query(c: dict, dest: dict, origin: Optional[dict], **override: Any) -> str:
    """A request in the same form the search card sends, with some fields changed."""
    v = {**c, **override}
    start = date.fromisoformat(v["start_date"])
    end = start + timedelta(days=int(v["nights"]))
    place = f"{dest['name']} ({dest.get('country', '')})" if dest.get("country") else dest["name"]
    with_flights = origin is not None and not v.get("stay_only")
    parts = [f"Round trip from {origin['name']} to {place}" if with_flights else f"Trip to {place}",
             f"dates {start.isoformat()} to {end.isoformat()}",
             f"for {v['travelers']} travellers",
             {"budget": "budget-friendly hotel", "mid": "mid-range hotel", "luxury": "luxury hotel"}[v["hotel_style"]],
             f"{v.get('pace', 'balanced')} pace"]
    if v.get("budget_total"):
        parts.append(f"total budget {int(round(v['budget_total']))} {v.get('currency', 'USD')}")
    if v.get("interests"):
        parts.append("interests: " + ", ".join(v["interests"]))
    return ", ".join(parts) + "."


def alternatives(c: dict, dest: dict, origin: Optional[dict], budget_usd: float, rate: float = 1.0) -> list[dict]:
    """Ways to make the trip fit: stay only, fewer nights, cheaper hotels, or a realistic budget."""
    travelers, nights = c["travelers"], c["nights"]
    opts: list[dict] = []

    def money(usd: float) -> str:
        return f"${usd:,.0f}"

    def fitted(cost_usd: float) -> dict:
        """Keep the budget if the option fits it; otherwise use the option's realistic cost so it can run."""
        return {} if cost_usd <= budget_usd else {"budget_total": _round_up(cost_usd / max(rate, 1e-9), 50)}

    budget_style = estimate_trip(dest, origin, nights, travelers, "budget")
    if c.get("hotel_style", "mid") != "budget" and budget_style["total"] <= budget_usd * 1.1:
        opts.append({"label": "Budget hotels instead",
                     "detail": f"Same trip with budget stays: about {money(budget_style['total'])}.",
                     "query": plan_query(c, dest, origin, hotel_style="budget", **fitted(budget_style["total"]))})
    if origin:
        stay = estimate_trip(dest, None, nights, travelers, "budget")
        fits_note = "" if stay["total"] <= budget_usd else " (still above your budget)"
        opts.append({"label": "Skip the flights",
                     "detail": f"Plan the stay only (you arrange travel): about {money(stay['total'])}{fits_note}.",
                     "query": plan_query(c, dest, origin, hotel_style="budget", stay_only=True,
                                         **fitted(stay["total"]))})
    fits = [n for n in range(nights - 1, 0, -1)
            if estimate_trip(dest, origin, n, travelers, "budget")["total"] <= budget_usd]
    if fits:
        n = fits[0]
        opts.append({"label": f"{n} night{'s' if n > 1 else ''} instead of {nights}",
                     "detail": f"A shorter budget trip that fits: about "
                               f"{money(estimate_trip(dest, origin, n, travelers, 'budget')['total'])}.",
                     "query": plan_query(c, dest, origin, nights=n, hotel_style="budget")})
    realistic = _round_up(budget_style["total"] / max(rate, 1e-9), 50)
    opts.append({"label": f"Budget of about {c.get('currency', 'USD')} {realistic:,}",
                 "detail": f"The lowest realistic cost for this trip as planned (budget stays"
                           f"{', cheapest flights' if origin else ''}).",
                 "query": plan_query(c, dest, origin, hotel_style="budget", budget_total=realistic)})
    return opts


def precheck(c: dict, dest: dict, origin: Optional[dict], budget_usd: float, rate: float) -> Optional[dict]:
    """Returns a stop message and options when the budget can't cover even the cheapest version."""
    cheapest = estimate_trip(dest, origin, c["nights"], c["travelers"], "budget")
    if budget_usd >= cheapest["total"] * TOO_LOW:
        return None
    where = f"{c['nights']} night{'s' if c['nights'] > 1 else ''} in {dest['name']}"
    who = f" for {c['travelers']} traveller{'s' if c['travelers'] > 1 else ''}"
    parts = [f"flights ~${cheapest['flights']:,}"] if cheapest["flights"] else []
    parts += [f"stay ~${cheapest['stay']:,}", f"food, activities and transport ~${cheapest['daily']:,}"]
    reason = (f"A budget of {c.get('currency', 'USD')} {c['budget_total']:,.0f} (about ${budget_usd:,.0f}) is too low for "
              f"{where}{who}{' from ' + origin['name'] if origin else ''}. Even the cheapest version costs about "
              f"${cheapest['total']:,} ({', '.join(parts)}). I stopped before planning — pick one of these instead:")
    return {"reason": reason, "cheapest_usd": cheapest["total"],
            "options": alternatives(c, dest, origin, budget_usd, rate)}


def over_budget_tier(total: float, limit: float) -> tuple[str, float, str]:
    """(status, percent over, message) for a finished plan."""
    over = (total - limit) / limit if limit else 9.99
    pct = round(over * 100)
    if over <= -0.10:
        return "within", pct, f"Within budget, with about ${limit - total:,.0f} to spare."
    if over <= 0:
        return "tight", pct, "Close to your budget — little room for extras."
    if over <= SLIGHTLY_OVER:
        return "slightly_over", pct, f"About {pct}% over budget. A small change below will bring it in line."
    if over <= FAR_OVER:
        return "over", pct, f"About {pct}% over budget. Try one or two of the changes below."
    return "far_over", pct, (f"About {pct}% over budget — small tweaks won't close the gap. "
                             "Consider one of the other options below.")
