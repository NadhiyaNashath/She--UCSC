"""Durable-worker transport tests; no live credentials, report writes or providers."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from app.agents.integrity import jobs
from app.agents.integrity.decisions import IntegrityDecision
from app.agents.integrity.patterns import ReportPatternResult
from app.shared.schemas.agent_message import AgentMessage, IntegrityOutput, IncidentAnalysisOutput

REPORT = "11111111-1111-4111-8111-111111111111"
TOKEN = "22222222-2222-4222-8222-222222222222"
JOB = {"report_id": REPORT, "country": "lk", "region": "western", "lease_token": TOKEN, "attempt": 1}
TEXT = "Fictional incident near a station."


def graph_message():
    return AgentMessage(case_id=REPORT, country="lk", region="western", sender="integrity",
        content=IntegrityOutput(passed=False, evidence_quality="limited", reason="CHECK_FLAGS_PRESENT",
                                reasons=["CHECK_FLAGS_PRESENT"]))


def test_graph_marker_preserves_scope_and_flags_without_report_text():
    client = Mock()
    client.rpc.return_value.execute.return_value.data = {"recorded": True}
    decision = IntegrityDecision(action="continue_processing", reasons=("NO_BLOCKING_TOOL_FINDING",),
                                 flags=("possible_duplicate", "similar_report_burst"))
    assert jobs.record_graph_check(graph_message(), decision, TOKEN, client_factory=lambda: client)
    name, payload = client.rpc.call_args.args
    assert name == "record_report_graph_integrity"
    assert (payload["p_report_id"], payload["p_country"], payload["p_region"], payload["p_generation_token"]) == (
        REPORT, "lk", "western", TOKEN)
    assert payload["p_flags"] == ["possible_spam", "possible_duplicate", "similar_report_burst"]
    assert set(payload["p_result"]) == {"passed", "evidence_quality", "request_reanalysis", "reason", "reasons"}
    assert TEXT not in str(payload)


def test_graph_marker_rejects_wrong_sender_before_database_access():
    factory = Mock()
    wrong = AgentMessage(case_id=REPORT, country="lk", region="western", sender="incident_analysis",
                         content=IncidentAnalysisOutput())
    with pytest.raises(ValueError, match="graph_integrity_message_required"):
        jobs.record_graph_check(wrong, IntegrityDecision(action="not_assessed", reasons=("NO_REPORT",)),
                                TOKEN, client_factory=factory)
    factory.assert_not_called()


def test_graph_marker_failure_is_sanitized_and_stale_result_is_false():
    client = Mock()
    decision = IntegrityDecision(action="not_assessed", reasons=("NO_REPORT",))
    client.rpc.side_effect = RuntimeError("private credential sentinel")
    with pytest.raises(RuntimeError, match="^report_graph_integrity_save_unavailable$") as error:
        jobs.record_graph_check(graph_message(), decision, TOKEN, client_factory=lambda: client)
    assert error.value.__suppress_context__
    client.rpc.side_effect = None
    client.rpc.return_value.execute.return_value.data = {"recorded": False}
    assert not jobs.record_graph_check(graph_message(), decision, TOKEN, client_factory=lambda: client)


def database(rows=None, claimed=JOB):
    client = Mock()
    client.rpc.return_value.execute.side_effect = [SimpleNamespace(data=claimed), SimpleNamespace(data=True)]
    query = client.table.return_value
    for method in ("select", "eq", "limit"):
        getattr(query, method).return_value = query
    query.execute.return_value = SimpleNamespace(data=[{
        "id": REPORT, "country": "lk", "region": "western", "redacted_source_text": TEXT,
    }] if rows is None else rows)
    return client, query


def test_no_pending_job_does_no_report_read():
    client, _ = database(claimed=None)
    agent_factory = Mock()
    assert not jobs.process_next_report(client_factory=lambda: client, agent_factory=agent_factory)
    client.table.assert_not_called()
    agent_factory.assert_not_called()


def test_job_reads_scoped_redacted_source_and_stores_only_typed_metadata():
    client, query = database()
    result = ReportPatternResult(status="unavailable", reason="PATTERN_CHECK_UNAVAILABLE")
    agent = Mock()
    agent.check_report_patterns.return_value = result
    assert jobs.process_next_report(client_factory=lambda: client, agent_factory=lambda: agent)
    client.table.assert_called_once_with("reports")
    query.select.assert_called_once_with("id,country,region,redacted_source_text")
    assert query.eq.call_args_list == [call("id", REPORT), call("country", "lk"),
                                      call("region", "western"), call("status", "received")]
    supplied_case = agent.check_report_patterns.call_args.args[0]
    assert supplied_case.report.redacted_text == TEXT
    name, payload = client.rpc.call_args.args
    assert name == "finish_report_integrity_check"
    assert payload == {"p_report_id": REPORT, "p_lease_token": TOKEN, "p_result": result.model_dump(mode="json")}
    assert TEXT not in str(payload)
    query.insert.assert_not_called()
    query.update.assert_not_called()
    query.delete.assert_not_called()


@pytest.mark.parametrize("rows", [[], [{"id": REPORT, "country": "lk", "region": "other", "redacted_source_text": TEXT}]])
def test_missing_withdrawn_or_wrong_scope_never_reaches_agent(rows):
    client, _ = database(rows=rows)
    factory = Mock()
    assert jobs.process_next_report(client_factory=lambda: client, agent_factory=factory)
    factory.assert_not_called()
    assert client.rpc.call_args.args[1]["p_result"]["status"] == "unavailable"


def test_agent_exception_or_malformed_output_is_sanitized():
    for outcome in (RuntimeError("private-report-and-credentials"), {"narrative": TEXT}):
        client, _ = database()
        agent = Mock()
        if isinstance(outcome, Exception):
            agent.check_report_patterns.side_effect = outcome
        else:
            agent.check_report_patterns.return_value = outcome
        jobs.process_next_report(client_factory=lambda: client, agent_factory=lambda: agent)
        stored = client.rpc.call_args.args[1]["p_result"]
        assert stored["status"] == "unavailable"
        assert "private" not in str(stored) and TEXT not in str(stored)


@pytest.mark.asyncio
async def test_database_failure_logs_fixed_event_without_diagnostics(caplog, monkeypatch):
    monkeypatch.setattr(jobs.logger, "handlers", [caplog.handler])
    process = Mock(side_effect=RuntimeError("private-credential"))
    await jobs.run_integrity_batch(process=process)
    assert "report_integrity_processing_unavailable" in caplog.text
    assert "private-credential" not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)
    process.assert_called_once()


@pytest.mark.asyncio
async def test_batch_stops_when_queue_empty_and_is_bounded():
    process = Mock(side_effect=[True, False])
    await jobs.run_integrity_batch(process=process, batch_size=10)
    assert process.call_count == 2
    process = Mock(return_value=True)
    await jobs.run_integrity_batch(process=process, batch_size=3)
    assert process.call_count == 3


@pytest.mark.asyncio
async def test_polling_loop_exits_on_shutdown(monkeypatch):
    stop = asyncio.Event()
    async def batch():
        stop.set()
    monkeypatch.setattr(jobs, "run_integrity_batch", batch)
    await asyncio.wait_for(jobs.report_integrity_loop(stop), timeout=1)


@pytest.mark.asyncio
async def test_enabled_worker_starts_and_stops_with_app_lifespan(monkeypatch):
    import main
    from app.core.config import Settings
    events = []
    async def worker(stop):
        events.append("started")
        try:
            await asyncio.Event().wait()
        finally:
            events.append("stopped")
    monkeypatch.setattr(main, "get_settings", lambda: Settings(app_env="test", report_purge_enabled=False,
        report_integrity_enabled=True))
    monkeypatch.setattr(main, "report_integrity_loop", worker)
    async with main.lifespan(main.create_app()):
        await asyncio.sleep(0)
        assert events == ["started"]
    assert events == ["started", "stopped"]
