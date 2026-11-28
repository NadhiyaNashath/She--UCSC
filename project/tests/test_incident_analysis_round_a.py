"""Focused tests for Round A incident-analysis schemas, escalation, and summaries."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.agents.incident_analysis.schemas import IncidentAnalysisOutput, sanitize_summary_en
from app.agents.orchestrator.rules import escalation_decision


def analysis(**changes) -> IncidentAnalysisOutput:
    payload = {
        "incident_type": "other",
        "severity": "medium",
        "confidence": 0.75,
        "red_flags": [],
        "missing_details": [],
        "summary_en": "Fictional summary.",
    }
    payload.update(changes)
    return IncidentAnalysisOutput.model_validate(payload)


@pytest.mark.parametrize(
    "flag",
    ["sexual_violence", "weapon", "injury", "threat_to_life", "minor_involved", "in_danger_now"],
)
def test_each_serious_red_flag_escalates_without_changing_agent_severity(flag):
    assert escalation_decision(analysis(severity="low", red_flags=[flag])) == (
        True, "high", "red_flag", "low",
    )


def test_high_severity_escalates_when_no_serious_flag_is_present():
    assert escalation_decision(analysis(severity="high")) == (
        True, "high", "high_severity", "high",
    )


def test_unknown_severity_does_not_escalate_without_a_serious_red_flag():
    assert escalation_decision(analysis(severity="unknown", confidence=0.99)) == (
        False, None, None, "unknown",
    )


def test_classifier_confidence_does_not_change_escalation():
    assert escalation_decision(analysis(severity="medium", confidence=0.49)) == (
        False, None, None, "medium",
    )
    assert escalation_decision(analysis(severity="medium", confidence=0.5)) == (
        False, None, None, "medium",
    )


def test_repeated_offender_alone_is_retained_without_escalation():
    result = analysis(red_flags=["repeated_offender"])
    assert result.red_flags == ["repeated_offender"]
    assert escalation_decision(result) == (False, None, None, "medium")


def test_severity_is_never_lowered():
    assert escalation_decision(analysis(severity="high", red_flags=["weapon"])) == (
        True, "high", "red_flag", "high",
    )


def test_red_flag_escalation_keeps_the_assessor_severity():
    assert escalation_decision(analysis(severity="medium", red_flags=["weapon"])) == (
        True, "high", "red_flag", "medium",
    )


def test_confidence_matches_database_range_and_two_decimal_scale():
    assert analysis(confidence=Decimal("0.50")).confidence == Decimal("0.50")
    for invalid in (-0.01, 1.01, 0.001, True, "0.5"):
        with pytest.raises(ValidationError):
            analysis(confidence=invalid)


def test_analysis_output_rejects_extra_fields_and_invalid_enums():
    with pytest.raises(ValidationError):
        analysis(unexpected="value")
    with pytest.raises(ValidationError):
        analysis(incident_type="not_a_database_enum")
    with pytest.raises(ValidationError):
        analysis(red_flags=["identity"])
    with pytest.raises(ValidationError):
        analysis(missing_details=["address"])


def test_summary_redaction_collapses_whitespace_and_masks_other_identifiers():
    assert sanitize_summary_en("  Fictional\taccount 199555001234 details. \n") == (
        "Fictional account [ID_1] details."
    )


@pytest.mark.parametrize(
    "summary",
    [
        "Fictional contact 0770000000.",
        "Fictional contact zero seven seven triple zero double zero double zero.",
        "Fictional contact fixture@example.test.",
    ],
)
def test_summary_rejects_phone_and_email_patterns(summary):
    with pytest.raises(ValueError):
        sanitize_summary_en(summary)


def test_summary_rejects_empty_and_overlong_values():
    with pytest.raises(ValueError):
        sanitize_summary_en(" \t\n ")
    with pytest.raises(ValueError):
        sanitize_summary_en("x" * 601)
