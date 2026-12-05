"""Content-free reporting expiry maintenance; no report content is inspected."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from app.modules.reports.repository import purge_expired_report_data
from app.modules.reports.repository import ReportAnalysisRepository

PURGE_INTERVAL_SECONDS = 15 * 60
ANALYSIS_SWEEP_INTERVAL_SECONDS = 15 * 60


async def run_report_analysis(report_id, country: str, region: str) -> None:
    """Retry through the same pipeline as a new report (the report graph, unless switched off)."""
    from app.agents.orchestrator.report_pipeline import run_report_analysis as run

    await run(report_id, country, region)


async def run_report_purge(purge: Callable[[], object] = purge_expired_report_data, *, logger=None) -> None:
    """Run one bounded purge without allowing cleanup failure to stop the app."""
    try:
        await asyncio.to_thread(purge)
    except Exception:
        # Fixed event only: no exception text, content, identifiers or diagnostics.
        (logger if logger is not None else logging.getLogger("safestep")).warning("report_expiry_purge_failed")


async def run_stale_analysis_sweep(
    *,
    repository: ReportAnalysisRepository | None = None,
    job_runner: Callable[[object, str, str], Awaitable[object]] = run_report_analysis,
    logger=None,
) -> None:
    """Re-run only pending analyses that have exceeded their five-minute lease window."""
    log = logger if logger is not None else logging.getLogger("safestep")
    repo = repository if repository is not None else ReportAnalysisRepository()
    try:
        stale = await asyncio.to_thread(repo.find_stale_pending_analyses)
    except Exception:
        log.warning("report_analysis_sweep_failed")
        return
    for item in stale:
        try:
            await job_runner(item.report_id, item.country, item.region)
        except Exception:
            log.warning("report_analysis_sweep_job_failed")
    await _retry_temporary_failures(repo, job_runner, log)


async def _retry_temporary_failures(repo, job_runner, log) -> None:
    """Re-run analyses that failed for a temporary reason (rate limit or timeout), at most
    twice per report. Their officer case is already open; a successful retry adds the analysis."""
    try:
        failed = await asyncio.to_thread(repo.find_retryable_failed_analyses)
    except Exception:
        # Includes a database without migration 020.
        log.warning("report_analysis_retry_sweep_failed")
        return
    for item in failed:
        try:
            retried = await asyncio.to_thread(repo.retry_report_analysis, item.report_id, item.country, item.region)
        except Exception:
            log.warning("report_analysis_retry_claim_failed")
            continue
        if not retried:
            continue
        try:
            await job_runner(item.report_id, item.country, item.region)
        except Exception:
            log.warning("report_analysis_retry_job_failed")


async def report_analysis_sweep_loop(
    stop: asyncio.Event,
    *,
    interval_seconds: int = ANALYSIS_SWEEP_INTERVAL_SECONDS,
    sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
    repository: ReportAnalysisRepository | None = None,
    job_runner: Callable[[object, str, str], Awaitable[object]] = run_report_analysis,
) -> None:
    """Sweep on startup and every fifteen minutes until lifespan shutdown."""
    await run_stale_analysis_sweep(repository=repository, job_runner=job_runner)
    while not stop.is_set():
        await sleep(interval_seconds)
        if not stop.is_set():
            await run_stale_analysis_sweep(repository=repository, job_runner=job_runner)


async def report_purge_loop(stop: asyncio.Event, *, interval_seconds: int = PURGE_INTERVAL_SECONDS,
                            sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
                            purge: Callable[[], object] = purge_expired_report_data) -> None:
    """Purge at startup then once per interval until lifespan shutdown."""
    await run_report_purge(purge)
    while not stop.is_set():
        await sleep(interval_seconds)
        if not stop.is_set():
            await run_report_purge(purge)
