"""Expiry scheduling uses mocked maintenance only; never a live database."""

import asyncio
import pytest

from app.modules.reports.cleanup import PURGE_INTERVAL_SECONDS, report_purge_loop, run_report_purge


@pytest.mark.asyncio
async def test_purge_loop_runs_startup_then_fifteen_minute_interval():
    calls, sleeps = [], []
    stop = asyncio.Event()

    def purge():
        calls.append("purge")

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        stop.set()  # mocked clock advances one interval, then shuts down.

    await report_purge_loop(stop, purge=purge, sleep=fake_sleep)
    assert calls == ["purge"]
    assert sleeps == [PURGE_INTERVAL_SECONDS]


@pytest.mark.asyncio
async def test_purge_failure_is_fixed_event_only():
    sensitive = "fictional content 0770000000 6.125 80.250"
    messages = []

    class Logger:
        def warning(self, message): messages.append(message)

    def failed_purge():
        raise RuntimeError(sensitive)

    await run_report_purge(failed_purge, logger=Logger())
    assert messages == ["report_expiry_purge_failed"]
    assert sensitive not in " ".join(messages)
