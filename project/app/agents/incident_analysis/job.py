"""Reference-only orchestration for a single post-submission analysis job."""

import asyncio
import logging
from time import perf_counter
from typing import Literal
from uuid import UUID

from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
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
    IncidentAnalysisClassifier,
)
from app.modules.reports.repository import (
    ReportAnalysisRepository,
    ReportRepositoryError,
)

ANALYSIS_TIMEOUT_SECONDS = 20
REVIEWER_DISAGREEMENT_CASE_REASON: ReportCaseReason = "reviewer_disagreement"
_SEVERITY_RANK = {"unknown": 0, "low": 1, "medium": 2, "high": 3}
_QUIET_ERRORS = frozenset({"report_withdrawn", "analysis_superseded"})
_LOG = logging.getLogger("safestep.report_analysis")


class IncidentAnalysisJob:
    def __init__(
        self,
        repository: ReportAnalysisRepository,
        classifier: IncidentAnalysisClassifier,
        reviewer: IncidentAnalysisReviewer,
        reviser: IncidentAnalysisReviser,
        *,
        model_id: str,
        logger=None,
    ):
        self._repository = repository
        self._classifier = classifier
        self._reviewer = reviewer
        self._reviser = reviser
        self._model_id = model_id
        self._logger = logger if logger is not None else _LOG

    async def __call__(self, report_id: UUID, country: str, region: str) -> None:
        started = perf_counter()
        generation_token = None
        failure_code: Literal["analysis_failed", "analysis_timeout"] = "analysis_failed"
        try:
            claim = await asyncio.to_thread(
                self._repository.start_report_analysis, report_id, country, region,
            )
            if claim.state != "pending":
                return
            generation_token = claim.generation_token

            report = await asyncio.to_thread(
                self._repository.get_report_analysis_input, report_id, country, region,
            )
            analysis = await asyncio.wait_for(
                self._classifier.classify(
                    english_text=report.english_text,
                    redacted_source_text=report.redacted_source_text,
                    subject=report.subject,
                    time_period=report.time_period,
                ),
                timeout=ANALYSIS_TIMEOUT_SECONDS,
            )
            analysis = IncidentAnalysisOutput.model_validate(analysis)
            review_context = AnalysisReviewContext.model_validate({
                "english_text": report.english_text,
                "redacted_source_text": report.redacted_source_text,
                "subject": report.subject,
                "time_period": report.time_period,
            })

            async def review_draft(draft: IncidentAnalysisOutput) -> IncidentAnalysisReview:
                result = await asyncio.wait_for(
                    self._reviewer.review(
                        english_text=review_context.english_text,
                        redacted_source_text=review_context.redacted_source_text,
                        subject=review_context.subject,
                        time_period=review_context.time_period,
                        analyst_draft=ReviewableAnalysis.from_analysis(draft),
                    ),
                    timeout=ANALYSIS_TIMEOUT_SECONDS,
                )
                return IncidentAnalysisReview.model_validate(result)

            first_review = await review_draft(analysis)
            reviewer_disagreement = False
            final_analysis = analysis
            reviewer_severities = []
            if first_review.verdict == "reject":
                reviewer_severities.append(first_review.suggested_severity)
                revised = await asyncio.wait_for(
                    self._reviser.revise(
                        english_text=review_context.english_text,
                        redacted_source_text=review_context.redacted_source_text,
                        subject=review_context.subject,
                        time_period=review_context.time_period,
                        analyst_draft=analysis,
                        reason_codes=list(first_review.reasons),
                    ),
                    timeout=ANALYSIS_TIMEOUT_SECONDS,
                )
                final_analysis = IncidentAnalysisOutput.model_validate(revised)
                second_review = await review_draft(final_analysis)
                if second_review.verdict == "reject":
                    reviewer_severities.append(second_review.suggested_severity)
                reviewer_disagreement = (
                    second_review.verdict == "reject"
                    or first_review.suggested_severity != final_analysis.severity
                )

            escalate, priority, reason, final_severity = escalation_decision(final_analysis)
            completed_analysis = final_analysis.model_copy(update={"severity": final_severity})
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
            await asyncio.to_thread(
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
            self._logger.info(
                "incident_analysis_job_completed report_id=%s code=completed latency_ms=%.3f",
                str(report_id),
                (perf_counter() - started) * 1000,
            )
            return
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


async def run_incident_analysis_job(report_id: UUID, country: str, region: str) -> None:
    """Construct privileged adapters inside the worker, never in the request path."""
    settings = get_settings()
    job = IncidentAnalysisJob(
        ReportAnalysisRepository(),
        GroqIncidentAnalysisClassifier(settings),
        GroqIncidentAnalysisReviewer(settings),
        GroqIncidentAnalysisReviser(settings),
        model_id=settings.groq_translation_model,
    )
    await job(report_id, country, region)
