"""In-memory stand-in for ReportAnalysisRepository, so IncidentAnalysisJob can run unchanged
without a database: by the report-graph node and by the eval scripts."""

from types import SimpleNamespace
from uuid import uuid4


class MemoryAnalysisRepository:
    """One report, kept in memory. Records what the job completed, failed or restored."""

    def __init__(
        self,
        *,
        english_text: str,
        redacted_source_text: str,
        subject: str = "me",
        time_period: str = "unknown",
        language: str = "unknown",
        tap_details: dict | None = None,
        previous=None,
        integrity_feedback: str | None = None,
        reporter_answers: tuple = (),
    ):
        self.report = SimpleNamespace(
            english_text=english_text,
            redacted_source_text=redacted_source_text,
            subject=subject,
            time_period=time_period,
            language=language,
            tap_details=tap_details,
            # A re-run's earlier result: the job never goes below it.
            previous=previous,
            integrity_feedback=integrity_feedback,
            reporter_answers=tuple(reporter_answers),
        )
        self.completed = None
        self.completed_output = None
        self.failed = False
        self.failed_priority = None
        self.restored = False
        # The job marked the failure retryable: its cause was temporary (rate limit or timeout).
        self.retryable = False

    def start_report_analysis(self, report_id, country, region):
        return SimpleNamespace(state="pending", generation_token=uuid4())

    def get_report_analysis_input(self, report_id, country, region):
        return self.report

    def complete_report_analysis(self, report_id, country, region, generation_token, analysis, **kwargs):
        self.completed = {"analysis": analysis.model_dump(mode="json"), **kwargs}
        # The typed result itself, so the live report pipeline saves exactly what the job produced.
        self.completed_output = analysis
        return {"escalated": kwargs["escalate"]}

    def fail_report_analysis(self, report_id, country, region, generation_token, priority="standard"):
        # In production this opens an officer case (reason analysis_failed).
        self.failed = True
        self.failed_priority = priority

    def mark_report_analysis_retryable(self, report_id, country, region, generation_token):
        self.retryable = self.failed
        return self.retryable

    def restore_report_analysis(self, report_id, country, region, generation_token):
        # A failed re-run keeps the earlier result, as in production.
        self.restored = self.report.previous is not None
        return self.restored
