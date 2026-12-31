"""Address and city search with Photon, which allows search-as-you-type."""

from __future__ import annotations

from django.conf import settings
from django.core.cache import cache

from .http import fetch_json

NORTH_AMERICA = "-170,14,-50,72"
COUNTRIES = {"US", "CA", "MX"}


def search_places(query: str) -> list[dict]:
    query = " ".join(query.split())
    key = f"places:{query.lower()}".replace(" ", "_")[:240]
    places = cache.get(key)
    if places is None:
        data = fetch_json(
            "GET",
            f"{settings.PHOTON_URL}/api",
            params={"q": query, "limit": 8, "lang": "en", "bbox": NORTH_AMERICA},
            service="address search",
        )
        places = _unique_places(data.get("features", []))
        cache.set(key, places, timeout=24 * 3600)
    return places


def _unique_places(features: list[dict]) -> list[dict]:
    places: dict[str, dict] = {}
    for feature in features:
        details = feature["properties"]
        if details.get("countrycode") not in COUNTRIES:
            continue
        lon, lat = feature["geometry"]["coordinates"]
        label = _label(details)
        places.setdefault(label, {"label": label, "lat": lat, "lon": lon})
    return list(places.values())[:5]


def _label(details: dict) -> str:
    street = " ".join(filter(None, (details.get("housenumber"), details.get("street"))))
    parts = (details.get("name"), street, details.get("city"), details.get("state"))
    return ", ".join(dict.fromkeys(part for part in parts if part))
