"""Owner A: the DBSCAN job. Clusters each country's eligible reports on a
schedule, and at once when a report is withdrawn or deleted (outbox events).

    python -m app.modules.hotspots.job        # one refresh now
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import get_args

from app.core.config import get_settings
from app.core.countries import get_country
from app.modules.hotspots.clustering import find_hotspots
from app.modules.hotspots.repository import fetch_eligible, uses_synthetic_data
from app.modules.hotspots.store import HotspotStore, Snapshot, SupabaseHotspotStore
from app.shared.schemas.hotspots import HotspotQuery, TimePeriodFilter

# The window the app asks for; other windows are clustered on request.
PRECOMPUTED_WINDOW_DAYS = 30
REFRESH_MINUTES = 15
# How often the loop looks for withdrawals between full refreshes.
POLL_SECONDS = 60

logger = logging.getLogger("safestep.jobs")


def countries() -> list[str]:
    return sorted(path.stem for path in get_settings().countries_dir.glob("*.json"))


def refresh(store: HotspotStore, now: datetime | None = None) -> int:
    """Recompute every snapshot. Returns the number of areas written."""
    # Read before clustering: a withdrawal arriving mid-run stays pending.
    pending = store.pending_invalidations()
    written = 0
    for code in countries():
        box = get_country(code).map_region.bounding_box
        for period in get_args(TimePeriodFilter):
            at = now or datetime.now(UTC)
            query = HotspotQuery(country=code, south=box.south, west=box.west, north=box.north, east=box.east,
                                 time_period=period, window_days=PRECOMPUTED_WINDOW_DAYS)
            clusters, suppressed = find_hotspots(fetch_eligible(query))
            store.write(code, period, PRECOMPUTED_WINDOW_DAYS, Snapshot(at, suppressed, clusters))
            written += len(clusters)
    store.mark_delivered(pending, datetime.now(UTC))
    return written


async def hotspot_refresh_loop(stop: asyncio.Event, *, make_store: Callable[[], HotspotStore] = SupabaseHotspotStore,
                               sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
                               poll_seconds: float = POLL_SECONDS, refresh_minutes: float = REFRESH_MINUTES) -> None:
    """Runs until shutdown. The first look comes after one poll, so starting the
    API never blocks on, or fails because of, the database."""
    every = max(1, round(refresh_minutes * 60 / poll_seconds))
    polls = every - 1  # a full refresh on the first look
    while not stop.is_set():
        await sleep(poll_seconds)
        if stop.is_set():
            break
        polls += 1
        try:
            if uses_synthetic_data():
                continue
            store = await asyncio.to_thread(make_store)
            if polls >= every or await asyncio.to_thread(store.pending_invalidations):
                await asyncio.to_thread(refresh, store)
                polls = 0
        except Exception:
            # Fixed event only. Requests keep clustering live until this recovers.
            logger.warning("hotspot refresh failed", extra={"job_name": "hotspot_refresh", "outcome": "failed"})
            polls = 0


def main() -> int:
    if uses_synthetic_data():
        print("Hotspots come from synthetic data here; nothing to precompute.")
        return 1
    print(f"Areas written: {refresh(SupabaseHotspotStore())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
