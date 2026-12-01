"""Free destination photos from Wikipedia / Wikimedia Commons, with credits.

Only freely licensed images are used (PageImages `pilicense=free`), maps/flags/
diagrams are skipped, and every result carries the author, licence and source page
so the UI can credit it. Results are cached in-process to stay well inside
Wikipedia's rate limits.
"""
from __future__ import annotations

import re
from functools import lru_cache
from urllib.parse import quote
from typing import Any, Optional

from .http import get_json

API = "https://en.wikipedia.org/w/api.php"
WIDTH = 1280
SKIP = re.compile(r"map|flag|locator|location|coat_of_arms|seal|logo|emblem|montage|collage|diagram|\.svg$|\.png$",
                  re.I)


def _clean_html(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text or "")).strip()


def _credit(file_name: str) -> dict[str, Any]:
    data = get_json(API, {"action": "query", "titles": f"File:{file_name}", "prop": "imageinfo",
                          "iiprop": "extmetadata|url", "iiurlwidth": WIDTH, "format": "json"})
    pages = ((data or {}).get("query") or {}).get("pages") or {}
    info = (next(iter(pages.values()), {}).get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata") or {}
    url = (info.get("thumburl") or info.get("url") or "").split("?")[0] or None
    return {
        "url": url,
        "author": _clean_html((meta.get("Artist") or {}).get("value", ""))[:80] or "Wikimedia Commons",
        "license": _clean_html((meta.get("LicenseShortName") or {}).get("value", "")) or "Free licence",
        "source": info.get("descriptionurl") or "https://commons.wikimedia.org/wiki/File:" + quote(file_name.replace(" ", "_")),
    }


def _usable(page: dict[str, Any]) -> bool:
    th = page.get("thumbnail") or {}
    name = page.get("pageimage", "")
    return bool(th) and not SKIP.search(name) and th.get("width", 0) >= 800 and th.get("width", 0) >= th.get("height", 1)


@lru_cache(maxsize=512)
def photo_for_title(title: str) -> Optional[dict[str, Any]]:
    data = get_json(API, {"action": "query", "titles": title, "prop": "pageimages", "piprop": "thumbnail|name",
                          "pithumbsize": WIDTH, "pilicense": "free", "redirects": 1, "format": "json"})
    pages = ((data or {}).get("query") or {}).get("pages") or {}
    page = next(iter(pages.values()), {})
    if not _usable(page):
        return None
    out = _credit(page["pageimage"])
    out["url"] = out.get("url") or page["thumbnail"]["source"].split("?")[0]
    out["subject"] = page.get("title", title)
    return out


@lru_cache(maxsize=512)
def photo_near(latitude: float, longitude: float) -> Optional[dict[str, Any]]:
    """Best landscape photo of a landmark within 10 km (used when the city page has only a map)."""
    data = get_json(API, {"action": "query", "generator": "geosearch", "ggscoord": f"{latitude}|{longitude}",
                          "ggsradius": 10000, "ggslimit": 25, "prop": "pageimages", "piprop": "thumbnail|name",
                          "pithumbsize": WIDTH, "pilicense": "free", "format": "json"})
    pages = [p for p in (((data or {}).get("query") or {}).get("pages") or {}).values() if _usable(p)]
    if not pages:
        return None
    best = max(pages, key=lambda p: (p["thumbnail"]["width"] / max(p["thumbnail"]["height"], 1) >= 1.3,
                                     p["thumbnail"]["width"]))
    out = _credit(best["pageimage"])
    out["url"] = out.get("url") or best["thumbnail"]["source"].split("?")[0]
    out["subject"] = best.get("title", "")
    return out


def destination_photo(name: str, country: str = "", latitude: float | None = None,
                      longitude: float | None = None) -> Optional[dict[str, Any]]:
    for title in ([f"{name}, {country}"] if country else []) + [name]:
        found = photo_for_title(title)
        if found:
            return found
    if latitude is not None and longitude is not None:
        return photo_near(round(latitude, 2), round(longitude, 2))
    return None
