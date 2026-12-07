from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.agents.incident_analysis.schemas import IncidentType, Severity


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


Action = Literal["confirm", "dismiss", "request_info", "close", "reopen", "exclude_report",
                 "restore_report", "same_event", "separate_event", "raise_priority"]


class Pattern(Model):
    id: UUID
    reference_code: str
    country: str
    region: str
    grid_id: str
    incident_type: IncidentType
    event_count: int = Field(ge=0)
    report_count: int = Field(ge=0)
    date_count: int = Field(ge=0)
    first_date: date | None
    last_date: date | None
    status: Literal["awaiting_review", "info_requested", "confirmed", "dismissed", "closed"]
    priority: Literal["standard", "high"]
    qualifies: bool
    signature: str
    updated_at: datetime


class PatternReport(Model):
    report_id: UUID
    reference_code: str
    incident_date: date | None
    time_period: str
    severity: Severity | None
    summary: str | None = Field(repr=False)
    case_id: UUID | None
    eligible: bool
    event_key: str | None
    excluded: bool


class RecordedAction(Model):
    action: Action
    reason: str = Field(repr=False)
    recorded_at: datetime


class PatternDetail(Pattern):
    reports: list[PatternReport]
    actions: list[RecordedAction]
    reports_next_cursor: str | None = None


class Patterns(Model):
    items: list[Pattern]
    next_cursor: str | None = None


class ActionRequest(Model):
    action: Action
    reason: str = Field(min_length=1, max_length=1000, pattern=r"\S", repr=False)
    signature: str = Field(pattern=r"^[0-9a-f]{64}$")
    report_id: UUID | None = None
    target_report_id: UUID | None = None

    @model_validator(mode="after")
    def report_arguments(self):
        report_action = self.action in ("exclude_report", "restore_report", "same_event", "separate_event")
        if report_action != (self.report_id is not None):
            raise ValueError("report_argument_required_only_for_report_action")
        if (self.action == "same_event") != (self.target_report_id is not None):
            raise ValueError("target_required_only_for_same_event")
        return self


class Warning(Model):
    id: UUID
    country: str
    region: str
    grid_id: str
    incident_type: IncidentType
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    window_days: int = Field(ge=7, le=90)


class Warnings(Model):
    items: list[Warning]
