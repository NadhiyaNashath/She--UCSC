"""Owner A: place search for the journey planner, proxied to Photon (OpenStreetMap),
with Geoapify as the backup when Photon cannot be reached.

Proxied rather than called from the phone, so the provider and any future key
stay on the server, and place names and routes come from the same map data.
Results are restricted to the country's configured bounding box, so adding a
country needs no code change. Queries are never logged.
"""

import logging
import re
import time

import httpx

from app.core.countries import CountryRecord
from app.modules.journeys.config import get_journey_settings

USER_AGENT = "SafeStep/0.1 (journey planner)"
MAX_RESULTS = 8

# Required by Geoapify's free plan wherever its results are shown.
BACKUP_ATTRIBUTION = "Powered by Geoapify · © OpenStreetMap contributors"
# After Photon fails, go straight to the backup for a while: no waiting on, or
# hammering, a server that is refusing.
RETRY_PRIMARY_AFTER_SECONDS = 300.0
# Identical searches are answered from memory, to ask the free services less.
CACHE_SECONDS = 600.0
CACHE_LIMIT = 512

_primary_retry_at = 0.0
_cache: dict[tuple, tuple[float, list[dict]]] = {}


class _HideKeys(logging.Filter):
    """An HTTP library log line must not carry the key or what was searched."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if "apiKey=" in message:
            record.msg, record.args = re.sub(r"\?\S*apiKey=\S*", "?[redacted]", message), ()
        return True


logging.getLogger("httpx").addFilter(_HideKeys())


def reset() -> None:
    """Forget cached results and the pause on Photon (tests)."""
    global _primary_retry_at
    _primary_retry_at = 0.0
    _cache.clear()


# Tests replace this with an httpx.MockTransport.
transport: httpx.AsyncBaseTransport | None = None


logger = logging.getLogger("safestep")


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
    """Photon first; the backup when it fails and a key is configured."""
    global _primary_retry_at
    query = query.strip()
    if len(query) < 2:
        return []
    limit = min(limit, MAX_RESULTS)
    cache_key = (country.code, lang, limit, query.casefold())
    cached = _cache.get(cache_key)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]
    settings = get_journey_settings()
    backup = settings.geoapify_api_key is not None
    if not settings.photon_base_url and not backup:
        raise PlaceLookupError("place_search_not_configured")

    found: list[dict] | None = None
    if settings.photon_base_url and not (backup and time.monotonic() < _primary_retry_at):
        try:
            found = await _photon(query, limit, country, lang)
        except PlaceLookupError:
            if not backup:
                raise
            _primary_retry_at = time.monotonic() + RETRY_PRIMARY_AFTER_SECONDS
            logger.warning("primary place search unavailable", extra={"outcome": "backup"})
    if found is None:
        found = await _geoapify(query, limit, country, lang)
    if len(_cache) >= CACHE_LIMIT:
        _cache.clear()
    _cache[cache_key] = (time.monotonic(), found)
    return found


async def _get_json(url: str, params: dict, headers: dict | None = None) -> dict:
    settings = get_journey_settings()
    try:
        async with httpx.AsyncClient(timeout=settings.photon_timeout_seconds,
                                     headers={"User-Agent": USER_AGENT, **(headers or {})},
                                     transport=transport) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError, TypeError):
        # "from None": an HTTP error's text holds the URL, with the query and key.
        raise PlaceLookupError("place_search_unavailable") from None
    if not isinstance(payload, dict):
        raise PlaceLookupError("place_search_unavailable")
    return payload


def _place(name: object, context: str, lat: object, lng: object, country: CountryRecord,
           identifier: str, attribution: str | None = None) -> dict | None:
    """One suggestion, or None when it is unnamed, unplaced or outside the country."""
    box = country.map_region.bounding_box
    try:
        lat, lng = float(lat), float(lng)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not isinstance(name, str) or not name or not (box.south <= lat <= box.north and box.west <= lng <= box.east):
        return None
    # One OSM feature can come back more than once (long roads), so the OSM id
    # alone is not unique; the position makes each suggestion distinct.
    return {"id": f"{identifier}-{lat:.5f},{lng:.5f}", "name": name[:200], "context": context[:200],
            "location": {"lat": lat, "lng": lng}, "attribution": attribution}


def _unique(places: list[dict | None]) -> list[dict]:
    seen: dict[str, dict] = {}
    for place in places:
        if place:
            seen.setdefault(place["id"], place)
    return list(seen.values())


def _box(country: CountryRecord) -> str:
    box = country.map_region.bounding_box
    return f"{box.west},{box.south},{box.east},{box.north}"


async def _photon(query: str, limit: int, country: CountryRecord, lang: str) -> list[dict]:
    payload = await _get_json(f"{get_journey_settings().photon_base_url.rstrip('/')}/api/", {
        "q": query, "limit": limit,
        # Photon supports en/de/fr only; other interface languages get English names.
        "lang": lang if lang in ("en", "de", "fr") else "en",
        "bbox": _box(country),
    })
    found = []
    for feature in payload.get("features", []):
        properties = feature.get("properties") or {}
        coordinates = (feature.get("geometry") or {}).get("coordinates")
        if not isinstance(coordinates, list) or len(coordinates) != 2:
            continue
        lng, lat = coordinates  # GeoJSON is [lng, lat]
        found.append(_place(properties.get("name"), _context(properties), lat, lng, country,
                            f"{properties.get('osm_type', 'x')}{properties.get('osm_id', 'x')}"))
    return _unique(found)


async def _geoapify(query: str, limit: int, country: CountryRecord, lang: str) -> list[dict]:
    settings = get_journey_settings()
    payload = await _get_json(f"{settings.geoapify_base_url.rstrip('/')}/v1/geocode/autocomplete", {
        "text": query, "limit": limit, "lang": lang, "filter": f"rect:{_box(country)}", "format": "json",
        "apiKey": settings.geoapify_api_key.get_secret_value(),  # type: ignore[union-attr]
    })
    found = []
    for row in payload.get("results", []):
        if not isinstance(row, dict):
            continue
        name = row.get("name") or row.get("address_line1")
        # The same two levels Photon's results show: closest first, no repeats.
        parts: list[str] = []
        for part in (row.get("city"), row.get("county"), row.get("state")):
            if isinstance(part, str) and part and part != name and part not in parts:
                parts.append(part)
        found.append(_place(name, ", ".join(parts[:2]), row.get("lat"), row.get("lon"), country, "g",
                            BACKUP_ATTRIBUTION))
    return _unique(found)
