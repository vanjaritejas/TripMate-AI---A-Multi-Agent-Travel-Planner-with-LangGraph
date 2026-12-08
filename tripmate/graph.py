"""LangGraph workflow (Part 3 architecture):

guardrail → supervisor → {flight, hotel, weather} in parallel → budget → itinerary
          → human review (interrupt) → approve: final response | revise: back to supervisor
A day-level revision goes supervisor → edit → review, changing only the affected days.
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from .agents import (budget_node, edit_node, final_node, flight_node, guardrail_node, hotel_node, itinerary_node,
                     review_node, supervisor_node, weather_node)
from .state import RESEARCH_AGENTS, TravelState


def _blocked(state: TravelState) -> bool:
    return not (state.get("guardrail") or {}).get("allowed", False)


def after_guardrail(state: TravelState) -> str:
    return END if _blocked(state) else "supervisor"


def after_supervisor(state: TravelState):
    if _blocked(state):
        return END
    selected = state.get("selected_agents") or []
    if "edit" in selected:
        return "edit"
    research = [a for a in selected if a in RESEARCH_AGENTS]
    if research:
        return research  # fan out in parallel
    return "budget" if "budget" in selected else "itinerary"


def after_research(state: TravelState) -> str:
    return "budget" if "budget" in (state.get("selected_agents") or []) else "itinerary"


def after_budget(state: TravelState) -> str:
    return "itinerary" if "itinerary" in (state.get("selected_agents") or []) else "review"


def after_review(state: TravelState) -> str:
    return "final" if state.get("approved") else "supervisor"


def build_graph(checkpointer=None):
    g = StateGraph(TravelState)
    g.add_node("guardrail", guardrail_node)
    g.add_node("supervisor", supervisor_node)
    g.add_node("flight", flight_node)
    g.add_node("hotel", hotel_node)
    g.add_node("weather", weather_node)
    g.add_node("budget", budget_node)
    g.add_node("itinerary", itinerary_node)
    g.add_node("edit", edit_node)
    g.add_node("review", review_node)
    g.add_node("final", final_node)

    g.add_edge(START, "guardrail")
    g.add_conditional_edges("guardrail", after_guardrail, ["supervisor", END])
    g.add_conditional_edges("supervisor", after_supervisor, ["flight", "hotel", "weather", "budget", "itinerary", "edit",
                                                            END])
    for node in RESEARCH_AGENTS:
        g.add_conditional_edges(node, after_research, ["budget", "itinerary"])
    g.add_conditional_edges("budget", after_budget, ["itinerary", "review"])
    g.add_edge("itinerary", "review")
    g.add_edge("edit", "review")
    g.add_conditional_edges("review", after_review, ["final", "supervisor"])
    g.add_edge("final", END)
    return g.compile(checkpointer=checkpointer)
