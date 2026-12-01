"""Run one request through the graph from the command line: python -m scripts.cli "query" """
import json
import sys
import uuid

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from tripmate.graph import build_graph

graph = build_graph(InMemorySaver())
cfg = {"configurable": {"thread_id": str(uuid.uuid4())}}
query = sys.argv[1] if len(sys.argv) > 1 else "5 days in Lisbon from Boston in March for 2 people, $3000, food and museums"
for chunk in graph.stream({"user_query": query, "revision_count": 0}, cfg, stream_mode="updates"):
    for node, upd in chunk.items():
        print(node, "→", (upd or {}).get("trace", upd) if node != "__interrupt__" else upd)
for fb in sys.argv[2:]:
    for chunk in graph.stream(Command(resume={"action": "revise", "feedback": fb}), cfg, stream_mode="updates"):
        for node, upd in chunk.items():
            print(node, "→", (upd or {}).get("trace", upd) if node != "__interrupt__" else upd)
state = graph.invoke(Command(resume={"action": "approve"}), cfg)
print(state.get("final_response", "")[:3000])
print("budget:", json.dumps(state.get("budget"), indent=1)[:800])
