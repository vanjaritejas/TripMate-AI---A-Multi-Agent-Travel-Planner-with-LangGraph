"""API ownership rules: each browser sees and manages only its own trips."""
import importlib
import os

import pytest
from fastapi.testclient import TestClient

ME, OTHER = "a" * 32, "b" * 32


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("DATABASE_URL", "")
    import tripmate.config as config
    importlib.reload(config)
    import tripmate.persistence as persistence
    importlib.reload(persistence)
    import server.app as app_module
    app_module = importlib.reload(app_module)
    yield TestClient(app_module.app), app_module.store


def h(owner):
    return {"X-TripMate-Owner": owner}


def test_list_shows_only_my_trips(client):
    c, store = client
    store.create_trip("t-mine", "Paris for 3 nights", ME)
    store.create_trip("t-other", "Rome for 2 nights", OTHER)
    store.create_trip("t-legacy", "Old shared trip", None)
    assert [t["thread_id"] for t in c.get("/api/trips", headers=h(ME)).json()] == ["t-mine"]
    assert c.get("/api/trips").json() == []  # no id: nothing listed
    assert c.get("/api/trips", headers=h("short")).json() == []  # invalid id ignored


def test_others_cannot_delete_or_review(client):
    c, store = client
    store.create_trip("t-mine", "Paris for 3 nights", ME)
    assert c.delete("/api/trips/t-mine", headers=h(OTHER)).status_code == 403
    assert c.post("/api/trips/t-mine/review", json={"action": "approve"}, headers=h(OTHER)).status_code == 403
    assert c.delete("/api/trips/t-mine").status_code == 403
    assert c.delete("/api/trips/t-mine", headers=h(ME)).json() == {"deleted": True}
    assert store.get_trip("t-mine") is None


def test_trip_link_opens_view_only_elsewhere(client):
    c, store = client
    store.create_trip("t-mine", "Paris for 3 nights", ME)
    mine = c.get("/api/trips/t-mine", headers=h(ME)).json()
    shared = c.get("/api/trips/t-mine", headers=h(OTHER)).json()
    assert mine["mine"] is True and shared["mine"] is False
    assert "owner" not in shared["trip"]  # the id is never sent to other browsers


def test_old_database_gets_owner_column(tmp_path, monkeypatch):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE trips (thread_id TEXT PRIMARY KEY, title TEXT NOT NULL, query TEXT NOT NULL, "
                "status TEXT NOT NULL, destination TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
    con.execute("INSERT INTO trips VALUES ('old', 't', 'q', 'completed', NULL, '2026-01-01', '2026-01-01')")
    con.commit(); con.close()
    monkeypatch.setenv("SQLITE_PATH", str(path))
    monkeypatch.setenv("DATABASE_URL", "")
    import tripmate.config as config
    importlib.reload(config)
    import tripmate.persistence as persistence
    store = importlib.reload(persistence).Store()
    assert store.get_trip("old")["owner"] is None
    assert store.list_trips(ME) == []


def test_ics_needs_a_plan(client):
    c, store = client
    assert c.get("/api/trips/nope/ics").status_code == 404
    store.create_trip("t-empty", "Paris for 3 nights", ME)
    assert c.get("/api/trips/t-empty/ics").status_code == 409


def test_preferences_learned_switched_off_and_forgotten(client, monkeypatch):
    import server.app as app_module
    c, store = client
    states = {f"t{i}": {"constraints": {"travelers": 2, "hotel_style": "budget", "pace": "balanced", "interests": ["food"]},
                        "origin_place": {"name": "Boston"}} for i in range(3)}

    class Snap:
        def __init__(self, values):
            self.values = values
    monkeypatch.setattr(app_module.graph, "get_state", lambda cfg: Snap(states.get(cfg["configurable"]["thread_id"], {})))
    assert c.get("/api/preferences", headers=h(ME)).json()["summary"] == []
    for tid in states:
        store.create_trip(tid, "Lisbon trip", ME)
        store.update_trip(tid, "completed")
    store.create_trip("t-other", "Rome trip", OTHER)
    store.update_trip("t-other", "completed")
    got = c.get("/api/preferences", headers=h(ME)).json()
    assert got["enabled"] and got["based_on"] == 3
    assert got["summary"] == ["from Boston", "2 travellers", "budget hotels", "food"]
    other = c.get("/api/preferences", headers=h(OTHER)).json()
    assert other["summary"] == [] and other["based_on"] == 0  # another browser's trips never mix in
    assert c.post("/api/preferences", json={"enabled": False}, headers=h(ME)).json()["enabled"] is False
    assert c.post("/api/preferences", json={"enabled": True}, headers=h(ME)).json()["enabled"] is True
    forgot = c.delete("/api/preferences", headers=h(ME)).json()
    assert forgot["summary"] == [] and forgot["based_on"] == 0
    assert c.delete("/api/preferences").status_code == 400
