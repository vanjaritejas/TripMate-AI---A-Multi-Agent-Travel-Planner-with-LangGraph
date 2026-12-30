"""FastAPI app: REST + streaming (NDJSON) API over the LangGraph workflow, and the web UI.

Run locally:  uvicorn server.app:app --reload --port 8000
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Iterator, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, Field

from tripmate.config import settings
from tripmate.graph import build_graph
from tripmate.llm import llm_label
from tripmate.mapping import day_map
from tripmate.ics import build_trip_ics
from tripmate import preferences as prefs_mod
from tripmate.packing import packing_list
from tripmate.tools.fx import money_info
from tripmate.pdf import build_trip_pdf
from tripmate.tools.geo import search_places
from tripmate.tools.photos import destination_photo
from tripmate.persistence import Store

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("tripmate")

WEB = Path(__file__).resolve().parent.parent / "web"
store = Store()
graph = build_graph(store.checkpointer)
app = FastAPI(title="TripMate AI", version="0.2.0")

# ------------------------------------------------------------ simple rate limit
RATE_LIMIT = 30  # graph runs per IP per hour (protects API keys on a public deploy)
_hits: dict[str, deque] = defaultdict(deque)


def _check_rate(request: Request) -> None:
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0]
    q, now = _hits[ip], time.time()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        raise HTTPException(429, "Too many requests — please try again later.")
    q.append(now)


# ------------------------------------------------------------- trip ownership
# Each browser keeps a random id (no sign-in) and sends it with every request. The list only shows
# that browser's trips, and only it can review or delete them. A trip link still opens read-only
# anywhere, so a plan can be shared by sending its URL.
OWNER_HEADER = "x-tripmate-owner"
_OWNER_ID = re.compile(r"^[A-Za-z0-9-]{16,64}$")


def _owner(request: Request) -> str | None:
    value = request.headers.get(OWNER_HEADER, "").strip()
    return value if _OWNER_ID.match(value) else None


def _is_mine(trip: dict[str, Any], request: Request) -> bool:
    return trip.get("owner") is None or trip["owner"] == _owner(request)  # trips from before owners stay open


def _own_trip(thread_id: str, request: Request) -> dict[str, Any]:
    trip = store.get_trip(thread_id)
    if not trip:
        raise HTTPException(404, "Trip not found")
    if not _is_mine(trip, request):
        raise HTTPException(403, "This trip was made in another browser, so it can only be viewed here.")
    return trip


# --------------------------------------------------------------------- helpers
STATE_KEYS = ("user_query", "guardrail", "constraints", "origin_place", "destination_place", "stops", "transfers",
              "assumptions",
              "selected_agents", "flight_results", "hotel_results", "weather", "budget", "budget_options", "itinerary",
              "feedback",
              "revision_count", "approved", "final_response", "llm_calls", "trace")


def _cfg(thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}}


def _snapshot(thread_id: str) -> dict[str, Any]:
    snap = graph.get_state(_cfg(thread_id))
    values = snap.values or {}
    pending = [i.value for t in snap.tasks for i in (t.interrupts or [])]
    status = "awaiting_review" if pending else (
        ("needs_info" if values["guardrail"].get("category") in ("missing_info", "budget_too_low") else "blocked")
        if values.get("guardrail") and not values["guardrail"].get("allowed") else
        "completed" if values.get("final_response") else "running")
    state = {k: values.get(k) for k in STATE_KEYS}
    it = state.get("itinerary")
    if it and "map" not in it:  # plans made before the map existed
        state["itinerary"] = {**it, "map": day_map(it, state.get("destination_place"))}
    state["packing"] = packing_list(state)
    state["money"] = money_info(state)
    return {"thread_id": thread_id, "status": status, "pending_review": pending[0] if pending else None,
            "state": state}


def _line(obj: dict[str, Any]) -> str:
    return json.dumps(obj, default=str) + "\n"


def _run(thread_id: str, payload: Any) -> Iterator[str]:
    yield _line({"type": "start", "thread_id": thread_id})
    try:
        for chunk in graph.stream(payload, _cfg(thread_id), stream_mode="updates"):
            for node, update in chunk.items():
                if node == "__interrupt__":
                    continue
                update = update or {}
                yield _line({"type": "node", "node": node, "trace": update.get("trace", []),
                             "data": {k: v for k, v in update.items() if k in STATE_KEYS and k != "trace"}})
        snap = _snapshot(thread_id)
        stops = snap["state"].get("stops") or []
        dest = " · ".join(x["name"] for x in stops) or (snap["state"].get("destination_place") or {}).get("name")
        store.update_trip(thread_id, snap["status"], dest)
        yield _line({"type": "done", **snap})
    except Exception as exc:  # surface failures to the client instead of a broken stream
        log.exception("Graph run failed")
        store.update_trip(thread_id, "error")
        yield _line({"type": "error", "message": f"Something went wrong: {exc.__class__.__name__}. Please retry."})


def _stream(gen: Iterator[str]) -> StreamingResponse:
    return StreamingResponse(gen, media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ------------------------------------------------------------------------- API
class TripRequest(BaseModel):
    query: str = Field(min_length=1, max_length=3000)


class ReviewRequest(BaseModel):
    action: Literal["approve", "revise"]
    feedback: str = Field("", max_length=1000)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "llm": llm_label(),
        "tools": {
            "tavily": bool(settings.tavily_api_key),
            "aviationstack": bool(settings.aviationstack_api_key),
            "weather": True,
            "wikipedia": True,
        },
        "mcp": settings.use_mcp,
        "database": store.backend,
        "database_note": store.degraded,
    }


@app.get("/api/places")
def places(q: str = "") -> list[dict[str, Any]]:
    return search_places(q[:60]) if len(q.strip()) >= 2 else []


@app.get("/api/photo")
def photo(name: str, country: str = "", lat: float | None = None, lon: float | None = None) -> dict[str, Any]:
    found = destination_photo(name[:80], country[:60], lat, lon)
    if not found:
        raise HTTPException(404, "No free photo found")
    return found


@app.post("/api/trips")
def create_trip(body: TripRequest, request: Request) -> StreamingResponse:
    _check_rate(request)
    thread_id = uuid.uuid4().hex
    owner = _owner(request)
    store.create_trip(thread_id, body.query, owner)
    payload = {"user_query": body.query.strip(), "revision_count": 0, "feedback": []}
    learned = _learned(owner)
    if learned["enabled"] and learned["preferences"]:
        payload["preferences"] = learned["preferences"]
    return _stream(_run(thread_id, payload))


def _learned(owner: str | None) -> dict[str, Any]:
    """Preferences worked out from this browser's last approved trips."""
    if not owner:
        return {"enabled": False, "preferences": {}, "summary": [], "based_on": 0}
    settings_row = store.get_settings(owner)
    trips = []
    for t in store.approved_trips(owner, settings_row["prefs_reset_at"]):
        values = graph.get_state(_cfg(t["thread_id"])).values or {}
        if values.get("constraints"):
            trips.append({"constraints": values["constraints"], "origin": (values.get("origin_place") or {}).get("name")})
    learned = prefs_mod.learn(trips)
    return {"enabled": bool(settings_row["prefs_enabled"]), "preferences": learned,
            "summary": prefs_mod.describe(learned), "based_on": len(trips)}


class PreferenceSwitch(BaseModel):
    enabled: bool


@app.get("/api/preferences")
def get_preferences(request: Request) -> dict[str, Any]:
    return _learned(_owner(request))


@app.post("/api/preferences")
def set_preferences(body: PreferenceSwitch, request: Request) -> dict[str, Any]:
    owner = _owner(request)
    if not owner:
        raise HTTPException(400, "Missing browser id")
    store.save_settings(owner, enabled=body.enabled)
    return _learned(owner)


@app.delete("/api/preferences")
def forget_preferences(request: Request) -> dict[str, Any]:
    """Forget what was learned: only trips approved from now on count."""
    owner = _owner(request)
    if not owner:
        raise HTTPException(400, "Missing browser id")
    store.save_settings(owner, reset=True)
    return _learned(owner)


@app.post("/api/trips/{thread_id}/review")
def review_trip(thread_id: str, body: ReviewRequest, request: Request) -> StreamingResponse:
    _own_trip(thread_id, request)
    snap = _snapshot(thread_id)
    if snap["status"] != "awaiting_review":
        raise HTTPException(409, f"Trip is {snap['status']}, not awaiting review")
    if body.action == "revise" and not body.feedback.strip():
        raise HTTPException(422, "Tell TripMate what to change")
    _check_rate(request)
    store.update_trip(thread_id, "running")
    return _stream(_run(thread_id, Command(resume=body.model_dump())))


@app.get("/api/trips")
def list_trips(request: Request) -> list[dict[str, Any]]:
    owner = _owner(request)
    trips = store.list_trips(owner) if owner else []
    for t in trips:
        if t["status"] == "blocked":  # saved before "needs_info" existed: recompute once and store it
            fresh = _snapshot(t["thread_id"])["status"]
            if fresh != "blocked":
                store.update_trip(t["thread_id"], fresh)
                t["status"] = fresh
    return trips


@app.get("/api/trips/{thread_id}")
def get_trip(thread_id: str, request: Request) -> dict[str, Any]:
    trip = store.get_trip(thread_id)
    if not trip:
        raise HTTPException(404, "Trip not found")
    mine = _is_mine(trip, request)
    trip = {k: v for k, v in trip.items() if k != "owner"}
    return {**_snapshot(thread_id), "trip": trip, "mine": mine}


@app.get("/api/trips/{thread_id}/pdf")
def trip_pdf(thread_id: str) -> Response:
    if not store.get_trip(thread_id):
        raise HTTPException(404, "Trip not found")
    state = _snapshot(thread_id)["state"]
    if not state.get("itinerary"):
        raise HTTPException(409, "This trip has no plan yet")
    name = re.sub(r"[^a-z0-9]+", "-", (state.get("destination_place") or {}).get("name", "trip").lower()).strip("-")
    return Response(build_trip_pdf(state), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="tripmate-{name or "trip"}.pdf"'})


@app.get("/api/trips/{thread_id}/ics")
def trip_ics(thread_id: str, request: Request) -> Response:
    if not store.get_trip(thread_id):
        raise HTTPException(404, "Trip not found")
    state = _snapshot(thread_id)["state"]
    if not state.get("itinerary"):
        raise HTTPException(409, "This trip has no plan yet")
    name = re.sub(r"[^a-z0-9]+", "-", (state.get("destination_place") or {}).get("name", "trip").lower()).strip("-")
    url = str(request.base_url).rstrip("/") + f"/trip/{thread_id}"
    return Response(build_trip_ics(state, uid_base=thread_id, url=url), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="tripmate-{name or "trip"}.ics"'})


@app.delete("/api/trips/{thread_id}")
def delete_trip(thread_id: str, request: Request) -> dict[str, bool]:
    _own_trip(thread_id, request)
    store.delete_trip(thread_id)
    return {"deleted": True}


# ----------------------------------------------------------------------- web UI
@app.middleware("http")
async def revalidate_web_files(request: Request, call_next):
    """Browsers re-check the page and its JS/CSS, so a new deploy shows up without a hard refresh."""
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/")
@app.get("/trip/{thread_id}")
def index(thread_id: str | None = None) -> FileResponse:
    return FileResponse(WEB / "index.html")
