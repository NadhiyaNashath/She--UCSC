"""Owner A: place search for the journey planner, proxied to Photon (OpenStreetMap).

Proxied rather than called from the phone, so the provider and any future key
stay on the server, and place names and routes come from the same map data.
Results are restricted to the country's configured bounding box, so adding a
country needs no code change. Queries are never logged.
"""

import httpx

from app.core.countries import CountryRecord
from app.modules.journeys.config import get_journey_settings

USER_AGENT = "SafeStep/0.1 (journey planner)"
MAX_RESULTS = 8

# Tests replace this with an httpx.MockTransport.
transport: httpx.AsyncBaseTransport | None = None


class PlaceLookupError(RuntimeError):
    """Places could not be searched. Carries no query text."""


def _context(properties: dict) -> str:
    """The area line under a place name, closest level first, without repeats."""
    seen: list[str] = []
    for part in (properties.get("district"), properties.get("city"),
                 properties.get("county"), properties.get("state")):
        if isinstance(part, str) and part and part != properties.get("name") and part not in seen:
            seen.append(part)
    return ", ".join(seen[:2])


async def search_places(query: str, limit: int, country: CountryRecord, lang: str = "en") -> list[dict]:
    query = query.strip()
    if len(query) < 2:
        return []
    settings = get_journey_settings()
    if not settings.photon_base_url:
        raise PlaceLookupError("place_search_not_configured")
    box = country.map_region.bounding_box
    try:
        async with httpx.AsyncClient(timeout=settings.photon_timeout_seconds,
                                     headers={"User-Agent": USER_AGENT}, transport=transport) as client:
            response = await client.get(f"{settings.photon_base_url.rstrip('/')}/api/", params={
                "q": query, "limit": min(limit, MAX_RESULTS),
                # Photon supports en/de/fr only; other interface languages get English names.
                "lang": lang if lang in ("en", "de", "fr") else "en",
                "bbox": f"{box.west},{box.south},{box.east},{box.north}",
            })
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError, TypeError):
        raise PlaceLookupError("place_search_unavailable") from None

    places: list[dict] = []
    seen: set[str] = set()
    for feature in payload.get("features", []) if isinstance(payload, dict) else []:
        properties = feature.get("properties") or {}
        coordinates = (feature.get("geometry") or {}).get("coordinates")
        name = properties.get("name")
        if not isinstance(name, str) or not name or not isinstance(coordinates, list) or len(coordinates) != 2:
            continue
        try:
            lng, lat = float(coordinates[0]), float(coordinates[1])  # GeoJSON is [lng, lat]
        except (TypeError, ValueError):
            continue
        if not (box.south <= lat <= box.north and box.west <= lng <= box.east):
            continue
        # One OSM feature can come back more than once (long roads), so the OSM
        # id alone is not unique; the position makes each suggestion distinct.
        identifier = f"{properties.get('osm_type', 'x')}{properties.get('osm_id', 'x')}-{lat:.5f},{lng:.5f}"
        if identifier in seen:
            continue
        seen.add(identifier)
        places.append({"id": identifier, "name": name[:200], "context": _context(properties)[:200],
                       "location": {"lat": lat, "lng": lng}})
    return places
