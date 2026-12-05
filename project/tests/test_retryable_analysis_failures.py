"""M13: a temporary model failure (rate limit or timeout) still opens the officer case at once,
is marked retryable, and the sweep re-runs it at most twice (migration 020).

The database side is checked by tests/report_analysis_retry_smoke.sql.
"""

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.agents.incident_analysis.severity_assessor import MockSeverityAssessor
from app.modules.reports.analysis_review import MockIncidentAnalysisReviewer, MockIncidentAnalysisReviser
from app.modules.reports.cleanup import run_stale_analysis_sweep
from app.modules.reports.provider_tools import ProviderAdapterError
from app.modules.reports.repository import ReportAnalysisRepository, ReportRepositoryError
from test_report_graph import FakeReportDb, run as run_graph
from test_reporting_incident_analysis_review import (
    REPORT_ID, TOKEN, CapturedLogger, FakeRepository, analysis, assessment, make_job,
)
from test_reporting_incident_analysis_round_c import RecordingDb as _RecordingDb

MIGRATION = Path(__file__).parents[1] / "app/db/migrations/020_retryable_analysis_failures.sql"


class FailingClassifier:
    def __init__(self, error):
        self.error = error

    async def classify(self, **kwargs):
        raise self.error


class MarkingRepository(FakeRepository):
    def __init__(self, *, fail_error=None, mark_error=None):
        super().__init__()
        self.fail_error, self.mark_error = fail_error, mark_error

    def fail_report_analysis(self, *args):
        self.calls.append(("fail", args))
        if self.fail_error:
            raise self.fail_error

    def mark_report_analysis_retryable(self, *args):
        self.calls.append(("mark", args))
        if self.mark_error:
            raise self.mark_error


async def run_job(repository, classifier, assessor=None):
    logger = CapturedLogger()
    await make_job(repository, classifier, assessor or MockSeverityAssessor([assessment("medium")]),
                   MockIncidentAnalysisReviewer(), MockIncidentAnalysisReviser(), logger,
                   critic_enabled=False)(REPORT_ID, "lk", "western")
    return logger


class RecordingDb(_RecordingDb):
    """The shared recording double, plus the lt() filter the retry query uses."""

    def lt(self, *args, **kwargs):
        self.calls.append(("lt", args, kwargs))
        return self


def names(repository):
    return [call[0] for call in repository.calls if call[0] in ("fail", "mark", "complete")]


# --- the job ------------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [
    ProviderAdapterError("RATE_LIMITED"), ProviderAdapterError("PROCESSING_TIMEOUT"), asyncio.TimeoutError(),
])
async def test_a_temporary_failure_opens_the_case_then_is_marked_retryable(error):
    repository = MarkingRepository()
    logger = await run_job(repository, FailingClassifier(error))
    assert names(repository) == ["fail", "mark"]
    fail_args, mark_args = repository.calls[-2][1], repository.calls[-1][1]
    assert mark_args == (REPORT_ID, "lk", "western", TOKEN) and fail_args[3] == TOKEN
    assert "incident_analysis_failure_retryable" in logger.text


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [
    ProviderAdapterError("INCIDENT_ANALYSIS_FAILED"), ProviderAdapterError("VALIDATION_FAILED"),
    RuntimeError("fictional"),
])
async def test_other_failures_stay_final(error):
    repository = MarkingRepository()
    await run_job(repository, FailingClassifier(error))
    assert names(repository) == ["fail"]


@pytest.mark.asyncio
async def test_a_rate_limited_assessor_keeps_the_urgent_priority_and_is_retryable():
    class Assessor:
        async def assess(self, **kwargs):
            raise ProviderAdapterError("RATE_LIMITED")

    repository = MarkingRepository()
    classifier = SimpleNamespace(classify=lambda **kwargs: _value(analysis(severity="medium", red_flags=["weapon"])))
    await run_job(repository, classifier, Assessor())
    assert names(repository) == ["fail", "mark"]
    assert repository.calls[-2][1][-1] == "high"


async def _value(value):
    return value


@pytest.mark.asyncio
async def test_no_mark_when_the_case_could_not_be_opened():
    repository = MarkingRepository(fail_error=RuntimeError("database down"))
    await run_job(repository, FailingClassifier(ProviderAdapterError("RATE_LIMITED")))
    assert names(repository) == ["fail"]


@pytest.mark.asyncio
async def test_a_failed_mark_or_an_old_repository_leaves_the_failure_final_without_raising():
    repository = MarkingRepository(mark_error=ReportRepositoryError("repository_unavailable"))
    logger = await run_job(repository, FailingClassifier(ProviderAdapterError("RATE_LIMITED")))
    assert names(repository) == ["fail", "mark"] and "failure_retryable" not in logger.text
    old = FakeRepository()  # no mark method: a backend running against a database without 020
    await run_job(old, FailingClassifier(ProviderAdapterError("RATE_LIMITED")))
    assert [call[0] for call in old.calls if call[0] == "fail"] == ["fail"]


# --- the live report graph ---------------------------------------------------------------


class MarkingReportDb(FakeReportDb):
    def mark_report_analysis_retryable(self, report_id, country, region, generation_token):
        self.calls.append(("mark", generation_token))
        return True


@pytest.mark.asyncio
async def test_the_report_graph_passes_a_temporary_failure_on_as_retryable():
    db = MarkingReportDb()
    result = await run_graph(db, FailingClassifier(ProviderAdapterError("RATE_LIMITED")), [])
    assert result.outcome == "failed"
    assert [call[0] for call in db.calls if call[0] in ("fail", "mark")] == ["fail", "mark"]
    assert db.named("mark")[0][1] == db.named("fail")[0][1]
    assert "report_graph_failure_retryable" in result.log


@pytest.mark.asyncio
async def test_the_report_graph_keeps_other_failures_final():
    db = MarkingReportDb()
    result = await run_graph(db, FailingClassifier(RuntimeError("fictional")), [])
    assert result.outcome == "failed" and db.named("mark") == []


# --- the repository ----------------------------------------------------------------------


def test_repository_calls_the_020_functions_with_the_scope_and_token():
    database = RecordingDb([{"marked": True}, {"retried": True}])
    repository = ReportAnalysisRepository(client=database)
    assert repository.mark_report_analysis_retryable(REPORT_ID, "lk", "western", TOKEN) is True
    assert repository.retry_report_analysis(REPORT_ID, "lk", "western") is True
    rpcs = [call for call in database.calls if call[0] == "rpc"]
    assert rpcs[0][1:] == ("mark_report_analysis_retryable", {
        "p_report_id": str(REPORT_ID), "p_country": "lk", "p_region": "western", "p_generation_token": str(TOKEN)})
    assert rpcs[1][1:] == ("retry_report_analysis", {
        "p_report_id": str(REPORT_ID), "p_country": "lk", "p_region": "western"})


def test_retryable_query_takes_failed_marked_rows_with_retries_left_for_received_reports():
    row = {"report_id": str(REPORT_ID), "country": "lk", "region": "western", "reports": {"status": "received"}}
    database = RecordingDb([[row]])
    found = ReportAnalysisRepository(client=database).find_retryable_failed_analyses()
    for expected in (("eq", ("state", "failed"), {}), ("eq", ("retryable", True), {}),
                     ("lt", ("attempts", 2), {}), ("eq", ("reports.status", "received"), {}),
                     ("limit", (100,), {})):
        assert expected in database.calls
    assert next(call for call in database.calls if call[0] == "lte")[1][0] == "updated_at"
    assert [str(item.report_id) for item in found] == [str(REPORT_ID)]


# --- the sweep ---------------------------------------------------------------------------


class SweepRepository:
    def __init__(self, *, retryable=(), retried=True, retry_error=None):
        self.retryable, self.retried, self.retry_error = list(retryable), retried, retry_error
        self.retries = []

    def find_stale_pending_analyses(self):
        return []

    def find_retryable_failed_analyses(self):
        return self.retryable

    def retry_report_analysis(self, report_id, country, region):
        self.retries.append(report_id)
        if self.retry_error:
            raise self.retry_error
        return self.retried


def item(number):
    return SimpleNamespace(report_id=UUID(f"00000000-0000-4000-8000-{number:012d}"), country="lk", region="western")


@pytest.mark.asyncio
async def test_the_sweep_reruns_a_failure_only_after_claiming_the_retry():
    ran = []

    async def runner(*args):
        ran.append(args)

    await run_stale_analysis_sweep(repository=SweepRepository(retryable=[item(1), item(2)]), job_runner=runner)
    assert [args[0] for args in ran] == [item(1).report_id, item(2).report_id]

    ran.clear()
    await run_stale_analysis_sweep(repository=SweepRepository(retryable=[item(1)], retried=False), job_runner=runner)
    assert ran == []


@pytest.mark.asyncio
async def test_retry_errors_never_stop_the_sweep():
    logger, ran = CapturedLogger(), []

    async def runner(*args):
        ran.append(args)

    repository = SweepRepository(retryable=[item(1)], retry_error=ReportRepositoryError("repository_unavailable"))
    await run_stale_analysis_sweep(repository=repository, job_runner=runner, logger=logger)
    assert ran == [] and "report_analysis_retry_claim_failed" in logger.text

    class Before020(SweepRepository):
        def find_retryable_failed_analyses(self):
            raise ReportRepositoryError("repository_unavailable")

    await run_stale_analysis_sweep(repository=Before020(), job_runner=runner, logger=logger)
    assert "report_analysis_retry_sweep_failed" in logger.text


# --- the migration -----------------------------------------------------------------------


def compact(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def test_migration_caps_retries_and_rotates_the_token():
    sql = compact(MIGRATION.read_text(encoding="utf-8"))
    assert "add column attempts smallint not null default 0 check (attempts between 0 and 2)" in sql
    assert "add column retryable boolean not null default false" in sql
    assert ("set state = 'pending', retryable = false, attempts = a.attempts + 1, "
            "generation_token = gen_random_uuid()") in sql
    assert "a.state = 'failed' and a.retryable and a.attempts < 2" in sql
    assert "if not found or v_status <> 'received' then return jsonb_build_object('retried', false)" in sql
    assert "a.generation_token = p_generation_token and a.state = 'failed'" in sql


def test_migration_functions_are_service_role_only():
    sql = compact(MIGRATION.read_text(encoding="utf-8"))
    for signature in ("mark_report_analysis_retryable(uuid, text, text, uuid)",
                      "retry_report_analysis(uuid, text, text)"):
        assert f"revoke all on function public.{signature} from public, anon, authenticated" in sql
        assert f"grant execute on function public.{signature} to service_role" in sql
    assert sql.count("set search_path = ''") == 2
