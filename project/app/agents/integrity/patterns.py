"""Metadata-only duplicate/spam findings for saved reports; no final decisions."""

from typing import Literal

from pydantic import Field, model_validator

from app.agents.integrity.duplicates import DuplicateCheckResult
from app.agents.integrity.identifying_details import IdentifyingDetailResult
from app.agents.integrity.missing_information import InformationModel
from app.agents.integrity.spam import SpamCheckResult, SpamSignal


class ReportPatternResult(InformationModel):
    status: Literal["completed", "partial", "blocked", "unavailable"]
    reason: Literal["CHECKED", "SUPPORTED_IDENTIFIERS_REMAIN", "PRIVACY_CHECK_UNAVAILABLE",
                    "TEXT_UNAVAILABLE", "PATTERN_CHECK_UNAVAILABLE", "PATTERN_CHECK_INCOMPLETE"]
    flags: tuple[Literal["possible_duplicate", "possible_spam"] | SpamSignal, ...] = ()
    privacy: IdentifyingDetailResult = Field(default_factory=lambda: IdentifyingDetailResult(status="not_checked"))
    duplicates: DuplicateCheckResult = Field(default_factory=lambda: DuplicateCheckResult(status="not_checked"))
    spam: SpamCheckResult = Field(default_factory=lambda: SpamCheckResult(status="not_checked"))

    @model_validator(mode="after")
    def checked_results(self):
        expected = []
        if self.duplicates.possible_duplicate:
            expected.append("possible_duplicate")
        if self.spam.possible_spam:
            expected.append("possible_spam")
            expected.extend(dict.fromkeys(self.spam.signals))
        if tuple(expected) != self.flags:
            raise ValueError("pattern_flags_mismatch")
        if self.status in ("completed", "partial"):
            if (self.privacy.status != "partial" or self.privacy.possible_identifying_details
                    or self.duplicates.status != "checked" or self.spam.status not in ("checked", "partial")
                    or self.reason != "CHECKED"):
                raise ValueError("pattern_checks_incomplete")
            if self.status == "completed" and (self.spam.status != "checked" or self.duplicates.candidates_truncated):
                raise ValueError("pattern_history_incomplete")
        return self


def pattern_result(privacy, duplicates, spam) -> ReportPatternResult:
    """Keep all findings, including partial checks and bounded-history disclosure."""
    privacy = IdentifyingDetailResult.model_validate(privacy.model_dump(warnings=False))
    duplicates = DuplicateCheckResult.model_validate(duplicates.model_dump(warnings=False))
    spam = SpamCheckResult.model_validate(spam.model_dump(warnings=False))
    flags = []
    if duplicates.possible_duplicate:
        flags.append("possible_duplicate")
    if spam.possible_spam:
        flags.append("possible_spam")
        flags.extend(dict.fromkeys(spam.signals))
    if duplicates.status == "unavailable" or spam.status == "unavailable":
        status, reason = "unavailable", "PATTERN_CHECK_UNAVAILABLE"
    elif duplicates.status == "checked" and spam.status in ("checked", "partial"):
        status, reason = ("partial" if spam.status == "partial" or duplicates.candidates_truncated else "completed"), "CHECKED"
    else:
        status, reason = "unavailable", "PATTERN_CHECK_INCOMPLETE"
    return ReportPatternResult(status=status, reason=reason, flags=tuple(flags),
                               privacy=privacy, duplicates=duplicates, spam=spam)
