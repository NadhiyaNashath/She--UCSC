"""Report checks and rule-based recommendations; narrative assessment remains pending."""

import json

from collections.abc import Callable
from datetime import timedelta
from typing import ClassVar, Literal

from app.agents.base import Agent, LLMClient
from app.agents.groq_client import RouteLLMError
from app.agents.integrity.prompts import ROUTE_AUDIT_PROMPT
from app.modules.journeys.reasoning import (
    REQUIRED_FIX, assess_corridor, audit_route_pick, comparisons, prompt_row,
)
from app.agents.integrity.decisions import (
    DecisionPolicy, IntegrityDecision, IntegrityFindings, decide_integrity,
)
from app.agents.integrity.duplicates import (
    DEFAULT_TIME_WINDOW, DuplicateCheckResult, DuplicateContext, find_possible_duplicates,
    normalize_report_text, report_key,
)
from app.agents.integrity.history import load_duplicate_context
from app.agents.integrity.follow_up import (
    FollowUpSuggestionResult, suggest_follow_up_questions as prepare_follow_up_questions,
)
from app.agents.integrity.identifying_details import (
    IdentifyingDetailResult, check_identifying_details as inspect_identifying_details,
)
from app.agents.integrity.missing_information import (
    MissingInformationResult, ReportInformation, check_missing_information as inspect_missing_information,
)
from app.agents.integrity.spam import SpamCheckResult, SpamPolicy, check_spam_patterns
from app.agents.integrity.patterns import ReportPatternResult, pattern_result
from app.agents.integrity.redaction import (
    RedactionRecheckResult, redact_and_recheck as clean_and_recheck,
)
from app.shared.schemas.agent_message import AgentMessage, IntegrityOutput
from app.shared.schemas.case_record import CaseRecord, ReportRecord
from app.shared.schemas.common import AgentName


class IntegrityAgent(Agent):
    """Only propose review signals; tools never decide acceptance or rejection."""

    name: ClassVar[AgentName] = "integrity"

    def __init__(self, route_llm: LLMClient | None = None, *,
                 history_loader: Callable[[ReportRecord], DuplicateContext | None] | None = load_duplicate_context,
                 time_window: timedelta = DEFAULT_TIME_WINDOW, spam_policy: SpamPolicy | None = None,
                 decision_policy: DecisionPolicy | None = None):
        if not isinstance(time_window, timedelta) or time_window <= timedelta(0):
            raise ValueError("invalid_duplicate_time_window")
        self._route_llm = route_llm
        self.history_loader = history_loader
        self.time_window = time_window
        self.spam_policy = SpamPolicy() if spam_policy is None else SpamPolicy.model_validate(
            spam_policy.model_dump(warnings=False))
        self.decision_policy = DecisionPolicy() if decision_policy is None else DecisionPolicy.model_validate(
            decision_policy.model_dump(warnings=False))

    @classmethod
    def from_settings(cls) -> "IntegrityAgent":
        """Restore the existing optional route-only model audit configuration."""
        from app.core.config import get_settings
        from app.modules.journeys.config import get_journey_settings

        journeys, core = get_journey_settings(), get_settings()
        if journeys.route_audit_llm_enabled and core.groq_api_key:
            from app.agents.groq_client import GroqChatClient

            return cls(GroqChatClient(core.groq_api_key.get_secret_value(), journeys.route_advice_model,
                                      ROUTE_AUDIT_PROMPT))
        return cls()

    def _load_context(self, case_record: CaseRecord) -> tuple[
        DuplicateContext | None, Literal["not_checked", "unavailable"],
    ]:
        report = case_record.report
        if report is None or self.history_loader is None:
            return None, "not_checked"
        if (report.country, report.region) != (case_record.country, case_record.region):
            return None, "unavailable"
        try:
            # The source cannot mutate the CaseRecord, including through this argument.
            context = self.history_loader(report.model_copy(deep=True))
            if context is None:
                return None, "not_checked"
            context = DuplicateContext.model_validate(context.model_dump(warnings=False))
            current = context.current
            if (report_key(current.id), current.country, current.region) != (
                report_key(report.id), report.country, report.region
            ) or normalize_report_text(current.redacted_text) != normalize_report_text(report.redacted_text):
                return None, "unavailable"
            return context, "not_checked"
        except Exception:
            # Provider errors may contain report content or credentials. Return
            # a fixed status without logging, exposing or retaining the exception.
            return None, "unavailable"

    def _duplicates(self, context: DuplicateContext | None, missing_status: str) -> DuplicateCheckResult:
        if context is None:
            return DuplicateCheckResult(status=missing_status)
        try:
            return find_possible_duplicates(context, time_window=self.time_window)
        except Exception:
            return DuplicateCheckResult(status="unavailable")

    def _spam(self, context: DuplicateContext | None, missing_status: str) -> SpamCheckResult:
        if context is None:
            return SpamCheckResult(status=missing_status)
        try:
            return check_spam_patterns(context, policy=self.spam_policy)
        except Exception:
            return SpamCheckResult(status="unavailable")

    def check_duplicates(self, case_record: CaseRecord) -> DuplicateCheckResult:
        privacy = self.check_identifying_details(case_record)
        if privacy.possible_identifying_details or privacy.status != "partial":
            return DuplicateCheckResult(status="unavailable" if privacy.status == "unavailable" else "not_checked")
        return self._duplicates(*self._load_context(case_record))

    def check_spam(self, case_record: CaseRecord) -> SpamCheckResult:
        privacy = self.check_identifying_details(case_record)
        if privacy.possible_identifying_details or privacy.status != "partial":
            return SpamCheckResult(status="unavailable" if privacy.status == "unavailable" else "not_checked")
        return self._spam(*self._load_context(case_record))

    def check_identifying_details(self, case_record: CaseRecord) -> IdentifyingDetailResult:
        report = case_record.report
        if report is None:
            return IdentifyingDetailResult(status="not_checked")
        if (report.country, report.region) != (case_record.country, case_record.region):
            return IdentifyingDetailResult(status="unavailable")
        try:
            result = inspect_identifying_details(report.redacted_text)
            return IdentifyingDetailResult.model_validate(result.model_dump(warnings=False))
        except Exception:
            return IdentifyingDetailResult(status="unavailable")

    def _missing_information(
        self, case_record: CaseRecord, context: DuplicateContext | None, missing_status: str,
    ) -> MissingInformationResult:
        if case_record.report is None:
            return MissingInformationResult(status="not_checked")
        if context is None and missing_status == "unavailable":
            return MissingInformationResult(status="unavailable")
        try:
            metadata = ReportInformation()
            if context is not None:
                metadata = context.current_information or metadata
                current = context.current
                known_time = current.incident_at is not None or current.incident_date is not None
                known_location = current.grid_id is not None or current.district_id is not None
                if (known_time and metadata.incident_time_provided is False
                        or known_location and metadata.approximate_location_provided is False):
                    return MissingInformationResult(status="unavailable")
                # Supplied values establish presence even for older/injected
                # contexts. None alone never establishes that a field is missing.
                metadata = ReportInformation(
                    incident_time_provided=True if known_time else metadata.incident_time_provided,
                    approximate_location_provided=True if known_location else metadata.approximate_location_provided,
                )
            result = inspect_missing_information(case_record.report.redacted_text, metadata)
            return MissingInformationResult.model_validate(result.model_dump(warnings=False))
        except Exception:
            return MissingInformationResult(status="unavailable")

    def check_missing_information(self, case_record: CaseRecord) -> MissingInformationResult:
        if case_record.report is None:
            return MissingInformationResult(status="not_checked")
        privacy = self.check_identifying_details(case_record)
        if privacy.possible_identifying_details or privacy.status in ("not_checked", "unavailable"):
            return MissingInformationResult(status="unavailable" if privacy.status == "unavailable" else "not_checked")
        if privacy.status == "insufficient_text":
            return self._missing_information(case_record, None, "not_checked")
        return self._missing_information(case_record, *self._load_context(case_record))

    def suggest_follow_up_questions(self, case_record: CaseRecord) -> FollowUpSuggestionResult:
        """Prepare local suggestions; narrative review and question delivery are pending."""
        try:
            result = prepare_follow_up_questions(self.check_missing_information(case_record))
            return FollowUpSuggestionResult.model_validate(result.model_dump(warnings=False))
        except Exception:
            return FollowUpSuggestionResult(status="unavailable")

    def check_report_patterns(self, case_record: CaseRecord) -> ReportPatternResult:
        """Run only privacy preflight, duplicates and spam on one shared snapshot."""
        try:
            privacy = self.check_identifying_details(case_record)
            if privacy.possible_identifying_details:
                return ReportPatternResult(status="blocked", reason="SUPPORTED_IDENTIFIERS_REMAIN", privacy=privacy)
            if privacy.status == "insufficient_text":
                return ReportPatternResult(status="blocked", reason="TEXT_UNAVAILABLE", privacy=privacy)
            if privacy.status != "partial":
                return ReportPatternResult(status="unavailable", reason="PRIVACY_CHECK_UNAVAILABLE", privacy=privacy)
            context, missing_status = self._load_context(case_record)
            return pattern_result(privacy, self._duplicates(context, missing_status), self._spam(context, missing_status))
        except Exception:
            return ReportPatternResult(status="unavailable", reason="PATTERN_CHECK_UNAVAILABLE")

    def redact_and_recheck(self, case_record: CaseRecord) -> RedactionRecheckResult:
        """Return a checked text copy, without mutating the case or loading history."""
        report = case_record.report
        if report is None or case_record.route_tools or case_record.route_risk is not None:
            return RedactionRecheckResult(status="not_checked")
        if (report.country, report.region) != (case_record.country, case_record.region):
            return RedactionRecheckResult(status="unavailable")
        try:
            result = clean_and_recheck(report.redacted_text)
            return RedactionRecheckResult.model_validate(result.model_dump(warnings=False))
        except Exception:
            return RedactionRecheckResult(status="unavailable")

    def assess_report(self, case_record: CaseRecord, *, completed_retries: int = 0) -> IntegrityDecision:
        """Collect tools once and recommend an action, without changing the shared workflow."""
        if type(completed_retries) is not int or completed_retries < 0:
            return IntegrityDecision(action="processing_error", reasons=("INVALID_ASSESSMENT_INPUT",))
        if case_record.report is None:
            return IntegrityDecision(action="not_assessed", reasons=("NO_REPORT",))
        if case_record.route_tools or case_record.route_risk is not None:
            return IntegrityDecision(action="not_assessed", reasons=("ROUTE_ASSESSMENT_NOT_SUPPORTED",))
        if (case_record.report.country, case_record.report.region) != (case_record.country, case_record.region):
            return IntegrityDecision(action="processing_error", reasons=("REPORT_SCOPE_MISMATCH",))
        try:
            privacy = self.check_identifying_details(case_record)
            findings = IntegrityFindings(privacy=privacy)
            if not privacy.possible_identifying_details and privacy.status == "partial":
                context, missing_status = self._load_context(case_record)
                findings = IntegrityFindings(privacy=privacy,
                    duplicates=self._duplicates(context, missing_status),
                    spam=self._spam(context, missing_status),
                    information=self._missing_information(case_record, context, missing_status))
            elif privacy.status == "insufficient_text":
                findings = IntegrityFindings(privacy=privacy,
                    information=self._missing_information(case_record, None, "not_checked"))
            result = decide_integrity(findings, policy=self.decision_policy, completed_retries=completed_retries)
            return IntegrityDecision.model_validate(result.model_dump(warnings=False))
        except Exception:
            return IntegrityDecision(action="processing_error", reasons=("ASSESSMENT_UNAVAILABLE",))

    def run(self, case_record: CaseRecord) -> AgentMessage:
        if case_record.report is None and case_record.route_risk is not None:
            return self._audit_route(case_record)
        if case_record.report is None and case_record.route_context is not None:
            return self._assess_corridor(case_record)
        if case_record.report is not None and not case_record.route_tools and case_record.route_risk is None:
            privacy = self.check_identifying_details(case_record)
            if privacy.possible_identifying_details or privacy.status != "partial":
                reason = "POSSIBLE_IDENTIFYING_DETAILS" if privacy.possible_identifying_details else {
                    "not_checked": "IDENTIFYING_DETAIL_CHECK_NOT_RUN",
                    "insufficient_text": "IDENTIFYING_DETAIL_TEXT_UNAVAILABLE",
                    "unavailable": "IDENTIFYING_DETAIL_CHECK_UNAVAILABLE",
                }[privacy.status]
                return self._message(case_record, IntegrityOutput(
                    passed=False, request_reanalysis=False, reason=reason,
                ))
            context, missing_status = self._load_context(case_record)
            result = self._duplicates(context, missing_status)
            spam = self._spam(context, missing_status)
            information = self._missing_information(case_record, context, missing_status)
            reason = "POSSIBLE_DUPLICATE" if result.possible_duplicate else {
                "checked": "NO_DUPLICATE_IN_CANDIDATES",
                "not_checked": "DUPLICATE_CHECK_NOT_RUN",
                "insufficient_text": "DUPLICATE_TEXT_UNAVAILABLE",
                "unavailable": "DUPLICATE_CHECK_UNAVAILABLE",
            }[result.status]
            if spam.possible_spam:
                reason = "POSSIBLE_DUPLICATE_AND_SPAM" if result.possible_duplicate else "POSSIBLE_SPAM"
            elif context is not None and spam.status == "unavailable":
                reason = "POSSIBLE_DUPLICATE_SPAM_CHECK_UNAVAILABLE" if result.possible_duplicate else "SPAM_CHECK_UNAVAILABLE"
            elif not result.possible_duplicate and information.needs_more_information:
                reason = "MISSING_STRUCTURED_INFORMATION"
            elif not result.possible_duplicate and context is not None and information.status == "unavailable":
                reason = "MISSING_INFORMATION_CHECK_UNAVAILABLE"
            return self._message(case_record, IntegrityOutput(
                passed=False, request_reanalysis=False, reason=reason,
            ))
        # Route audits and all remaining checks retain their existing behavior.
        return self._message(case_record, IntegrityOutput(
            passed=False, request_reanalysis=False,
            reason="STUB: no integrity audit performed; approval withheld.",
        ))

    def _assess_corridor(self, case_record: CaseRecord) -> AgentMessage:
        areas = [a.model_dump(include={"report_count", "weight", "avoidable"}) for a in case_record.route_corridor]
        quality, reasons = assess_corridor(areas)
        return self._message(case_record, IntegrityOutput(
            passed=False, request_reanalysis=False, reason="corridor_assessed", verdict="assessed",
            reasons=reasons, evidence_quality=quality,
        ))

    def _audit_route(self, case_record: CaseRecord) -> AgentMessage:
        # Owner A: route advice audit (ARCHITECTURE 6.5). Fixed reason codes only.
        context = case_record.route_context
        language = context.language if context else "en"
        rows = [prompt_row(t) for t in case_record.route_tools]
        advice = case_record.route_risk.advice  # type: ignore[union-attr]
        pick = case_record.route_risk.recommended_route_id  # type: ignore[union-attr]
        passed, reason = audit_route_pick(advice, rows, pick, language)
        context_facts = {"recommended_route_id": pick, "evidence_quality": case_record.evidence_quality}
        # Only a model's wording needs a second reading: the rules' own draft is
        # built from the tool output.
        if passed and self._route_llm is not None and case_record.route_risk.by_model:  # type: ignore[union-attr]
            # The same worked-out differences the draft was written from.
            if any(row["route_id"] == pick for row in rows):
                context_facts["comparisons"] = comparisons(rows, pick, language)
            faithful = self._faithful(advice, rows, context_facts)
            if not faithful:
                passed, reason = False, "audit_unavailable" if faithful is None else "unfaithful_claim"
        return self._message(case_record, IntegrityOutput(
            passed=passed, request_reanalysis=False, reason=reason,
            verdict="pass" if passed else "reject", reasons=[] if passed else [reason],
            required=None if passed else REQUIRED_FIX.get(reason),
        ))

    def _faithful(self, advice: str, rows: list[dict], facts: dict | None = None) -> bool | None:
        """Model judgement, or None when it could not be asked. Anything but a clear
        yes fails the draft (fail closed)."""
        try:
            reply = json.loads(self._route_llm.complete(  # type: ignore[union-attr]
                json.dumps({"routes": rows, **(facts or {}), "draft": advice}, ensure_ascii=False)))
            return reply.get("faithful") is True
        except RouteLLMError:
            return None
        except Exception:
            return False
