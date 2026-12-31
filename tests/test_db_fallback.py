"""If PostgreSQL can't be reached (e.g. an expired free database), the site still starts."""
import importlib
import time

from fastapi.testclient import TestClient


def test_unreachable_postgres_falls_back_to_temporary_storage(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pw@127.0.0.1:1/tripmate")  # nothing listens on port 1
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "fallback.db"))
    import tripmate.config as config
    importlib.reload(config)
    import tripmate.persistence as persistence
    importlib.reload(persistence)
    monkeypatch.setattr(persistence, "CONNECT_TIMEOUT", 1)
    import server.app as app_module
    t0 = time.time()
    app_module = importlib.reload(app_module)
    assert time.time() - t0 < 10  # gives up quickly instead of failing Render's health check
    store = app_module.store
    assert store.backend == "sqlite" and "unreachable" in store.degraded
    health = TestClient(app_module.app).get("/api/health").json()
    assert health["ok"] and health["database"] == "sqlite" and "temporarily" in health["database_note"]
    store.create_trip("t1", "Paris for 3 nights", "a" * 32)  # trips still work, just not permanently
    assert store.get_trip("t1")["title"] == "Paris for 3 nights"


def test_healthy_setup_reports_no_problem(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "ok.db"))
    import tripmate.config as config
    importlib.reload(config)
    import tripmate.persistence as persistence
    importlib.reload(persistence)
    import server.app as app_module
    app_module = importlib.reload(app_module)
    assert TestClient(app_module.app).get("/api/health").json()["database_note"] is None
