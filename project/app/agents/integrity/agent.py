"""Report duplicate signals only; other integrity checks remain unimplemented."""

from collections.abc import Callable
from datetime import timedelta
from typing import ClassVar

from app.agents.base import Agent
from app.agents.integrity.duplicates import (
    DEFAULT_TIME_WINDOW, DuplicateCheckResult, DuplicateContext, find_possible_duplicates,
    normalize_report_text, report_key,
)
from app.agents.integrity.history import load_duplicate_context
from app.shared.schemas.agent_message import AgentMessage, IntegrityOutput
from app.shared.schemas.case_record import CaseRecord, ReportRecord
from app.shared.schemas.common import AgentName


class IntegrityAgent(Agent):
    """Only propose an integrity result. Duplicate signals never decide acceptance."""

    name: ClassVar[AgentName] = "integrity"

    def __init__(self, *, history_loader: Callable[[ReportRecord], DuplicateContext | None] | None = load_duplicate_context,
                 time_window: timedelta = DEFAULT_TIME_WINDOW):
        if not isinstance(time_window, timedelta) or time_window <= timedelta(0):
            raise ValueError("invalid_duplicate_time_window")
        self.history_loader = history_loader
        self.time_window = time_window

    def check_duplicates(self, case_record: CaseRecord) -> DuplicateCheckResult:
        report = case_record.report
        if report is None or self.history_loader is None:
            return DuplicateCheckResult(status="not_checked")
        if (report.country, report.region) != (case_record.country, case_record.region):
            return DuplicateCheckResult(status="unavailable")
        try:
            # The source cannot mutate the CaseRecord, including through this argument.
            context = self.history_loader(report.model_copy(deep=True))
            if context is None:
                return DuplicateCheckResult(status="not_checked")
            context = DuplicateContext.model_validate(context.model_dump(warnings=False))
            current = context.current
            if (report_key(current.id), current.country, current.region) != (
                report_key(report.id), report.country, report.region
            ) or normalize_report_text(current.redacted_text) != normalize_report_text(report.redacted_text):
                return DuplicateCheckResult(status="unavailable")
            return find_possible_duplicates(context, time_window=self.time_window)
        except Exception:
            # Provider errors may contain report content or credentials. Return
            # a fixed status without logging, exposing or retaining the exception.
            return DuplicateCheckResult(status="unavailable")

    def run(self, case_record: CaseRecord) -> AgentMessage:
        if case_record.report is not None and not case_record.route_tools and case_record.route_risk is None:
            result = self.check_duplicates(case_record)
            reason = "POSSIBLE_DUPLICATE" if result.possible_duplicate else {
                "checked": "NO_DUPLICATE_IN_CANDIDATES",
                "not_checked": "DUPLICATE_CHECK_NOT_RUN",
                "insufficient_text": "DUPLICATE_TEXT_UNAVAILABLE",
                "unavailable": "DUPLICATE_CHECK_UNAVAILABLE",
            }[result.status]
            return self._message(case_record, IntegrityOutput(
                passed=False, request_reanalysis=False, reason=reason,
            ))
        # Route audits and all remaining checks retain their existing behavior.
        return self._message(case_record, IntegrityOutput(
            passed=False, request_reanalysis=False,
            reason="STUB: no integrity audit performed; approval withheld.",
        ))
