"""Deterministic Integrity recommendations, without executing workflow actions."""

from typing import Literal

from pydantic import Field, StrictBool, model_validator

from app.agents.integrity.duplicates import DuplicateCheckResult
from app.agents.integrity.follow_up import FollowUpSuggestion, suggest_follow_up_questions
from app.agents.integrity.identifying_details import IdentifyingDetailResult
from app.agents.integrity.missing_information import (
    InformationField, InformationModel, MissingInformationResult,
)
from app.agents.integrity.spam import SpamCheckResult, SpamSignal

Action = Literal[
    "continue_processing", "request_clarification", "redact_and_recheck",
    "retry", "processing_error", "not_assessed",
]
Flag = Literal["possible_duplicate", "possible_identifying_details"] | SpamSignal
Reason = Literal[
    "SUPPORTED_IDENTIFIERS_REMAIN", "REPROCESSING_LIMIT_REACHED", "TOOL_UNAVAILABLE",
    "CHECKS_INCOMPLETE", "MISSING_INFORMATION", "NO_BLOCKING_TOOL_FINDING",
    "INVALID_ASSESSMENT_INPUT", "ASSESSMENT_UNAVAILABLE", "NO_REPORT",
    "ROUTE_ASSESSMENT_NOT_SUPPORTED", "REPORT_SCOPE_MISMATCH",
]
Limitation = Literal[
    "PRIVACY_COVERAGE_PARTIAL", "DESCRIPTION_MEANING_NOT_ASSESSED",
    "INFORMATION_UNASSESSED", "BURST_HISTORY_INCOMPLETE", "HISTORY_TRUNCATED",
    "SPAM_USEFULNESS_NOT_ASSESSED",
]


class DecisionPolicy(InformationModel):
    max_retries: int = Field(default=2, ge=0, le=5, strict=True)
    max_follow_up_questions: int = Field(default=3, ge=1, le=3, strict=True)
    require_complete_information: StrictBool = True


class IntegrityFindings(InformationModel):
    privacy: IdentifyingDetailResult
    duplicates: DuplicateCheckResult = Field(default_factory=lambda: DuplicateCheckResult(status="not_checked"))
    spam: SpamCheckResult = Field(default_factory=lambda: SpamCheckResult(status="not_checked"))
    information: MissingInformationResult = Field(default_factory=lambda: MissingInformationResult(status="not_checked"))

    @model_validator(mode="after")
    def findings_were_checked(self):
        if self.duplicates.matches and self.duplicates.status != "checked":
            raise ValueError("duplicate_findings_not_checked")
        if self.spam.signals and self.spam.status not in ("checked", "partial"):
            raise ValueError("spam_findings_not_checked")
        return self


class IntegrityDecision(InformationModel):
    action: Action
    reasons: tuple[Reason, ...] = Field(min_length=1)
    flags: tuple[Flag, ...] = ()
    questions: tuple[FollowUpSuggestion, ...] = Field(default=(), max_length=3)
    missing_fields: tuple[InformationField, ...] = ()
    unassessed_fields: tuple[InformationField, ...] = ()
    limitations: tuple[Limitation, ...] = (
        "PRIVACY_COVERAGE_PARTIAL", "DESCRIPTION_MEANING_NOT_ASSESSED",
    )
    retries_remaining: int = Field(default=0, ge=0, le=5, strict=True)
    # Continuation is local processing, never publication/acceptance clearance.
    publication_allowed: Literal[False] = False
    text_assessment_required: Literal[True] = True
    execution: Literal["recommendation_only"] = "recommendation_only"

    @model_validator(mode="after")
    def consistent_action(self):
        if self.action == "request_clarification" and not self.questions:
            raise ValueError("clarification_has_no_questions")
        if self.action != "request_clarification" and self.questions:
            raise ValueError("questions_without_clarification")
        if self.action in ("retry", "redact_and_recheck") and self.retries_remaining == 0:
            raise ValueError("reprocessing_limit_reached")
        return self


def decide_integrity(
    findings: IntegrityFindings, *, policy: DecisionPolicy | None = None, completed_retries: int = 0,
) -> IntegrityDecision:
    """Choose one action and preserve every signal; no scores, bans or deletion.

    completed_retries counts reprocessing attempts, including redaction/rechecks.
    Caller persists that count; this function never schedules or runs a retry.
    Clarification questions remain conditional on later narrative assessment.
    """
    try:
        if type(completed_retries) is not int or completed_retries < 0:
            raise ValueError("invalid_retry_count")
        policy = DecisionPolicy() if policy is None else DecisionPolicy.model_validate(policy.model_dump(warnings=False))
        findings = IntegrityFindings.model_validate(findings.model_dump(warnings=False))
    except Exception:
        return IntegrityDecision(action="processing_error", reasons=("INVALID_ASSESSMENT_INPUT",))

    privacy, duplicates, spam, information = (
        findings.privacy, findings.duplicates, findings.spam, findings.information,
    )
    flags: list[Flag] = []
    if privacy.possible_identifying_details:
        flags.append("possible_identifying_details")
    if duplicates.possible_duplicate:
        flags.append("possible_duplicate")
    flags.extend(dict.fromkeys(spam.signals))
    limitations: list[Limitation] = ["PRIVACY_COVERAGE_PARTIAL", "DESCRIPTION_MEANING_NOT_ASSESSED"]
    if information.unassessed_fields:
        limitations.append("INFORMATION_UNASSESSED")
    if spam.burst_status != "checked":
        limitations.append("BURST_HISTORY_INCOMPLETE")
    if duplicates.candidates_truncated or spam.candidates_truncated:
        limitations.append("HISTORY_TRUNCATED")
    if any(signal != "similar_report_burst" for signal in spam.signals):
        limitations.append("SPAM_USEFULNESS_NOT_ASSESSED")
    remaining = max(0, policy.max_retries - completed_retries)

    def decision(action: Action, reason: Reason, questions=(), extra_reasons=()) -> IntegrityDecision:
        return IntegrityDecision(action=action, reasons=(reason, *extra_reasons), flags=tuple(flags),
            questions=questions, missing_fields=information.missing_fields,
            unassessed_fields=information.unassessed_fields, limitations=tuple(limitations),
            retries_remaining=remaining)

    def retry(reason: Reason) -> IntegrityDecision:
        if remaining:
            return decision("retry", reason)
        return decision("processing_error", reason, extra_reasons=("REPROCESSING_LIMIT_REACHED",))

    if privacy.possible_identifying_details:
        if remaining:
            return decision("redact_and_recheck", "SUPPORTED_IDENTIFIERS_REMAIN")
        return retry("SUPPORTED_IDENTIFIERS_REMAIN")
    if any(result.status == "unavailable" for result in (privacy, duplicates, spam, information)):
        return retry("TOOL_UNAVAILABLE")
    if privacy.status not in ("partial", "insufficient_text"):
        return retry("CHECKS_INCOMPLETE")
    # A confirmed gap can be improved even when other fields remain unknown.
    if information.needs_more_information:
        suggestions = suggest_follow_up_questions(information)
        if suggestions.status == "unavailable" or not suggestions.suggestions:
            return retry("TOOL_UNAVAILABLE")
        return decision("request_clarification", "MISSING_INFORMATION",
            suggestions.suggestions[:policy.max_follow_up_questions])
    if (privacy.status != "partial" or duplicates.status != "checked"
            or spam.status not in ("checked", "partial")
            or information.status not in ("checked", "partial")):
        return retry("CHECKS_INCOMPLETE")
    if policy.require_complete_information and information.unassessed_fields:
        return retry("CHECKS_INCOMPLETE")
    # Repetition, links and bursts alone do not prove an unusable or false report.
    return decision("continue_processing", "NO_BLOCKING_TOOL_FINDING")
