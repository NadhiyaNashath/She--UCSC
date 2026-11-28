"""Reference-only orchestration for a single post-submission analysis job."""

import asyncio
import logging
from time import perf_counter
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
from app.agents.incident_analysis.tool_audit import AnalysisToolAuditRepository
from app.agents.incident_analysis.tool_framework import (
    AnalysisToolContext,
    AnalysisToolCall,
    AnalysisToolExecutor,
    AnalysisToolLoop,
    AnalysisToolRunResult,
    build_analysis_tool_registry,
)
from app.agents.orchestrator.rules import escalation_decision
from app.core.config import get_settings
from app.modules.reports.analysis_review import (
    INCIDENT_ANALYSIS_PIPELINE_PROMPT_VERSION,
    AnalysisReviewContext,
    IncidentAnalysisReview,
    IncidentAnalysisReviewer,
    IncidentAnalysisReviser,
    GroqIncidentAnalysisReviewer,
    GroqIncidentAnalysisReviser,
    ReportCaseReason,
    ReviewableAnalysis,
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
from app.modules.support_resources.service import (
    EMERGENCY_RESOURCE_CATEGORIES,
    SupportResourceLookup,
)
from app.modules.support_resources.schemas import SupportResourceCard, SupportResourceCategory

ANALYSIS_TIMEOUT_SECONDS = 20
TOOL_LOOP_BUDGET_SECONDS = 40
TOOL_ENABLED_MODEL_TIMEOUT_SECONDS = 8
DETERMINISTIC_LOOKUP_TIMEOUT_SECONDS = 10.0
_DETERMINISTIC_SUPPORT_CATEGORIES: tuple[SupportResourceCategory, ...] = (
    "counseling",
    "legal_aid",
    "helpline",
)
REVIEWER_DISAGREEMENT_CASE_REASON: ReportCaseReason = "reviewer_disagreement"
_SEVERITY_RANK = {"unknown": 0, "low": 1, "medium": 2, "high": 3}
_QUIET_ERRORS = frozenset({"report_withdrawn", "analysis_superseded"})
_LOG = logging.getLogger("safestep.report_analysis")


class IncidentAnalysisJobResult(BaseModel):
    """Ephemeral backend guidance result; deliberately not part of any report API."""

    model_config = ConfigDict(extra="forbid", strict=True)

    emergency_state: Literal["not_requested", "ready", "not_configured", "unavailable"]
    resources: list[SupportResourceCard] = Field(max_length=60)
    legal_info: list[LegalInfoToolResult] = Field(max_length=3)


def apply_garbage_confidence_safeguard(analysis: IncidentAnalysisOutput) -> IncidentAnalysisOutput:
    """Honor garbage only at high confidence; otherwise escalate as unknown."""
    if analysis.incident_type == "garbage" and analysis.confidence < 0.8:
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
        model_id: str,
        tool_runner=None,
        support_resource_lookup: SupportResourceLookup | None = None,
        legal_info_lookup: LegalInfoLookup | None = None,
        tool_deadline_seconds: float = 90,
        deterministic_lookup_timeout_seconds: float = DETERMINISTIC_LOOKUP_TIMEOUT_SECONDS,
        logger=None,
    ):
        self._repository = repository
        self._classifier = classifier
        self._reviewer = reviewer
        self._reviser = reviser
        self._model_id = model_id
        self._tool_runner = tool_runner
        self._support_resource_lookup = support_resource_lookup
        self._legal_info_lookup = legal_info_lookup
        self._tool_deadline_seconds = tool_deadline_seconds
        self._deterministic_lookup_timeout_seconds = deterministic_lookup_timeout_seconds
        self._logger = logger if logger is not None else _LOG

    async def __call__(self, report_id: UUID, country: str, region: str) -> IncidentAnalysisJobResult | None:
        started = perf_counter()
        generation_token = None
        failure_code: Literal["analysis_failed", "analysis_timeout"] = "analysis_failed"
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
            model_timeout = (
                TOOL_ENABLED_MODEL_TIMEOUT_SECONDS if tools_active else ANALYSIS_TIMEOUT_SECONDS
            )
            analysis = await bounded(
                self._classifier.classify(
                    english_text=report.english_text,
                    redacted_source_text=report.redacted_source_text,
                    subject=report.subject,
                    time_period=report.time_period,
                ),
                model_timeout,
            )
            analysis = IncidentAnalysisOutput.model_validate(analysis)
            tool_signal_floor = None
            emergency_requested = False
            emergency_state: Literal[
                "not_requested", "ready", "not_configured", "unavailable",
            ] = "not_requested"
            selected_resource_ids: list[str] = []
            legal_info_results = []
            model_tool_names: set[str] = set()
            if tools_active and analysis.incident_type != "garbage":
                tool_started = perf_counter()
                try:
                    mandatory_tool_calls = []
                    if (
                        getattr(self._tool_runner, "supports_tool", lambda _name: False)(
                            "lookup_support_resources",
                        )
                        and {"in_danger_now", "threat_to_life"}.intersection(analysis.red_flags)
                    ):
                        emergency_requested = True
                        mandatory_tool_calls = [
                            AnalysisToolCall(
                                kind="tool_call",
                                tool_name="lookup_support_resources",
                                arguments={"category": category},
                            )
                            for category in EMERGENCY_RESOURCE_CATEGORIES
                        ]
                    tool_analysis = await bounded(
                        self._tool_runner.analyze(
                            english_text=report.english_text,
                            redacted_source_text=report.redacted_source_text,
                            subject=report.subject,
                            time_period=report.time_period,
                            reporter_language=_resolve_support_language(
                                getattr(report, "language", "unknown"),
                            ),
                            mandatory_tool_calls=mandatory_tool_calls,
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
                    tool_signal_floor = _merge_monotonic_signals(analysis, tool_analysis)
                    if self._legal_info_lookup is not None:
                        legal_info_results = self._legal_info_lookup.take_materialized_results()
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
            review_context = AnalysisReviewContext.model_validate({
                "english_text": report.english_text,
                "redacted_source_text": report.redacted_source_text,
                "subject": report.subject,
                "time_period": report.time_period,
            })

            async def review_draft(draft: IncidentAnalysisOutput) -> IncidentAnalysisReview:
                result = await bounded(
                    self._reviewer.review(
                        english_text=review_context.english_text,
                        redacted_source_text=review_context.redacted_source_text,
                        subject=review_context.subject,
                        time_period=review_context.time_period,
                        analyst_draft=ReviewableAnalysis.from_analysis(draft),
                    ),
                    model_timeout,
                )
                return IncidentAnalysisReview.model_validate(result)

            first_review = await review_draft(analysis)
            reviewer_disagreement = False
            final_analysis = analysis
            reviewer_severities = []
            if first_review.verdict == "reject":
                reviewer_severities.append(first_review.suggested_severity)
                revised = await bounded(
                    self._reviser.revise(
                        english_text=review_context.english_text,
                        redacted_source_text=review_context.redacted_source_text,
                        subject=review_context.subject,
                        time_period=review_context.time_period,
                        analyst_draft=analysis,
                        reason_codes=list(first_review.reasons),
                    ),
                    model_timeout,
                )
                final_analysis = IncidentAnalysisOutput.model_validate(revised)
                second_review = await review_draft(final_analysis)
                if second_review.verdict == "reject":
                    reviewer_severities.append(second_review.suggested_severity)
                reviewer_disagreement = (
                    second_review.verdict == "reject"
                    or first_review.suggested_severity != final_analysis.severity
                )

            if tool_signal_floor is not None:
                final_analysis = _merge_monotonic_signals(final_analysis, tool_signal_floor)
            final_analysis = apply_garbage_confidence_safeguard(final_analysis)
            escalate, priority, reason, final_severity = escalation_decision(final_analysis)
            if tools_active and final_analysis.incident_type != "garbage":
                legal_info_results, deterministic_resource_ids = (
                    await self._run_deterministic_lookups(
                        final_analysis=final_analysis,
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
            resources = []
            if self._support_resource_lookup is not None:
                resources = self._support_resource_lookup.take_materialized_cards(
                    None if emergency_requested else selected_resource_ids,
                )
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
            if reviewer_disagreement:
                escalate = True
                highest_review_severity = max(
                    [analysis.severity, final_analysis.severity, *reviewer_severities],
                    key=_SEVERITY_RANK.__getitem__,
                )
                priority = (
                    "high"
                    if priority == "high" or highest_review_severity == "high"
                    else "standard"
                )
                reason = REVIEWER_DISAGREEMENT_CASE_REASON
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
        except ReportRepositoryError as error:
            if error.code in _QUIET_ERRORS:
                return
        except Exception:
            pass

        if generation_token is not None:
            try:
                await asyncio.to_thread(
                    self._repository.fail_report_analysis,
                    report_id,
                    country,
                    region,
                    generation_token,
                )
            except ReportRepositoryError as error:
                if error.code in _QUIET_ERRORS:
                    return
            except Exception:
                pass

        self._logger.warning(
            "incident_analysis_job_failed report_id=%s code=%s latency_ms=%.3f",
            str(report_id),
            failure_code,
            (perf_counter() - started) * 1000,
        )

    async def _run_deterministic_lookups(
        self,
        *,
        final_analysis: IncidentAnalysisOutput,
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
            language=_resolve_support_language(getattr(report, "language", "unknown")),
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
                for category in _DETERMINISTIC_SUPPORT_CATEGORIES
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


async def run_incident_analysis_job(report_id: UUID, country: str, region: str) -> None:
    """Construct privileged adapters inside the worker, never in the request path."""
    settings = get_settings()
    lookup = SupportResourceLookup(SupportResourceRepository())
    legal_lookup = LegalInfoLookup(
        LegalInfoRepository(),
        support_resource_lookup=lookup,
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
    job = IncidentAnalysisJob(
        ReportAnalysisRepository(),
        GroqIncidentAnalysisClassifier(settings),
        GroqIncidentAnalysisReviewer(settings),
        GroqIncidentAnalysisReviser(settings),
        model_id=settings.groq_translation_model,
        tool_runner=tool_runner,
        support_resource_lookup=lookup,
        legal_info_lookup=legal_lookup,
        tool_deadline_seconds=settings.report_analysis_deadline_seconds,
        deterministic_lookup_timeout_seconds=(
            settings.report_analysis_deterministic_lookup_timeout_seconds
        ),
    )
    await job(report_id, country, region)


def _merge_monotonic_signals(
    existing: IncidentAnalysisOutput,
    proposed: IncidentAnalysisOutput,
) -> IncidentAnalysisOutput:
    severity = max(
        (existing.severity, proposed.severity),
        key=_SEVERITY_RANK.__getitem__,
    )
    red_flags = list(dict.fromkeys([*existing.red_flags, *proposed.red_flags]))
    return existing.model_copy(update={"severity": severity, "red_flags": red_flags})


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
