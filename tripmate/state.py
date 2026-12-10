"""Shared TravelState and the typed schemas the agents exchange."""
from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, Optional

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field
from typing_extensions import TypedDict

AgentName = Literal["flight", "hotel", "weather", "budget", "itinerary"]
RESEARCH_AGENTS = ("flight", "hotel", "weather")


class Place(BaseModel):
    name: str
    country: str = ""
    latitude: float
    longitude: float
    timezone: str = ""
    iata: str = ""
    feature: str = ""  # geocoder feature code: PPL* = city/town, ADM*/PCL*/ISL = region, country, island
    population: int = 0


class TripConstraints(BaseModel):
    """What the supervisor extracts from the request (and from later revisions)."""

    origin: Optional[str] = Field(None, description="Departure city, if given")
    destination: Optional[str] = Field(None, description="ONE main destination city to stay in (never a list)")
    extra_destinations: list[str] = Field(default_factory=list, description="Other places to visit on the same "
                                          "trip, e.g. 'Las Vegas and Arizona' -> destination 'Las Vegas', extra ['Arizona']")
    start_date: Optional[str] = Field(None, description="Trip start date, YYYY-MM-DD")
    end_date: Optional[str] = Field(None, description="Trip end date, YYYY-MM-DD")
    nights: Optional[int] = Field(None, description="Number of nights")
    travelers: int = Field(1, description="Total number of people travelling, including children "
                                          "(e.g. 'we and our two kids' = 4, 'me and my wife' = 2)")
    budget_total: Optional[float] = Field(None, description="Total budget for the whole trip")
    currency: str = Field("USD", description="Budget currency, ISO code")
    hotel_style: Literal["budget", "mid", "luxury"] = Field("mid")
    interests: list[str] = Field(default_factory=list, description="Interests, e.g. food, museums, hiking")
    pace: Literal["relaxed", "balanced", "packed"] = Field("balanced")
    preferred_hotel: Optional[str] = Field(None, description="A specific hotel the traveller named, if any")
    notes: list[str] = Field(default_factory=list, description="Other requirements in short phrases")


class GuardrailResult(BaseModel):
    allowed: bool
    reason: str = ""
    category: Literal["ok", "off_topic", "unsafe", "injection", "invalid", "missing_info"] = "ok"


class TravelState(TypedDict, total=False):
    user_query: str
    preferences: dict[str, Any]  # learned from this browser's approved trips (optional)
    stops: list[dict[str, Any]]  # multi-city trips: each city with its nights and dates ([] for one city)
    transfers: list[dict[str, Any]]  # travel between consecutive stops
    messages: Annotated[list[AnyMessage], add_messages]
    guardrail: dict[str, Any]
    constraints: dict[str, Any]
    origin_place: Optional[dict[str, Any]]
    destination_place: Optional[dict[str, Any]]
    assumptions: list[str]
    selected_agents: list[str]
    flight_results: dict[str, Any]
    hotel_results: dict[str, Any]
    weather: dict[str, Any]
    budget: dict[str, Any]
    budget_options: list[dict[str, Any]]
    itinerary: dict[str, Any]
    feedback: list[str]
    revision_count: int
    approved: bool
    final_response: str
    # Bookkeeping, appended to by every agent (reducers allow parallel writes).
    llm_calls: Annotated[int, operator.add]
    trace: Annotated[list[dict[str, Any]], operator.add]
