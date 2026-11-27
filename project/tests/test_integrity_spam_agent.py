"""Spam-tool integration stays inside Integrity and never changes report decisions."""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

from app.agents.integrity import agent as integrity_module
from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.duplicates import DuplicateContext, DuplicateReport
from app.agents.integrity.spam import SpamPolicy
from app.agents.orchestrator.trace import apply_message, run_agent
from app.shared.schemas.case_record import CaseRecord, ReportRecord, RouteToolOutput

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)


def case(text):
    return CaseRecord(id="case-1", country="lk", region="western", report=ReportRecord(
        id="current", country="lk", region="western", redacted_text=text))


def context(text, count=0):
    current = DuplicateReport(id="current", country="lk", region="western", redacted_text=text,
                              received_at=NOW, grid_id="grid-1")
    return DuplicateContext(current=current, previous_reports=tuple(current.model_copy(update={
        "id": f"previous-{i}", "received_at": NOW - timedelta(seconds=i + 1)}) for i in range(count)))


def test_spam_only_flag_preserves_decision_and_does_not_request_incident_reanalysis():
    text = " ".join(f"https://example.invalid/private-{i}" for i in range(5))
    original = case(text)
    before = original.model_dump_json()
    loader = Mock(return_value=context(text))
    agent = IntegrityAgent(history_loader=loader)
    message = run_agent(agent, original, "integrity")
    assert message.content.reason == "POSSIBLE_SPAM"
    assert not message.content.passed and not message.content.request_reanalysis
    updated = apply_message(original, message)
    assert updated.decision == original.decision
    assert original.model_dump_json() == before
    assert "example.invalid" not in message.model_dump_json()
    assert all("example.invalid" not in entry.content for entry in updated.trace)
    loader.assert_called_once()  # Both tools share one validated history snapshot.


def test_duplicate_and_burst_spam_flags_can_coexist_without_rejection():
    text = "A fictional incident at the fictional station."
    agent = IntegrityAgent(history_loader=lambda report: context(text, count=4))
    message = agent.run(case(text))
    assert message.content.reason == "POSSIBLE_DUPLICATE_AND_SPAM"
    assert not message.content.request_reanalysis
    result = agent.check_spam(case(text))
    assert result.possible_spam and result.burst_report_count == 5


def test_no_spam_flag_keeps_the_existing_duplicate_result():
    text = "A fictional incident at the fictional station."
    agent = IntegrityAgent(history_loader=lambda report: context(text, count=1))
    assert agent.run(case(text)).content.reason == "POSSIBLE_DUPLICATE"
    assert not agent.check_spam(case(text)).possible_spam


def test_missing_or_failed_history_is_not_a_clean_spam_check():
    original = case("An ordinary fictional report.")
    assert IntegrityAgent(history_loader=None).check_spam(original).status == "not_checked"
    assert IntegrityAgent(history_loader=lambda report: None).check_spam(original).status == "not_checked"
    def fail(report):
        raise RuntimeError("fictional-private-credential-and-report")
    agent = IntegrityAgent(history_loader=fail)
    assert agent.check_spam(original).status == "unavailable"
    assert "fictional-private" not in agent.run(original).model_dump_json()


def test_tool_failure_is_sanitized_without_claiming_a_completed_audit(monkeypatch):
    text = "An ordinary fictional report."
    def fail(*args, **kwargs):
        raise RuntimeError("fictional-private-report")
    monkeypatch.setattr(integrity_module, "check_spam_patterns", fail)
    agent = IntegrityAgent(history_loader=lambda report: context(text))
    assert agent.run(case(text)).content.reason == "SPAM_CHECK_UNAVAILABLE"
    assert agent.check_spam(case(text)).status == "unavailable"


def test_checks_do_not_reuse_flags_between_runs():
    repeated = "fictionalword " * 20
    ordinary = "An ordinary fictional report."
    loader = Mock(side_effect=[context(repeated), context(ordinary)])
    agent = IntegrityAgent(history_loader=loader)
    assert agent.run(case(repeated)).content.reason == "POSSIBLE_SPAM"
    assert agent.run(case(ordinary)).content.reason == "NO_DUPLICATE_IN_CANDIDATES"
    assert loader.call_count == 2


def test_agent_accepts_an_explicit_spam_policy():
    text = "https://example.invalid/a https://example.invalid/b https://example.invalid/c"
    agent = IntegrityAgent(history_loader=lambda report: context(text), spam_policy=SpamPolicy(link_minimum=3))
    assert agent.check_spam(case(text)).possible_spam


def test_route_audit_behavior_is_unchanged_and_does_not_fetch_history():
    loader = Mock()
    original = case("fictionalword " * 20)
    original.route_tools = [RouteToolOutput(country="lk", region="western", route_id="route-1",
        time_minutes=10, distance_km=1, exposure_count=3)]
    message = IntegrityAgent(history_loader=loader).run(original)
    assert message.content.reason == "STUB: no integrity audit performed; approval withheld."
    loader.assert_not_called()
