"""Owner A: coarse names for hotspot centres, via Photon reverse geocoding.

Best effort throughout. A map that cannot name its areas is still a usable map,
so any failure yields None and is never cached. Only district/city-level
fields are used: naming an area after a street or building would undo the
aggregation floor in one line of JSON.
"""

import asyncio
import time

import httpx
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import PROJECT_DIR

# OpenStreetMap services reject anonymous clients; identify the app generically.
USER_AGENT = "SafeStep/0.1 (journey planner)"
TIMEOUT_SECONDS = 4.0
# A shared public geocoder: several lookups at once, never all at once.
CONCURRENCY = 4
CACHE_PRECISION = 2  # ~1.1 km, the report grid size
CACHE_LIMIT = 5_000
# The longest a map request waits for names it does not have yet.
WAIT_SECONDS = 1.0
RETRY_AFTER_SECONDS = 300.0

# Tests replace this with an httpx.MockTransport; production uses the network.
transport: httpx.AsyncBaseTransport | None = None
_cache: dict[tuple[float, float], str | None] = {}
_in_flight: set[tuple[float, float]] = set()
_tasks: set[asyncio.Task[None]] = set()
_paused_until = 0.0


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


def _key(point: tuple[float, float]) -> tuple[float, float]:
    return (round(point[0], CACHE_PRECISION), round(point[1], CACHE_PRECISION))


def _remember(key: tuple[float, float], label: str | None) -> None:
    if len(_cache) >= CACHE_LIMIT:
        del _cache[next(iter(_cache))]  # oldest first
    _cache[key] = label


async def _fill(base: str, wanted: dict[tuple[float, float], tuple[float, float]]) -> None:
    """Look the missing names up and cache them. Never raises.

    The first failure pauses every lookup, so an unreachable or rate-limiting
    geocoder is asked a handful of times, not once per area per request.
    """
    semaphore = asyncio.Semaphore(CONCURRENCY)

    async def one(client: httpx.AsyncClient, key: tuple[float, float], point: tuple[float, float]) -> None:
        global _paused_until
        async with semaphore:
            if time.monotonic() < _paused_until:
                return
            try:
                response = await client.get(f"{base}/reverse",
                                            params={"lat": point[0], "lon": point[1], "lang": "en"})
                response.raise_for_status()
                features = response.json().get("features") or []
                _remember(key, _label(features[0].get("properties") or {}) if features else None)
            except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError):
                _paused_until = time.monotonic() + RETRY_AFTER_SECONDS

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT},
                                     transport=transport) as client:
            await asyncio.gather(*(one(client, key, point) for key, point in wanted.items()))
    except (httpx.HTTPError, OSError, ValueError, TypeError):
        pass
    finally:
        _in_flight.difference_update(wanted)


async def area_names(centres: list[tuple[float, float]]) -> list[str | None]:
    """Labels for each centre, in order. Never raises, and never holds up the map.

    Known names come from the cache. Missing ones are looked up in the
    background, each only once however many requests want it; this call waits
    ``WAIT_SECONDS`` for them at most, and later calls get the rest.
    """
    settings = AreaNameSettings()
    if not centres or not settings.hotspot_area_names_enabled or not settings.photon_base_url:
        return [None] * len(centres)
    keys = [_key(point) for point in centres]
    wanted = {key: point for key, point in zip(keys, centres, strict=True)
              if key not in _cache and key not in _in_flight}
    if wanted and time.monotonic() >= _paused_until:
        _in_flight.update(wanted)
        task = asyncio.create_task(_fill(settings.photon_base_url.rstrip("/"), wanted))
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
    if any(key in _in_flight for key in keys):
        loop = asyncio.get_running_loop()
        running = [task for task in _tasks if task.get_loop() is loop]
        if running:  # waiting does not cancel what is still running
            await asyncio.wait(running, timeout=WAIT_SECONDS)
    return [_cache.get(key) for key in keys]


def reset() -> None:
    """Forget names, lookups and any pause (tests)."""
    global _paused_until
    _cache.clear()
    _in_flight.clear()
    _tasks.clear()
    _paused_until = 0.0
