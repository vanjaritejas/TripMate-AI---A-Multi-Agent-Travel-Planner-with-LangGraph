"""Keep tests offline: exchange rates use the built-in fallback unless a test supplies its own."""
import pytest

from tripmate.tools import fx


@pytest.fixture(autouse=True)
def offline_fx(monkeypatch):
    monkeypatch.setattr(fx, "get_json", lambda url, params=None: None)
    fx._cache.update(at=0.0, ttl=0, data=None)
    yield
    fx._cache.update(at=0.0, ttl=0, data=None)
