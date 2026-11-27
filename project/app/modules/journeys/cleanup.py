"""Owner A: scheduled journey-data expiry; no row content is inspected or logged.

Deletes shared positions of ended or expired shares, ends abandoned journeys
and drops route advice (with its trace) past the retention period. Expired
links already answer 404 without this; the purge is what removes the data.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from app.modules.journeys.config import get_journey_settings
from app.modules.journeys.store import get_store


def purge_expired_journey_data() -> None:
    get_store().purge_expired(datetime.now(UTC))


async def journey_purge_loop(stop: asyncio.Event, *, interval_seconds: float | None = None,
                             sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
                             purge: Callable[[], object] = purge_expired_journey_data, logger=None) -> None:
    """Purge once per interval until lifespan shutdown. A failure never stops the app.

    The first run comes after one interval, so starting the API (or a test of
    it) does not touch the database.
    """
    interval = interval_seconds if interval_seconds is not None else get_journey_settings().journey_purge_minutes * 60
    while not stop.is_set():
        await sleep(interval)
        if stop.is_set():
            break
        try:
            await asyncio.to_thread(purge)
        except Exception:
            (logger or logging.getLogger("safestep")).warning("journey_expiry_purge_failed")
