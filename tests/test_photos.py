"""Photo lookup: skips maps and portraits, carries credits, falls back to nearby landmarks."""
import pytest

from tripmate.tools import photos


def page(name, w=1280, h=800, title="X"):
    return {"pageimage": name, "title": title, "thumbnail": {"source": f"https://up/{name}?utm=1", "width": w, "height": h}}


@pytest.fixture(autouse=True)
def fake_api(monkeypatch):
    photos.photo_for_title.cache_clear()
    photos.photo_near.cache_clear()
    pages = {
        "Bali": page("Bali_in_Indonesia_(special_marker).svg"),
        "Tokyo": page("Skyscrapers_of_Shinjuku.jpg", title="Tokyo"),
        "Tall": page("Tower.jpg", w=900, h=1600),
    }

    def get_json(url, params):
        if params.get("generator") == "geosearch":
            return {"query": {"pages": {"1": page("Temple.jpg", 1280, 1100, "Temple"), "2": page("Tanah_Lot.jpg", 1280, 850, "Tanah Lot")}}}
        if params.get("prop") == "imageinfo":
            return {"query": {"pages": {"-1": {"imageinfo": [{
                "thumburl": "https://thumb/x.jpg?utm_source=y", "descriptionurl": "https://commons/x",
                "extmetadata": {"Artist": {"value": "<a href='u'>Jane Doe</a>"}, "LicenseShortName": {"value": "CC BY-SA 4.0"}}}]}}}}
        return {"query": {"pages": {"1": pages.get(params["titles"], {})}}}

    monkeypatch.setattr(photos, "get_json", get_json)


def test_city_photo_with_credit():
    p = photos.destination_photo("Tokyo")
    assert p["url"] == "https://thumb/x.jpg" and p["author"] == "Jane Doe" and p["license"] == "CC BY-SA 4.0"


def test_maps_and_portrait_images_are_skipped():
    assert photos.photo_for_title("Bali") is None
    assert photos.photo_for_title("Tall") is None


def test_falls_back_to_wide_nearby_landmark():
    p = photos.destination_photo("Bali", "Indonesia", -8.34, 115.09)
    assert p["subject"] == "Tanah Lot"
