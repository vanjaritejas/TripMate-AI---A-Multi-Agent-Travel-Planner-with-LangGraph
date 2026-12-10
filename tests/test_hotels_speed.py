"""Hotel agent speed changes: cache, parallel named-hotel lookup, smaller model output allowance."""
import threading
import time

import pytest

from tripmate import llm
from tripmate.tools import hotels

ROME = {"name": "Rome", "country": "Italy", "latitude": 41.9, "longitude": 12.5}
RESULTS = [{"title": f"Hotel guide {i}", "url": f"https://example.org/{i}", "content": "x" * 2000} for i in range(5)]


@pytest.fixture(autouse=True)
def clean_cache():
    hotels._cache.clear()
    yield
    hotels._cache.clear()


def fake_structured(seen):
    def run(schema, system, user, max_tokens=None):
        seen.append({"schema": schema.__name__, "max_tokens": max_tokens, "chars": len(user)})
        if schema is hotels.HotelList:
            return hotels.HotelList(hotels=[hotels.HotelOption(name="Hotel Artemide", area="Esquilino",
                                                               price_per_night=180)])
        return hotels.HotelOption(name="Hotel Hassler", area="Spanish Steps", price_per_night=900)
    return run


def test_list_is_cached_and_prompt_is_smaller(monkeypatch):
    searches, seen = [], []
    monkeypatch.setattr(hotels, "tavily_search", lambda q, max_results=6: searches.append(q) or RESULTS)
    monkeypatch.setattr(hotels.llm, "structured", fake_structured(seen))
    a = hotels.search_hotels(ROME, "2027-03-01", "2027-03-04", 3, 2, "mid", ["food"])
    b = hotels.search_hotels(ROME, "2027-05-01", "2027-05-05", 4, 2, "mid", ["food"])
    assert len(searches) == 1 and len(seen) == 1  # second plan for the same city and style: no search, no model
    assert seen[0]["max_tokens"] == hotels.EXTRACT_TOKENS
    assert seen[0]["chars"] < 5 * (hotels.SNIPPET + 100) + 300  # snippets trimmed from 2000 characters
    assert a["_timing"].get("llm_ms") is not None and b["_timing"] == {"cache": "hit"}
    assert b["options"][0]["total"] == 180 * 4  # totals use the new trip's nights, not the cached ones
    assert a["options"][0]["total"] == 180 * 3
    assert hotels.search_hotels(ROME, "2027-03-01", "2027-03-04", 3, 2, "luxury", ["food"]) and len(searches) == 2


def test_named_hotel_is_looked_up_alongside_the_search(monkeypatch):
    seen, started = [], {}
    both = threading.Barrier(2, timeout=2)  # fails if the two searches don't overlap

    def slow_search(q, max_results=6):
        started[q] = time.time()
        both.wait()
        return RESULTS
    monkeypatch.setattr(hotels, "tavily_search", slow_search)
    monkeypatch.setattr(hotels.llm, "structured", fake_structured(seen))
    out = hotels.search_hotels(ROME, "2027-03-01", "2027-03-04", 3, 2, "mid", [], preferred="Hotel Hassler")
    assert [o["name"] for o in out["options"]][:2] == ["Hotel Hassler", "Hotel Artemide"]
    assert out["_llm_calls"] == 2 and len(started) == 2
    assert {s["max_tokens"] for s in seen} == {hotels.EXTRACT_TOKENS, 500}


def test_sized_model_copies_with_smaller_allowance(monkeypatch):
    from langchain_groq import ChatGroq
    base = ChatGroq(model="openai/gpt-oss-120b", api_key="test-key", max_tokens=2048)
    monkeypatch.setattr(llm, "_model", lambda name: base)
    small = llm._sized("openai/gpt-oss-120b", 900)
    assert small.max_tokens == 900 and base.max_tokens == 2048
    assert llm._sized("openai/gpt-oss-120b", None) is base
