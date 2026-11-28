"""Decision priorities preserve signals without treating them as proof of fraud."""

import pytest
from pydantic import ValidationError

from app.agents.integrity.decisions import (
    DecisionPolicy, IntegrityDecision, IntegrityFindings, decide_integrity,
)
from app.agents.integrity.duplicates import DuplicateCheckResult, DuplicateMatch
from app.agents.integrity.identifying_details import IdentifyingDetailResult, IdentifierFinding
from app.agents.integrity.missing_information import MissingInformationResult
from app.agents.integrity.spam import SpamCheckResult


def findings(**updates):
    return IntegrityFindings(**{
        "privacy": IdentifyingDetailResult(status="partial", patterns_checked=True),
        "duplicates": DuplicateCheckResult(status="checked"),
        "spam": SpamCheckResult(status="checked", burst_status="checked"),
        "information": MissingInformationResult(status="checked", unassessed_fields=()),
        **updates,
    })


def duplicate():
    return DuplicateCheckResult(status="checked", matches=(DuplicateMatch(
        report_id="previous", time_comparison="incident_date", location_comparison="grid"),))


def test_complete_tool_findings_continue_without_publication_or_truth_clearance():
    result = decide_integrity(findings())
    assert result.action == "continue_processing"
    assert not result.flags and not result.questions
    assert not result.publication_allowed
    assert result.text_assessment_required
    assert result.execution == "recommendation_only"
    assert "PRIVACY_COVERAGE_PARTIAL" in result.limitations


def test_supported_identifiers_take_priority_and_keep_other_flags():
    source = findings(privacy=IdentifyingDetailResult(status="partial", patterns_checked=True,
        findings=(IdentifierFinding(category="email_address", count=1),)), duplicates=duplicate(),
        information=MissingInformationResult(status="checked", missing_fields=("incident_time",), unassessed_fields=()))
    result = decide_integrity(source)
    assert result.action == "redact_and_recheck" and not result.questions
    assert result.flags == ("possible_identifying_details", "possible_duplicate")
    exhausted = decide_integrity(source, completed_retries=2)
    assert exhausted.action == "processing_error"
    assert "REPROCESSING_LIMIT_REACHED" in exhausted.reasons


def test_missing_fields_request_conditional_questions_without_losing_duplicate_or_burst_flags():
    source = findings(duplicates=duplicate(), spam=SpamCheckResult(status="checked", burst_status="checked",
        signals=("similar_report_burst",), burst_report_count=5), information=MissingInformationResult(
            status="checked", missing_fields=("incident_time", "approximate_location"), unassessed_fields=()))
    result = decide_integrity(source)
    assert result.action == "request_clarification"
    assert result.flags == ("possible_duplicate", "similar_report_burst")
    assert [question.field for question in result.questions] == ["incident_time", "approximate_location"]
    assert result.text_assessment_required


@pytest.mark.parametrize("signal", ["repeated_characters", "repeated_words", "repeated_passages",
                                   "excessive_links", "similar_report_burst"])
def test_spam_signal_alone_never_rejects_or_demands_a_rewrite(signal):
    result = decide_integrity(findings(spam=SpamCheckResult(
        status="checked", burst_status="checked", signals=(signal,))))
    assert result.action == "continue_processing"
    assert signal in result.flags
    assert not result.questions
    if signal != "similar_report_burst":
        assert "SPAM_USEFULNESS_NOT_ASSESSED" in result.limitations


def test_duplicate_alone_continues_without_counting_or_merging_reports():
    result = decide_integrity(findings(duplicates=duplicate()))
    assert result.action == "continue_processing" and result.flags == ("possible_duplicate",)


@pytest.mark.parametrize("tool", ["privacy", "duplicates", "spam", "information"])
def test_failed_tool_retries_then_stops_at_configured_limit(tool):
    constructors = {"privacy": IdentifyingDetailResult, "duplicates": DuplicateCheckResult,
                    "spam": SpamCheckResult, "information": MissingInformationResult}
    source = findings(**{tool: constructors[tool](status="unavailable")})
    for count in (0, 1):
        result = decide_integrity(source, completed_retries=count)
        assert result.action == "retry" and result.retries_remaining == 2 - count
    for count in (2, 3):
        result = decide_integrity(source, completed_retries=count)
        assert result.action == "processing_error" and result.retries_remaining == 0
        assert "TOOL_UNAVAILABLE" in result.reasons


def test_failures_take_priority_over_follow_up_but_preserve_confirmed_gaps_and_flags():
    result = decide_integrity(findings(duplicates=duplicate(), spam=SpamCheckResult(status="unavailable"),
        information=MissingInformationResult(status="checked", missing_fields=("incident_time",), unassessed_fields=())))
    assert result.action == "retry" and not result.questions
    assert result.flags == ("possible_duplicate",)
    assert result.missing_fields == ("incident_time",)


def test_partial_information_does_not_manufacture_questions_for_unknown_fields():
    result = decide_integrity(findings(information=MissingInformationResult(status="partial",
        missing_fields=("incident_description",), unassessed_fields=("incident_time", "approximate_location"))))
    assert result.action == "request_clarification"
    assert [question.field for question in result.questions] == ["incident_description"]
    assert result.unassessed_fields == ("incident_time", "approximate_location")


def test_unknown_information_blocks_by_default_and_can_be_explicitly_optional():
    source = findings(information=MissingInformationResult(status="partial",
        unassessed_fields=("incident_time", "approximate_location")))
    result = decide_integrity(source)
    assert result.action == "retry" and not result.questions
    optional = decide_integrity(source, policy=DecisionPolicy(require_complete_information=False))
    assert optional.action == "continue_processing"
    assert "INFORMATION_UNASSESSED" in optional.limitations
    assert not optional.publication_allowed


def test_truncated_or_incomplete_burst_history_is_disclosed_not_a_claim_of_uniqueness():
    result = decide_integrity(findings(duplicates=DuplicateCheckResult(status="checked", candidates_truncated=True),
        spam=SpamCheckResult(status="partial", burst_status="partial", candidates_truncated=True)))
    assert result.action == "continue_processing"
    assert "HISTORY_TRUNCATED" in result.limitations
    assert "BURST_HISTORY_INCOMPLETE" in result.limitations


def test_policy_limits_questions_without_hiding_other_missing_fields():
    source = findings(information=MissingInformationResult(status="checked", unassessed_fields=(),
        missing_fields=("incident_description", "incident_time", "approximate_location")))
    result = decide_integrity(source, policy=DecisionPolicy(max_follow_up_questions=1))
    assert len(result.questions) == 1 and len(result.missing_fields) == 3


@pytest.mark.parametrize("count", [-1, True, "1", 1.5])
def test_invalid_retry_state_is_not_coerced(count):
    result = decide_integrity(findings(), completed_retries=count)
    assert result.action == "processing_error" and result.reasons == ("INVALID_ASSESSMENT_INPUT",)


def test_zero_retries_policy_returns_processing_error_immediately():
    result = decide_integrity(findings(spam=SpamCheckResult(status="unavailable")), policy=DecisionPolicy(max_retries=0))
    assert result.action == "processing_error"


def test_corrupt_injected_findings_cannot_escape_as_reasons_or_questions():
    source = findings().model_copy(update={"spam": {"status": "private-content"}})
    result = decide_integrity(source)
    assert result.action == "processing_error"
    assert "private-content" not in result.model_dump_json()


def test_policy_and_output_invariants():
    with pytest.raises(ValidationError):
        DecisionPolicy(max_retries=True)
    with pytest.raises(ValidationError):
        DecisionPolicy(max_follow_up_questions=4)
    with pytest.raises(ValidationError):
        IntegrityDecision(action="request_clarification", reasons=("MISSING_INFORMATION",))
    with pytest.raises(ValidationError):
        IntegrityDecision(action="retry", reasons=("TOOL_UNAVAILABLE",))
