"""Owner A: coarse names for hotspot centres, via Photon reverse geocoding.

Best effort throughout. A map that cannot name its areas is still a usable map,
so any failure yields None and is never cached. Only district/city-level
fields are used: naming an area after a street or building would undo the
aggregation floor in one line of JSON.
"""

import asyncio

import httpx
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import PROJECT_DIR

# OpenStreetMap services reject anonymous clients; identify the app generically.
USER_AGENT = "SafeStep/0.1 (journey planner)"
TIMEOUT_SECONDS = 4.0
# A shared public geocoder: several lookups at once, never all at once.
CONCURRENCY = 4
CACHE_PRECISION = 2  # ~1.1 km, the report grid size
CACHE_LIMIT = 512

# Tests replace this with an httpx.MockTransport; production uses the network.
transport: httpx.AsyncBaseTransport | None = None
_cache: dict[tuple[float, float], str | None] = {}


class AreaNameSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_DIR / ".env", extra="ignore", env_ignore_empty=True)

    photon_base_url: str = "https://photon.komoot.io"
    hotspot_area_names_enabled: bool = True


def _label(properties: dict) -> str | None:
    """District- or city-level label, nothing finer."""
    seen: list[str] = []
    for part in (properties.get("district"), properties.get("city"),
                 properties.get("county"), properties.get("state")):
        if isinstance(part, str) and part and part not in seen:
            seen.append(part)
    return ", ".join(seen[:2]) or None


async def _one(client: httpx.AsyncClient, base: str, lat: float, lng: float) -> str | None:
    key = (round(lat, CACHE_PRECISION), round(lng, CACHE_PRECISION))
    if key in _cache:
        return _cache[key]
    try:
        response = await client.get(f"{base}/reverse", params={"lat": lat, "lon": lng, "lang": "en"})
        response.raise_for_status()
        features = response.json().get("features") or []
        label = _label(features[0].get("properties") or {}) if features else None
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        return None
    if len(_cache) < CACHE_LIMIT:
        _cache[key] = label
    return label


async def area_names(centres: list[tuple[float, float]]) -> list[str | None]:
    """Labels for each centre, in order. Never raises."""
    settings = AreaNameSettings()
    if not centres or not settings.hotspot_area_names_enabled or not settings.photon_base_url:
        return [None] * len(centres)
    base = settings.photon_base_url.rstrip("/")
    semaphore = asyncio.Semaphore(CONCURRENCY)

    async def run(client: httpx.AsyncClient, point: tuple[float, float]) -> str | None:
        async with semaphore:
            return await _one(client, base, *point)

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT},
                                     transport=transport) as client:
            return list(await asyncio.gather(*(run(client, point) for point in centres)))
    except (httpx.HTTPError, OSError, ValueError, TypeError):
        return [None] * len(centres)
