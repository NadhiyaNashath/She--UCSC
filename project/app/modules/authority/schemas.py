"""Owner C: authority console contracts. See docs/authority-api.md.

Cases are the incident-analysis worker's report_cases (migration 006) with its analysis. Officers see the
AI summary and classification, never report text, traces, owner links or coordinates of a report. Identity
appears only on the case detail and only while the reporter currently consents.
"""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator

# The analysis vocabulary is owned by the incident-analysis agent; reuse it so the two never drift.
from app.agents.incident_analysis.schemas import IncidentType, MissingDetail, RedFlag, Severity
from app.shared.schemas.common import Coordinates, SharedModel

# report_cases.state / priority / reason (migrations 006 and 007).
CaseStatus = Literal["open", "in_review", "info_requested", "confirmed", "dismissed"]
CasePriority = Literal["high", "standard"]
CaseReason = Literal[
    "high_severity", "red_flag", "low_confidence", "unknown_severity", "analysis_failed", "reviewer_disagreement",
]
AnalysisState = Literal["pending", "completed", "failed"]
Decision = Literal["confirm", "dismiss", "request_info"]
TimePeriod = Literal["morning", "afternoon", "evening", "night", "late_night", "unknown"]
ReportLanguage = Literal["si", "ta", "en", "si_en", "ta_en", "unknown"]
ReportSubject = Literal["me", "someone_else"]
Country = Annotated[str, Field(pattern=r"^[a-z]{2}$")]
Region = Annotated[str, Field(min_length=1, max_length=64)]
ReferenceCode = Annotated[str, Field(pattern=r"^[A-Z0-9-]{8,32}$")]

MAX_REASON_LENGTH = 1000


class LiveResponse(SharedModel):
    """Real data, the opposite of the stub marker; the console tells officers which they are seeing."""

    stub: Literal[False] = False


class DistrictArea(SharedModel):
    kind: Literal["district"] = "district"
    district_id: Annotated[str, Field(min_length=1, max_length=64)]


class CellArea(SharedModel):
    """The ~1 km privacy-grid cell and its centre (ARCHITECTURE rule 8.2: coarse location may reach authority).
    Every report in the cell shares this centre; it is never the report's own position."""

    kind: Literal["coarse_point"] = "coarse_point"
    grid_id: Annotated[str, Field(min_length=1, max_length=128)]
    centre: Coordinates


class CaseItem(SharedModel):
    id: UUID
    reference_code: ReferenceCode
    country: Country
    region: Region
    status: CaseStatus
    priority: CasePriority
    # Why the decision rules escalated the report.
    reason: CaseReason
    analysis: AnalysisState
    # Null when the analysis failed: a human still reviews the case, without a summary.
    incident_type: IncidentType | None = None
    severity: Severity | None = None
    confidence: Annotated[float, Field(ge=0, le=1)] | None = None
    red_flags: list[RedFlag] = Field(default_factory=list)
    missing_details: list[MissingDetail] = Field(default_factory=list)
    # English only: the analysis writes summary_en. Never the reporter's own words.
    summary: Annotated[str, Field(min_length=1, max_length=600)] | None = None
    subject: ReportSubject
    area: DistrictArea | CellArea | None = None
    time_period: TimePeriod
    incident_date: date | None = None
    received_at: datetime
    language: ReportLanguage
    escalated_at: datetime
    updated_at: datetime
    # False for a case outside the officer's own regions, shown in the whole-country view: read-only, and the
    # reporter's identity is never returned for it.
    in_jurisdiction: bool


class AnonymousReporter(SharedModel):
    state: Literal["anonymous"] = "anonymous"


class SharedReporter(SharedModel):
    """Resolved at view time from the consent-bound identity link. Never stored with the case."""

    state: Literal["shared"] = "shared"
    name: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    email: Annotated[str, Field(min_length=3, max_length=320)]


class ActionItem(SharedModel):
    id: UUID
    case_id: UUID
    reference_code: ReferenceCode
    country: Country
    region: Region
    decision: Decision
    reason: Annotated[str, Field(min_length=1, max_length=MAX_REASON_LENGTH)]
    officer: Annotated[str, Field(min_length=3, max_length=320)]
    recorded_at: datetime


class CaseDetail(CaseItem):
    identity: AnonymousReporter | SharedReporter
    # This case's own history, newest first (at most 100 entries).
    actions: list[ActionItem]


class CasesResponse(LiveResponse):
    cases: list[CaseItem]
    next_cursor: str | None = None


class ActionsResponse(LiveResponse):
    actions: list[ActionItem]
    next_cursor: str | None = None


class ActionRequest(SharedModel):
    """Jurisdiction and scope come from the server, never from this body."""

    decision: Decision
    reason: Annotated[str, Field(min_length=1, max_length=MAX_REASON_LENGTH)]

    @field_validator("reason")
    @classmethod
    def require_reason(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A non-blank reason is required")
        return value.strip()


class ActionResult(ActionItem, LiveResponse):
    case_status: CaseStatus
    # True when this repeats an earlier request with the same Idempotency-Key; nothing new was written.
    replayed: bool


class AuthorityArea(SharedModel):
    """A published hotspot area from the hotspots module: the same areas travellers see."""

    id: Annotated[str, Field(min_length=1, max_length=140)]
    country: Country
    region: Region
    in_jurisdiction: bool
    centre: Coordinates
    radius_m: Annotated[float, Field(ge=500, le=20_000)]
    report_count: Annotated[int, Field(ge=3)]
    intensity: Annotated[float, Field(ge=0, le=1)]
    incident_categories: Annotated[list[str], Field(max_length=3)] = Field(default_factory=list)
    safety_concerns: Annotated[list[str], Field(max_length=3)] = Field(default_factory=list)


class DistrictTotal(SharedModel):
    country: Country
    region: Region
    in_jurisdiction: bool = True
    district_id: Annotated[str, Field(min_length=1, max_length=64)]
    report_count: Annotated[int, Field(ge=3)]


MapScope = Literal["mine", "all"]


class AuthorityHotspotsResponse(LiveResponse):
    # "mine": the officer's own regions; "all": every region of the officer's countries (read-only view).
    scope: MapScope = "mine"
    # Same window the hotspot job precomputes.
    window_days: int = 30
    areas: list[AuthorityArea]
    district_totals: list[DistrictTotal]
