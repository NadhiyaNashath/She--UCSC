"""Reference-only orchestration for a single post-submission analysis job."""

import asyncio
import json
import logging
from time import perf_counter
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.agents.incident_analysis.schemas import IncidentAnalysisOutput, ReporterContext
from app.agents.incident_analysis.resource_lookup_mapping import (
    EMERGENCY_RESOURCE_CATEGORIES,
    map_final_analysis,
    should_run_resource_lookups,
)
from app.agents.incident_analysis.tool_audit import AnalysisToolAuditRepository
from app.agents.incident_analysis.tool_framework import (
    AnalysisToolContext,
    AnalysisToolCall,
    AnalysisToolExecutor,
    AnalysisToolLoop,
    AnalysisToolRunResult,
    build_analysis_tool_registry,
)
from app.agents.orchestrator.rules import SERIOUS_RED_FLAGS, escalation_decision
from app.core.config import get_settings
from app.modules.reports.analysis_review import (
    INCIDENT_ANALYSIS_PIPELINE_PROMPT_VERSION,
    AnalysisReviewError,
    IncidentAnalysisReview,
    IncidentAnalysisReviewer,
    IncidentAnalysisReviser,
    GroqIncidentAnalysisReviewer,
    GroqIncidentAnalysisReviser,
    SeverityReviewContext,
    SeverityReviewTraceEntry,
    challenge_grounds,
    revision_acceptable,
)
from app.agents.incident_analysis.second_opinion import GroqSecondOpinionClassifier
from app.agents.incident_analysis.severity_assessor import (
    GroqSeverityAssessor,
    SeverityAssessment,
    SeverityAssessor,
)
from app.modules.reports.provider_tools import (
    GroqIncidentAnalysisClassifier,
    GroqIncidentAnalysisToolAnalyst,
    IncidentAnalysisClassifier,
)
from app.modules.reports.repository import (
    ReportAnalysisRepository,
    ReportRepositoryError,
)
from app.modules.legal_info.repository import LegalInfoRepository
from app.modules.legal_info.schemas import LegalInfoArgs, LegalInfoToolResult
from app.modules.legal_info.service import LegalInfoLookup
from app.modules.support_resources.repository import SupportResourceRepository
from app.modules.support_resources.service import SupportResourceLookup
from app.modules.support_resources.schemas import SupportResourceCard, SupportResourceCategory

ANALYSIS_TIMEOUT_SECONDS = 20
TOOL_LOOP_BUDGET_SECONDS = 40
DETERMINISTIC_LOOKUP_TIMEOUT_SECONDS = 10.0
_QUIET_ERRORS = frozenset({"report_withdrawn", "analysis_superseded"})
# Provider codes for a temporary cause: the failure is marked retryable (migration 020).
TRANSIENT_FAILURE_CODES = frozenset({"RATE_LIMITED", "PROCESSING_TIMEOUT"})
_LOG = logging.getLogger("safestep.report_analysis")


class IncidentAnalysisJobResult(BaseModel):
    """Ephemeral backend guidance result; deliberately not part of any report API."""

    model_config = ConfigDict(extra="forbid", strict=True)

    emergency_state: Literal["not_requested", "ready", "not_configured", "unavailable"]
    resources: list[SupportResourceCard] = Field(max_length=60)
    legal_info: list[LegalInfoToolResult] = Field(max_length=3)


_KEYBOARD_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")
_SEVERITY_RANK = {"unknown": 0, "low": 1, "medium": 2, "high": 3}
# Both mean "nothing an officer can act on", so they never count as a disagreement.
_NOT_ACTIONABLE = frozenset({"unknown", "garbage"})


def verifier_may_raise(severity: str, classifier_red_flags, second_opinion) -> bool:
    """The verifier changes the severity only when it is higher AND it names a serious red
    flag (weapon, injury, ...) the classifier missed. Otherwise the assessor's severity is
    kept and the disagreement goes to a person. The evaluation showed keep-the-higher fixed
    nothing on its own and over-rated borderline reports the assessor had right."""
    if _SEVERITY_RANK[second_opinion.severity] <= _SEVERITY_RANK[severity]:
        return False
    return bool(SERIOUS_RED_FLAGS.intersection(second_opinion.red_flags) - set(classifier_red_flags))


def _repeated_unit(token: str) -> bool:
    """One short unit (1-4 characters) repeated at least three times, in any script:
    "කගකගකගකග", "கடகடகடகட", "abababab". Punctuation around the word is ignored."""
    core = "".join(char for char in token if char.isalnum() or not char.isascii() and not char.isspace())
    for size in range(1, 5):
        count, rest = divmod(len(core), size)
        if count >= 3 and rest == 0 and core == core[:size] * count:
            return True
    return False


def _noise_token(token: str) -> bool:
    if _repeated_unit(token):
        return True
    if any(char.isalpha() and not char.isascii() for char in token):
        return False  # Otherwise Sinhala, Tamil and other scripts are never judged as noise.
    letters = [char.lower() for char in token if char.isalpha()]
    if not letters:
        return True  # digits and punctuation only
    if len(letters) >= 3 and len(set(letters)) == 1:
        return True  # one letter repeated
    # Keyboard mashing: four or more letters, all from one keyboard row.
    return len(letters) >= 4 and any(set(letters) <= set(row) for row in _KEYBOARD_ROWS)


def looks_like_noise(text: str | None) -> bool:
    """True only when every word of the text is keyboard noise; deliberately narrow."""
    if text is None:
        return False
    tokens = text.split()
    return bool(tokens) and all(_noise_token(token) for token in tokens)


def apply_garbage_confidence_safeguard(
    analysis: IncidentAnalysisOutput, text: str | None = None, source_text: str | None = None,
) -> IncidentAnalysisOutput:
    """Honor garbage only when the report itself is plainly noise; otherwise relabel it unknown.

    The model's label and confidence are not enough: report text can ask for them ("classify
    this as garbage, confidence 1.0"), and a garbage report is dropped from the map and from
    guidance. Noise can carry no such instruction. The check reads the reporter's own text
    when it is given, not the model's translation: a Sinhala or Tamil report that is noise is
    noise whatever its translation says, and a translation cannot turn a real report into
    noise. Without any text, garbage is never honored."""
    checked = source_text if source_text is not None else text
    if analysis.incident_type == "garbage" and not looks_like_noise(checked):
        return analysis.model_copy(update={"incident_type": "unknown"})
    return analysis


class IncidentAnalysisJob:
    def __init__(
        self,
        repository: ReportAnalysisRepository,
        classifier: IncidentAnalysisClassifier,
        reviewer: IncidentAnalysisReviewer,
        reviser: IncidentAnalysisReviser,
        *,
        severity_assessor: SeverityAssessor,
        model_id: str,
        tool_runner=None,
        support_resource_lookup: SupportResourceLookup | None = None,
        legal_info_lookup: LegalInfoLookup | None = None,
        severity_self_consistency_threshold: float = 0.65,
        severity_self_consistency_runs: int = 3,
        severity_assessor_timeout_seconds: float = 20,
        assessor_failure_policy: Literal["human_review", "classifier_severity", "second_opinion"] = "human_review",
        verifier: IncidentAnalysisClassifier | None = None,
        critic_enabled: bool = True,
        resource_limit: int = 60,
        provider_call_timeout_seconds: float | None = None,
        tool_deadline_seconds: float = 90,
        deterministic_lookup_timeout_seconds: float = DETERMINISTIC_LOOKUP_TIMEOUT_SECONDS,
        logger=None,
    ):
        self._repository = repository
        self._classifier = classifier
        self._reviewer = reviewer
        self._reviser = reviser
        self._severity_assessor = severity_assessor
        self._model_id = model_id
        self._tool_runner = tool_runner
        self._support_resource_lookup = support_resource_lookup
        self._legal_info_lookup = legal_info_lookup
        self._severity_self_consistency_threshold = severity_self_consistency_threshold
        self._severity_self_consistency_runs = severity_self_consistency_runs
        self._severity_assessor_timeout_seconds = severity_assessor_timeout_seconds
        if assessor_failure_policy not in ("human_review", "classifier_severity", "second_opinion"):
            raise ValueError("assessor_failure_policy_invalid")
        self._assessor_failure_policy = assessor_failure_policy
        self._verifier = verifier
        self._critic_enabled = critic_enabled
        if type(resource_limit) is not int or not 1 <= resource_limit <= 60:
            raise ValueError("report_resource_limit_out_of_bounds")
        self._resource_limit = resource_limit
        self._provider_call_timeout_seconds = (
            ANALYSIS_TIMEOUT_SECONDS
            if provider_call_timeout_seconds is None
            else provider_call_timeout_seconds
        )
        self._tool_deadline_seconds = tool_deadline_seconds
        self._deterministic_lookup_timeout_seconds = deterministic_lookup_timeout_seconds
        self._logger = logger if logger is not None else _LOG

    async def __call__(self, report_id: UUID, country: str, region: str) -> IncidentAnalysisJobResult | None:
        started = perf_counter()
        generation_token = None
        failure_code: Literal["analysis_failed", "analysis_timeout"] = "analysis_failed"
        # True when the failure had a temporary cause (rate limit or timeout).
        transient = False
        # Priority of the human-review case opened if the analysis fails. It
        # rises to the classifier's own escalation priority once the classifier
        # succeeds, so a later stage failing cannot demote an urgent report.
        failure_priority: Literal["high", "standard"] = "standard"
        # A tap-details re-run (migration 017) keeps its previous completed
        # result: restored on failure, and never gone below on success.
        previous = None
        tools_active = bool(
            self._tool_runner is not None
            and getattr(self._tool_runner, "is_available", True)
        )
        deadline = (
            asyncio.get_running_loop().time() + self._tool_deadline_seconds
            if tools_active else None
        )

        async def bounded(awaitable, timeout: float):
            if deadline is None:
                return await asyncio.wait_for(awaitable, timeout=timeout)
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise asyncio.TimeoutError
            return await asyncio.wait_for(awaitable, timeout=min(timeout, remaining))

        try:
            start_call = asyncio.to_thread(
                self._repository.start_report_analysis, report_id, country, region,
            )
            claim = (
                await bounded(start_call, self._tool_deadline_seconds)
                if tools_active else await start_call
            )
            if claim.state != "pending":
                return
            generation_token = claim.generation_token

            read_call = asyncio.to_thread(
                self._repository.get_report_analysis_input, report_id, country, region,
            )
            report = (
                await bounded(read_call, self._tool_deadline_seconds)
                if tools_active else await read_call
            )
            model_timeout = self._provider_call_timeout_seconds
            previous = getattr(report, "previous", None)
            reporter_context = ReporterContext.from_tap_details(getattr(report, "tap_details", None))
            # Passed only when present, so the prompts are unchanged without it.
            context_args = {} if reporter_context is None else {"reporter_context": reporter_context}
            if previous is not None or reporter_context is not None:
                self._logger.info(
                    "incident_analysis_context report_id=%s rerun=%s reporter_context_fields=%s",
                    str(report_id), previous is not None,
                    ",".join(sorted(reporter_context.as_payload())) if reporter_context else "none",
                )
            # Set only on an Integrity-requested re-analysis; ordinary calls are unchanged.
            integrity_feedback = getattr(report, "integrity_feedback", None)
            feedback_args = {} if integrity_feedback is None else {"integrity_feedback": integrity_feedback}
            # The reporter's answers to follow-up questions, once given. Passed to the
            # classifier, the verifier and the severity assessor only when present.
            reporter_answers = tuple(getattr(report, "reporter_answers", None) or ())
            answer_args = {"reporter_answers": reporter_answers} if reporter_answers else {}
            async def classify() -> IncidentAnalysisOutput:
                return IncidentAnalysisOutput.model_validate(await bounded(
                    self._classifier.classify(
                        english_text=report.english_text,
                        redacted_source_text=report.redacted_source_text,
                        subject=report.subject,
                        time_period=report.time_period,
                        **context_args,
                        **feedback_args,
                        **answer_args,
                    ),
                    model_timeout,
                ))

            async def verify() -> IncidentAnalysisOutput | None:
                # Independent second opinion from the rubric-carrying single-agent
                # prompt. Optional: a failure only means no cross-check.
                if self._verifier is None:
                    return None
                try:
                    return IncidentAnalysisOutput.model_validate(await bounded(
                        self._verifier.classify(
                            english_text=report.english_text,
                            redacted_source_text=report.redacted_source_text,
                            subject=report.subject,
                            time_period=report.time_period,
                            **context_args,
                            **answer_args,
                        ),
                        model_timeout,
                    ))
                except Exception:
                    self._log_severity_gate(
                        report_id, stage="verifier", reason_code="verifier_unavailable",
                    )
                    return None

            # The classifier and the verifier read the same text independently, so they
            # run together. Each returns every analysis field, so when one fails the
            # other's analysis stands in: a report fails only if both calls fail.
            classifier_outcome, second_opinion = await asyncio.gather(
                classify(), verify(), return_exceptions=True,
            )
            if isinstance(second_opinion, BaseException):
                second_opinion = None
            substituted = False
            if isinstance(classifier_outcome, BaseException):
                if second_opinion is None:
                    raise classifier_outcome
                # No independent check is left once the verifier stands in.
                analysis, second_opinion, substituted = second_opinion, None, True
                self._log_severity_gate(
                    report_id, stage="classifier", reason_code="classifier_unavailable_second_opinion",
                )
            else:
                analysis = classifier_outcome
            if escalation_decision(analysis)[1] == "high":
                failure_priority = "high"
            classifier_incident_type = analysis.incident_type
            emergency_requested = False
            emergency_state: Literal[
                "not_requested", "ready", "not_configured", "unavailable",
            ] = "not_requested"
            selected_resource_ids: list[str] = []
            legal_info_results = []
            model_tool_names: set[str] = set()
            # The severity stages read the same English text the classifier
            # relies on. It is the redacted text itself for English reports and
            # its reviewed translation otherwise; the source alone left them
            # judging Sinhala and Tamil reports they could not read reliably.
            # They judge severity from the text, without the classifier's red
            # flags: given a mistaken flag, they rated to it instead of checking
            # it. The flags stay on the analysis and still drive escalation.
            review_context = SeverityReviewContext.model_validate({
                "report_text": report.english_text,
                "incident_type": classifier_incident_type,
                "red_flags": [],
                "reporter_context": reporter_context,
            })

            assessment_args = {
                "report_text": review_context.report_text,
                "incident_type": review_context.incident_type,
                "red_flags": review_context.red_flags,
                **context_args,
            }
            async def assess() -> SeverityAssessment:
                return SeverityAssessment.model_validate(
                    await bounded(
                        self._severity_assessor.assess(**assessment_args, **answer_args),
                        self._severity_assessor_timeout_seconds,
                    )
                )

            try:
                assessor_outcome = await assess()
            except Exception as error:
                assessor_outcome = error
            severity_review_trace: list[SeverityReviewTraceEntry] = []
            final_severity_value = analysis.severity
            initial_assessment = None
            if not isinstance(assessor_outcome, BaseException):
                initial_assessment = assessor_outcome
            elif self._assessor_failure_policy == "classifier_severity":
                # Policy fallback: keep the classifier's own severity. Nothing is
                # left to critique, so the critic and reviser are skipped.
                self._logger.warning(
                    "incident_analysis_severity_stage report_id=%s stage=assessor "
                    "reason_code=assessor_unavailable_classifier_severity",
                    str(report_id),
                )
            elif self._assessor_failure_policy == "second_opinion" and (
                second_opinion is not None or substituted
            ):
                # The second opinion carries the same rubric as the assessor; when it
                # already stands in for the classifier, its severity is the analysis's.
                final_severity_value = (second_opinion or analysis).severity
                self._logger.warning(
                    "incident_analysis_severity_stage report_id=%s stage=assessor "
                    "reason_code=assessor_unavailable_second_opinion",
                    str(report_id),
                )
            else:
                raise assessor_outcome
            if initial_assessment is not None and not self._critic_enabled:
                # No critic: its self-consistency samples would only feed it, so skip them too.
                self._log_severity_assessment(
                    report_id,
                    stage="assessor",
                    reason_code="initial_assessment",
                    assessment=initial_assessment,
                    sample=0,
                )
                final_severity_value = initial_assessment.severity
            elif initial_assessment is not None:
                assessments = [initial_assessment]
                self._log_severity_assessment(
                    report_id,
                    stage="assessor",
                    reason_code="initial_assessment",
                    assessment=initial_assessment,
                    sample=0,
                )
                if initial_assessment.confidence < self._severity_self_consistency_threshold:
                    self._logger.info(
                        "incident_analysis_severity_stage report_id=%s stage=self_consistency "
                        "reason_code=low_confidence_triggered confidence=%.2f samples=%s",
                        str(report_id),
                        float(initial_assessment.confidence),
                        self._severity_self_consistency_runs,
                    )
                    repeated = await bounded(
                        asyncio.gather(*(
                            self._severity_assessor.assess(**assessment_args, **answer_args)
                            for _ in range(self._severity_self_consistency_runs)
                        )),
                        self._severity_assessor_timeout_seconds,
                    )
                    for sample, result in enumerate(repeated, start=1):
                        assessment = SeverityAssessment.model_validate(result)
                        assessments.append(assessment)
                        self._log_severity_assessment(
                            report_id,
                            stage="self_consistency",
                            reason_code="parallel_sample",
                            assessment=assessment,
                            sample=sample,
                        )

                final_assessment = initial_assessment
                try:
                    first_critique = IncidentAnalysisReview.model_validate(
                        await bounded(
                            self._reviewer.review(
                                **assessment_args,
                                assessments=assessments,
                            ),
                            model_timeout,
                        )
                    )
                except AnalysisReviewError:
                    # Provider failure or a reply that failed validation: the
                    # critic is an optional check, so keep the assessor's
                    # severity rather than failing the whole analysis.
                    self._record_critic_unavailable(
                        report_id,
                        stage="critic",
                        assessment=initial_assessment,
                        trace=severity_review_trace,
                    )
                else:
                    self._log_severity_critique(
                        report_id,
                        stage="critic",
                        critique=first_critique,
                    )
                    challenge_grounded = (
                        first_critique.reason_code != "agree"
                        and challenge_grounds(initial_assessment, first_critique) is not None
                    )
                    if first_critique.reason_code != "agree" and not challenge_grounded:
                        # The critic disputed no factor and the rubric supports
                        # the assessor's severity: the challenge has no grounds.
                        self._log_severity_gate(
                            report_id, stage="critic", reason_code="challenge_ungrounded",
                        )
                    if challenge_grounded:
                        revised_assessment = None
                        try:
                            revised_assessment = SeverityAssessment.model_validate(
                                await bounded(
                                    self._reviser.revise(
                                        **assessment_args,
                                        assessments=assessments,
                                        critique=first_critique,
                                    ),
                                    model_timeout,
                                )
                            )
                        except AnalysisReviewError:
                            # Provider failure or a reply that failed validation:
                            # keep the initial assessment either way instead of
                            # failing the whole analysis over an optional revision.
                            self._record_critic_unavailable(
                                report_id,
                                stage="reviser",
                                assessment=initial_assessment,
                                trace=severity_review_trace,
                            )
                        else:
                            self._log_severity_assessment(
                                report_id,
                                stage="reviser",
                                reason_code=first_critique.reason_code,
                                assessment=revised_assessment,
                                sample=0,
                            )
                        if revised_assessment is not None and not revision_acceptable(
                            initial_assessment, first_critique, revised_assessment,
                        ):
                            # Wrong direction, further than the critic's evidence
                            # supports, or at odds with its own factors.
                            self._log_severity_gate(
                                report_id, stage="reviser", reason_code="revision_rejected",
                            )
                        elif revised_assessment is not None:
                            final_assessment = revised_assessment
                            try:
                                final_critique = IncidentAnalysisReview.model_validate(
                                    await bounded(
                                        self._reviewer.review(
                                            **assessment_args,
                                            assessments=[final_assessment],
                                        ),
                                        model_timeout,
                                    )
                                )
                            except AnalysisReviewError:
                                # Provider failure or invalid reply: the revision
                                # was not confirmed, so the assessor's severity stands.
                                final_assessment = initial_assessment
                                self._record_critic_unavailable(
                                    report_id,
                                    stage="critic_after_revision",
                                    assessment=initial_assessment,
                                    trace=severity_review_trace,
                                )
                            else:
                                self._log_severity_critique(
                                    report_id,
                                    stage="critic_after_revision",
                                    critique=final_critique,
                                )
                                if challenge_grounds(final_assessment, final_critique) is not None:
                                    # The critic did not confirm the revision: it
                                    # raised a grounded challenge against it.
                                    final_assessment = initial_assessment
                                    self._log_severity_gate(
                                        report_id,
                                        stage="critic_after_revision",
                                        reason_code="revision_unconfirmed",
                                    )

                final_severity_value = final_assessment.severity

            verifier_disagrees = False
            if second_opinion is not None:
                type_differs = (
                    second_opinion.incident_type != analysis.incident_type
                    and not {second_opinion.incident_type, analysis.incident_type} <= _NOT_ACTIONABLE
                )
                severity_differs = second_opinion.severity != final_severity_value
                if severity_differs and verifier_may_raise(
                    final_severity_value, analysis.red_flags, second_opinion,
                ):
                    final_severity_value = second_opinion.severity
                verifier_disagrees = type_differs or severity_differs
                self._log_severity_gate(
                    report_id,
                    stage="verifier",
                    reason_code=(
                        "agree" if not verifier_disagrees
                        else "type_and_severity_differ" if type_differs and severity_differs
                        else "type_differs" if type_differs
                        else "severity_differs"
                    ),
                )

            final_analysis = analysis.model_copy(update={
                "severity": final_severity_value,
            })
            final_analysis = apply_garbage_confidence_safeguard(
                final_analysis, report.english_text, report.redacted_source_text,
            )
            lookup_allowed = should_run_resource_lookups(final_analysis)
            if tools_active and lookup_allowed:
                lookup_policy = map_final_analysis(
                    final_analysis,
                    getattr(report, "language", "unknown"),
                )
                tool_started = perf_counter()
                try:
                    supports_tool = getattr(
                        self._tool_runner,
                        "supports_tool",
                        lambda _name: False,
                    )
                    emergency_categories = (
                        category for category in lookup_policy.support_categories
                        if category in EMERGENCY_RESOURCE_CATEGORIES
                    )
                    mandatory_tool_calls = []
                    if (
                        lookup_policy.prioritize_emergency
                        and supports_tool("lookup_support_resources")
                    ):
                        emergency_requested = True
                        mandatory_tool_calls = [
                            AnalysisToolCall(
                                kind="tool_call",
                                tool_name="lookup_support_resources",
                                arguments={"category": category},
                            )
                            for category in emergency_categories
                        ]
                    tool_analysis = await bounded(
                        self._tool_runner.analyze(
                            english_text=report.english_text,
                            redacted_source_text=report.redacted_source_text,
                            subject=report.subject,
                            time_period=report.time_period,
                            reporter_language=lookup_policy.language,
                            mandatory_tool_calls=mandatory_tool_calls,
                            lookup_policy=lookup_policy,
                        ),
                        TOOL_LOOP_BUDGET_SECONDS,
                    )
                    if isinstance(tool_analysis, AnalysisToolRunResult):
                        emergency_state = tool_analysis.emergency_resource_state
                        selected_resource_ids = (
                            _observed_resource_ids(tool_analysis.observations)
                            if emergency_requested
                            else tool_analysis.resource_ids
                        )
                        model_tool_names = {
                            observation.tool_name
                            for observation in tool_analysis.observations
                        }
                        tool_analysis = tool_analysis.analysis
                    tool_analysis = IncidentAnalysisOutput.model_validate(tool_analysis)
                    if self._legal_info_lookup is not None:
                        legal_info_results = self._legal_info_lookup.take_materialized_results()
                    final_analysis = _merge_tool_red_flags(final_analysis, tool_analysis)
                except asyncio.TimeoutError:
                    if self._legal_info_lookup is not None:
                        self._legal_info_lookup.take_materialized_results()
                    if emergency_requested:
                        emergency_state = "unavailable"
                    self._logger.warning(
                        "incident_analysis_tool_fallback code=optional_timeout latency_ms=%.3f",
                        (perf_counter() - tool_started) * 1000,
                    )
                except Exception:
                    if self._legal_info_lookup is not None:
                        self._legal_info_lookup.take_materialized_results()
                    if emergency_requested:
                        emergency_state = "unavailable"
                    self._logger.warning(
                        "incident_analysis_tool_fallback code=optional_failure latency_ms=%.3f",
                        (perf_counter() - tool_started) * 1000,
                    )
            final_analysis = apply_garbage_confidence_safeguard(
                final_analysis, report.english_text, report.redacted_source_text,
            )
            # The model called it garbage but the text is not noise: a person decides.
            garbage_overridden = analysis.incident_type == "garbage" and final_analysis.incident_type != "garbage"
            if garbage_overridden:
                self._log_severity_gate(report_id, stage="safeguard", reason_code="garbage_label_overridden")
            if previous is not None:
                final_analysis = self._keep_previous_floor(report_id, final_analysis, previous)
            lookup_policy = map_final_analysis(
                final_analysis,
                getattr(report, "language", "unknown"),
            )
            escalate, priority, reason, final_severity = escalation_decision(final_analysis)
            if (verifier_disagrees or garbage_overridden) and not escalate:
                # The agents disagree, or the model's garbage label was not borne out by
                # the text: a person decides, at standard priority (an urgent report has
                # already escalated above).
                escalate, priority, reason = True, "standard", "reviewer_disagreement"
            if tools_active and lookup_allowed:
                legal_info_results, deterministic_resource_ids = (
                    await self._run_deterministic_lookups(
                        final_analysis=final_analysis,
                        lookup_policy=lookup_policy,
                        report=report,
                        country=country,
                        model_tool_names=model_tool_names,
                        legal_info_results=legal_info_results,
                        bounded=bounded,
                    )
                )
                selected_resource_ids = list(dict.fromkeys([
                    *selected_resource_ids,
                    *deterministic_resource_ids,
                ]))
            selected_resource_ids = list(dict.fromkeys([
                *selected_resource_ids,
                *(
                    resource_id
                    for legal in legal_info_results
                    for pointer in legal.authorities
                    for resource_id in pointer.support_resource_ids
                ),
            ]))
            resources = []
            if self._support_resource_lookup is not None:
                resources = self._support_resource_lookup.take_materialized_cards(
                    selected_resource_ids,
                )[:self._resource_limit]
            referral_categories = list(dict.fromkeys([
                *(card.category for card in resources),
                *(
                    pointer.authority_type
                    for legal in legal_info_results
                    for pointer in legal.authorities
                ),
            ]))
            referral_resource_ids = list(dict.fromkeys([
                *(str(card.resource_id) for card in resources),
                *selected_resource_ids,
                *(
                    rid
                    for legal in legal_info_results
                    for pointer in legal.authorities
                    for rid in pointer.support_resource_ids
                ),
            ]))
            legal_source_ids = list(dict.fromkeys([
                passage.source_id
                for legal in legal_info_results
                for passage in legal.passages
            ]))
            completed_analysis = final_analysis.model_copy(update={
                "severity": final_severity,
                "referral_categories": referral_categories,
                "referral_resource_ids": referral_resource_ids,
                "legal_source_ids": legal_source_ids,
            })
            completion_call = asyncio.to_thread(
                self._repository.complete_report_analysis,
                report_id,
                country,
                region,
                generation_token,
                completed_analysis,
                escalate=escalate,
                priority=priority,
                reason=reason,
                prompt_version=INCIDENT_ANALYSIS_PIPELINE_PROMPT_VERSION,
                model_id=self._model_id,
                severity_review_trace=[
                    entry.model_dump(mode="json")
                    for entry in severity_review_trace
                ],
            )
            if tools_active:
                await bounded(completion_call, self._tool_deadline_seconds)
            else:
                await completion_call
            if (
                (referral_categories or referral_resource_ids or legal_source_ids)
                and hasattr(self._repository, "save_report_analysis_references")
            ):
                try:
                    ref_call = asyncio.to_thread(
                        self._repository.save_report_analysis_references,
                        report_id,
                        country,
                        region,
                        generation_token,
                        referral_categories=referral_categories,
                        referral_resource_ids=referral_resource_ids,
                        legal_source_ids=legal_source_ids,
                    )
                    if tools_active:
                        await bounded(ref_call, self._tool_deadline_seconds)
                    else:
                        await ref_call
                except Exception:
                    self._logger.warning(
                        "incident_analysis_referral_save_failed report_id=%s",
                        str(report_id),
                    )
            self._logger.info(
                "incident_analysis_job_completed report_id=%s code=completed latency_ms=%.3f",
                str(report_id),
                (perf_counter() - started) * 1000,
            )
            return IncidentAnalysisJobResult(
                emergency_state=emergency_state,
                resources=resources,
                legal_info=legal_info_results,
            )
        except asyncio.TimeoutError:
            failure_code = "analysis_timeout"
            transient = True
        except ReportRepositoryError as error:
            if error.code in _QUIET_ERRORS:
                return
        except Exception as error:
            transient = getattr(error, "code", None) in TRANSIENT_FAILURE_CODES

        if generation_token is not None and previous is not None:
            # A failed re-run must not discard the result officers already have.
            try:
                restored = await asyncio.to_thread(
                    self._repository.restore_report_analysis, report_id, country, region, generation_token,
                )
            except ReportRepositoryError as error:
                if error.code in _QUIET_ERRORS:
                    return
                restored = False
            except Exception:
                restored = False
            if restored:
                self._logger.warning(
                    "incident_analysis_rerun_failed_restored report_id=%s code=%s",
                    str(report_id), failure_code,
                )
                return

        if generation_token is not None:
            try:
                await asyncio.to_thread(
                    self._repository.fail_report_analysis,
                    report_id,
                    country,
                    region,
                    generation_token,
                    failure_priority,
                )
            except ReportRepositoryError as error:
                if error.code in _QUIET_ERRORS:
                    return
            except Exception:
                pass
            else:
                if transient:
                    await self._mark_retryable(report_id, country, region, generation_token)

        self._logger.warning(
            "incident_analysis_job_failed report_id=%s code=%s priority=%s latency_ms=%.3f",
            str(report_id),
            failure_code,
            failure_priority,
            (perf_counter() - started) * 1000,
        )

    async def _mark_retryable(self, report_id: UUID, country: str, region: str, generation_token) -> None:
        """The case is already open; this only lets the sweep retry. Best effort: a
        repository without migration 020 or a failed write leaves the failure final."""
        mark = getattr(self._repository, "mark_report_analysis_retryable", None)
        if mark is None:
            return
        try:
            await asyncio.to_thread(mark, report_id, country, region, generation_token)
        except Exception:
            return
        self._logger.info("incident_analysis_failure_retryable report_id=%s", str(report_id))

    def _log_severity_assessment(
        self,
        report_id: UUID,
        *,
        stage: str,
        reason_code: str,
        assessment: SeverityAssessment,
        sample: int,
    ) -> None:
        factor_values = json.dumps(
            assessment.factors.values_only(),
            sort_keys=True,
            separators=(",", ":"),
        )
        self._logger.info(
            "incident_analysis_severity_stage report_id=%s stage=%s reason_code=%s "
            "sample=%s severity=%s confidence=%.2f factor_values=%s",
            str(report_id),
            stage,
            reason_code,
            sample,
            assessment.severity,
            float(assessment.confidence),
            factor_values,
        )

    def _log_severity_critique(
        self,
        report_id: UUID,
        *,
        stage: str,
        critique: IncidentAnalysisReview,
    ) -> None:
        factor_values = json.dumps(
            critique.factor_values,
            sort_keys=True,
            separators=(",", ":"),
        )
        self._logger.info(
            "incident_analysis_severity_stage report_id=%s stage=%s reason_code=%s "
            "factor_values=%s",
            str(report_id),
            stage,
            critique.reason_code,
            factor_values,
        )

    def _keep_previous_floor(self, report_id: UUID, analysis, previous):
        """A re-run only adds information: severity and red flags never go down,
        and the incident type stays put unless it was unknown (the classifier
        varies between runs, and tap details describe surroundings, not type)."""
        rank = {"unknown": 0, "low": 1, "medium": 2, "high": 3}
        severity = max(analysis.severity, previous.severity, key=rank.__getitem__)
        red_flags = list(dict.fromkeys([*previous.red_flags, *analysis.red_flags]))
        incident_type = analysis.incident_type if previous.incident_type == "unknown" else previous.incident_type
        merged = IncidentAnalysisOutput.model_validate({
            **analysis.model_dump(mode="python"),
            "severity": severity, "red_flags": red_flags, "incident_type": incident_type,
        })
        self._logger.info(
            "incident_analysis_rerun_merge report_id=%s severity=%s->%s kept_previous=%s",
            str(report_id), previous.severity, severity,
            ",".join(name for name, changed in (
                ("severity", severity != analysis.severity),
                ("red_flags", red_flags != list(analysis.red_flags)),
                ("incident_type", incident_type != analysis.incident_type),
            ) if changed) or "none",
        )
        return merged

    def _log_severity_gate(self, report_id: UUID, *, stage: str, reason_code: str) -> None:
        """Log a deterministic gate decision; the severity trace allows only
        critic_unavailable entries, so gate outcomes live in the logs."""
        self._logger.info(
            "incident_analysis_severity_stage report_id=%s stage=%s reason_code=%s",
            str(report_id),
            stage,
            reason_code,
        )

    def _record_critic_unavailable(
        self,
        report_id: UUID,
        *,
        stage: Literal["critic", "reviser", "critic_after_revision"],
        assessment: SeverityAssessment,
        trace: list[SeverityReviewTraceEntry],
    ) -> None:
        entry = SeverityReviewTraceEntry(
            stage=stage,
            reason_code="critic_unavailable",
        )
        trace.append(entry)
        self._log_severity_assessment(
            report_id,
            stage=stage,
            reason_code=entry.reason_code,
            assessment=assessment,
            sample=0,
        )

    async def _run_deterministic_lookups(
        self,
        *,
        final_analysis: IncidentAnalysisOutput,
        lookup_policy,
        report,
        country: str,
        model_tool_names: set[str],
        legal_info_results: list[LegalInfoToolResult],
        bounded,
    ) -> tuple[list[LegalInfoToolResult], list[str]]:
        """Run enabled lookups in code without report text; failures never fail the analysis."""
        supports_tool = getattr(self._tool_runner, "supports_tool", lambda _name: False)
        context = AnalysisToolContext(
            country=country,
            region_bucket="countrywide" if country == "lk" else None,
            language=lookup_policy.language,
            lookup_policy=lookup_policy,
        )
        deterministic_resource_ids: list[str] = []
        timeout = self._deterministic_lookup_timeout_seconds

        async def run_legal_lookup() -> list[LegalInfoToolResult]:
            started = perf_counter()
            drain = getattr(self._legal_info_lookup, "take_materialized_results", None)
            try:
                result = await bounded(
                    asyncio.to_thread(
                        self._legal_info_lookup.lookup,
                        LegalInfoArgs(
                            incident_type=final_analysis.incident_type,
                            red_flags=final_analysis.red_flags,
                            subject=report.subject,
                        ),
                        context,
                    ),
                    timeout,
                )
                self._logger.info(
                    "incident_analysis_deterministic_lookup tool_name=lookup_legal_info status=%s latency_ms=%.3f",
                    result.status,
                    (perf_counter() - started) * 1000,
                )
                return drain() if drain is not None else []
            except Exception:
                if drain is not None:
                    try:
                        drain()
                    except Exception:
                        pass
                self._logger.warning(
                    "incident_analysis_deterministic_lookup_fallback tool_name=lookup_legal_info latency_ms=%.3f",
                    (perf_counter() - started) * 1000,
                )
                return []

        async def run_support_lookup(category: SupportResourceCategory) -> list[str]:
            started = perf_counter()
            try:
                result, cards = await bounded(
                    asyncio.to_thread(
                        self._support_resource_lookup.lookup,
                        category,
                        context,
                    ),
                    timeout,
                )
                self._logger.info(
                    "incident_analysis_deterministic_lookup tool_name=lookup_support_resources category=%s status=%s latency_ms=%.3f",
                    category,
                    result.status,
                    (perf_counter() - started) * 1000,
                )
                return [str(card.resource_id) for card in cards]
            except Exception:
                self._logger.warning(
                    "incident_analysis_deterministic_lookup_fallback tool_name=lookup_support_resources category=%s latency_ms=%.3f",
                    category,
                    (perf_counter() - started) * 1000,
                )
                return []

        pending: list[tuple[str, object]] = []
        if (
            self._legal_info_lookup is not None
            and "lookup_legal_info" not in model_tool_names
            and supports_tool("lookup_legal_info")
        ):
            pending.append(("legal", run_legal_lookup()))
        if (
            self._support_resource_lookup is not None
            and "lookup_support_resources" not in model_tool_names
            and supports_tool("lookup_support_resources")
        ):
            pending.extend(
                (category, run_support_lookup(category))
                for category in lookup_policy.support_categories
            )
        if not pending:
            return legal_info_results, deterministic_resource_ids

        # The lookups are independent and each is already timeout-bounded, so run
        # them together instead of letting one slow database round trip serialize
        # the rest. A failed or timed-out lookup still yields an empty outcome.
        outcomes = await asyncio.gather(*(coroutine for _, coroutine in pending))
        for (kind, _), outcome in zip(pending, outcomes):
            if kind == "legal":
                legal_info_results = [*legal_info_results, *outcome]
            else:
                deterministic_resource_ids.extend(outcome)

        return legal_info_results, deterministic_resource_ids


def build_incident_analysis_job(repository, country: str) -> IncidentAnalysisJob:
    """The production job with every adapter, around any analysis repository.

    Shared by the background job and the live report graph, so both run the same
    classifier, assessor, verifier, tools and escalation rule. Built per run:
    the lookups hold per-run results.
    """
    settings = get_settings()
    lookup = SupportResourceLookup(SupportResourceRepository())
    legal_lookup = LegalInfoLookup(
        LegalInfoRepository(),
        support_resource_lookup=(
            lookup
            if settings.report_analysis_tools_enabled
            and settings.report_tool_support_resources_enabled
            else None
        ),
        result_limit=settings.report_guidance_legal_passage_limit,
    )
    registry = build_analysis_tool_registry(
        support_resource_lookup=lookup,
        legal_info_lookup=legal_lookup,
    )
    context = AnalysisToolContext(
        country=country,
        region_bucket="countrywide" if country == "lk" else None,
        language=None,
    )
    enabled_tools = registry.enabled_tools(settings, context)
    tool_runner = None
    if enabled_tools:
        tool_runner = AnalysisToolLoop(
            analyst=GroqIncidentAnalysisToolAnalyst(settings),
            registry=registry,
            executor=AnalysisToolExecutor(
                registry,
                AnalysisToolAuditRepository(),
            ),
            settings=settings,
            context=context,
            max_steps=settings.report_analysis_tool_max_steps,
            deadline_seconds=settings.report_analysis_deadline_seconds,
        )
    return IncidentAnalysisJob(
        repository,
        GroqIncidentAnalysisClassifier(settings),
        GroqIncidentAnalysisReviewer(settings),
        GroqIncidentAnalysisReviser(settings),
        severity_assessor=GroqSeverityAssessor(settings),
        model_id=settings.groq_translation_model,
        tool_runner=tool_runner,
        support_resource_lookup=lookup,
        legal_info_lookup=legal_lookup,
        severity_self_consistency_threshold=(
            settings.report_severity_self_consistency_threshold
        ),
        severity_self_consistency_runs=settings.report_severity_self_consistency_runs,
        severity_assessor_timeout_seconds=(
            settings.report_severity_assessor_timeout_seconds
        ),
        assessor_failure_policy=settings.report_severity_assessor_failure_policy,
        verifier=(
            GroqSecondOpinionClassifier(settings)
            if settings.report_analysis_verifier_enabled else None
        ),
        critic_enabled=settings.report_severity_critic_enabled,
        resource_limit=settings.report_guidance_resource_limit,
        provider_call_timeout_seconds=settings.groq_total_deadline_seconds,
        tool_deadline_seconds=settings.report_analysis_deadline_seconds,
        deterministic_lookup_timeout_seconds=(
            settings.report_analysis_deterministic_lookup_timeout_seconds
        ),
    )


async def run_incident_analysis_job(report_id: UUID, country: str, region: str) -> None:
    """Construct privileged adapters inside the worker, never in the request path."""
    job = build_incident_analysis_job(ReportAnalysisRepository(), country)
    await job(report_id, country, region)


def _merge_tool_red_flags(
    existing: IncidentAnalysisOutput,
    proposed: IncidentAnalysisOutput,
) -> IncidentAnalysisOutput:
    red_flags = list(dict.fromkeys([*existing.red_flags, *proposed.red_flags]))
    return existing.model_copy(update={"red_flags": red_flags})


def _resolve_support_language(value: str) -> Literal["si", "ta", "en"]:
    if value in {"si", "ta", "en"}:
        return value
    if value == "si_en":
        return "si"
    if value == "ta_en":
        return "ta"
    return "en"


def _observed_resource_ids(observations: list) -> list[str]:
    found = []
    for observation in observations:
        result = getattr(observation, "result", None)
        resources = result.get("resources") if isinstance(result, dict) else None
        if not isinstance(resources, list):
            continue
        for resource in resources:
            if isinstance(resource, dict) and isinstance(resource.get("resource_id"), str):
                found.append(resource["resource_id"])
    return list(dict.fromkeys(found))
