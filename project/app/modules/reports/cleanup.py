"""Content-free reporting expiry maintenance; no report content is inspected."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from app.modules.reports.repository import purge_expired_report_data

PURGE_INTERVAL_SECONDS = 15 * 60


async def run_report_purge(purge: Callable[[], object] = purge_expired_report_data, *, logger=None) -> None:
    """Run one bounded purge without allowing cleanup failure to stop the app."""
    try:
        await asyncio.to_thread(purge)
    except Exception:
        # Fixed event only: no exception text, content, identifiers or diagnostics.
        (logger if logger is not None else logging.getLogger("safestep")).warning("report_expiry_purge_failed")


async def report_purge_loop(stop: asyncio.Event, *, interval_seconds: int = PURGE_INTERVAL_SECONDS,
                            sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
                            purge: Callable[[], object] = purge_expired_report_data) -> None:
    """Purge at startup then once per interval until lifespan shutdown."""
    await run_report_purge(purge)
    while not stop.is_set():
        await sleep(interval_seconds)
        if not stop.is_set():
            await run_report_purge(purge)
