"""Incident Analysis as a report-graph agent: the real IncidentAnalysisJob behind the AgentMessage contract.

`run` analyses the case's report once. `revise` re-runs it once with Integrity's fixed reason
code. The node never limits revisions itself: the report graph enforces the one-round cap
with `can_revise`. The job runs unchanged against an in-memory repository, so the classifier,
assessor, verifier, escalation rule and failure path are the production ones, and a re-run
keeps the job's floor (severity and red flags never go down, a known type never changes).
"""

import asyncio
import contextvars
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from types import SimpleNamespace
from typing import ClassVar
from uuid import UUID, uuid4

from app.agents.base import Agent
from app.agents.incident_analysis.memory_repository import MemoryAnalysisRepository
from app.agents.orchestrator.rules import REANALYSIS_REASONS
from app.shared.schemas.agent_message import AgentMessage, IncidentAnalysisOutput
from app.shared.schemas.case_record import CaseRecord
from app.shared.schemas.common import AgentName

FAILED_SUMMARY = "Analysis unavailable; the report was sent to an officer."
RESTORED_SUMMARY = "Re-run failed; the earlier analysis was kept."


@dataclass(frozen=True)
class AnalysisInput:
    """What the job reads about a report; the graph's CaseRecord carries only redacted text."""

    english_text: str
    redacted_source_text: str
    subject: str = "me"
    time_period: str = "unknown"
    language: str = "unknown"
    tap_details: dict | None = None
    # A tap-details re-run's earlier saved result (incident_type, severity, red_flags):
    # the first run of this graph never goes below it.
    previous: dict | None = None
    # The reporter's answers to follow-up questions (ReporterAnswer), once given.
    reporter_answers: tuple = ()


def input_from_case(case: CaseRecord) -> AnalysisInput:
    text = case.report.redacted_text
    return AnalysisInput(english_text=text, redacted_source_text=text)


def _job_id(case: CaseRecord):
    """The real report id when the case carries one, so the job's logs line up with the report."""
    try:
        return UUID(case.id)
    except ValueError:
        return uuid4()


def _run_coroutine(factory):
    """Run the async job from synchronous graph code, keeping context variables (telemetry)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(factory())
    context = contextvars.copy_context()
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(context.run, lambda: asyncio.run(factory())).result()


class IncidentAnalysisNode(Agent):
    """Propose only the incident_analysis section, from the real analysis job."""

    name: ClassVar[AgentName] = "incident_analysis"

    def __init__(
        self,
        job_factory: Callable[[MemoryAnalysisRepository], Callable],
        *,
        input_for: Callable[[CaseRecord], AnalysisInput] = input_from_case,
    ):
        self._job_factory = job_factory
        self._input_for = input_for
        # Per case: the last completed analysis, used as the floor of a revision.
        self._previous: dict[str, dict] = {}
        # Per case: the repository of the last run (completion, escalation, failure).
        self.last_run: dict[str, MemoryAnalysisRepository] = {}

    def run(self, case_record: CaseRecord) -> AgentMessage:
        return self._analyse(case_record, None)

    def escalates_urgently(self, case_id: str) -> bool:
        """True when the last run sends the report to an officer at high priority.

        The report graph then skips Integrity's revision: a re-run cannot lower an
        urgent result, so it would only delay the officer case.
        """
        repository = self.last_run.get(case_id)
        if repository is None:
            return False
        if repository.completed is not None:
            return bool(repository.completed.get("escalate")) and repository.completed.get("priority") == "high"
        return repository.failed and repository.failed_priority == "high"

    def revise(self, case_record: CaseRecord, reason: str) -> AgentMessage:
        """Re-run once with Integrity's reason. Only the fixed codes are accepted."""
        if reason not in REANALYSIS_REASONS:
            raise ValueError("reanalysis_reason_invalid")
        return self._analyse(case_record, reason)

    def _analyse(self, case: CaseRecord, feedback: str | None) -> AgentMessage:
        if case.report is None:
            raise ValueError("incident_analysis_needs_a_report")
        inputs = self._input_for(case)
        # A revision's floor is this graph's earlier run; a first run's is the saved result, if any.
        previous = self._previous.get(case.id) if feedback is not None else inputs.previous
        repository = MemoryAnalysisRepository(
            english_text=inputs.english_text,
            redacted_source_text=inputs.redacted_source_text,
            subject=inputs.subject,
            time_period=inputs.time_period,
            language=inputs.language,
            tap_details=inputs.tap_details,
            previous=None if previous is None else SimpleNamespace(
                severity=previous["severity"], red_flags=list(previous["red_flags"]),
                incident_type=previous["incident_type"],
            ),
            integrity_feedback=feedback,
            reporter_answers=inputs.reporter_answers,
        )
        job = self._job_factory(repository)
        _run_coroutine(lambda: job(_job_id(case), case.country, case.region))
        self.last_run[case.id] = repository

        if repository.completed is not None:
            analysis = repository.completed["analysis"]
            self._previous[case.id] = analysis
        elif repository.restored and previous is not None:
            # The run failed; the earlier result stands. A saved result from before
            # this graph has no summary or missing details.
            analysis = {"summary_en": RESTORED_SUMMARY, "missing_details": [], **previous}
        else:
            # The job failed and opened an officer case; follow-up is needed.
            return self._message(case, IncidentAnalysisOutput(
                severity="unknown", summary=FAILED_SUMMARY, needs_follow_up=True,
            ))
        missing = list(analysis["missing_details"])
        return self._message(case, IncidentAnalysisOutput(
            severity=analysis["severity"],
            summary=analysis["summary_en"],
            needs_follow_up=bool(missing),
            missing_details=missing,
            incident_type=analysis["incident_type"],
        ))
