from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

from ..config import USER_AGENT, settings

log = logging.getLogger(__name__)


def get_json(url: str, params: dict[str, Any] | None = None) -> Optional[Any]:
    try:
        r = httpx.get(url, params=params, timeout=settings.http_timeout, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        return r.json()
    except Exception as exc:
        log.warning("GET %s failed: %s", url, exc)
        return None
