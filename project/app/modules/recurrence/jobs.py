"""Durable scope queue: transaction-locked jobs survive restarts and concurrent workers."""
import asyncio
import logging

from app.core.db import get_admin_client

log = logging.getLogger("safestep.recurrence")


def process_next(*, client_factory=get_admin_client):
    result = client_factory().rpc("process_incident_pattern_job", {}).execute().data
    if not isinstance(result, dict) or type(result.get("processed")) is not bool:
        raise RuntimeError("recurrence_invalid_result")
    if result.get("failed"):
        log.warning("recurrence_job_failed")
    return result["processed"]


async def recurring_incident_loop(stop: asyncio.Event):
    sweep_ticks = 0
    while not stop.is_set():
        try:
            if sweep_ticks == 0:
                await asyncio.to_thread(lambda: get_admin_client().rpc("sweep_incident_patterns", {}).execute())
            # Bounded batches let shutdown and other tasks proceed.
            for _ in range(20):
                if stop.is_set() or not await asyncio.to_thread(process_next):
                    break
        except Exception:
            log.warning("recurrence_worker_unavailable")
        sweep_ticks = (sweep_ticks + 1) % 60
        try:
            await asyncio.wait_for(stop.wait(), timeout=5)
        except TimeoutError:
            pass
