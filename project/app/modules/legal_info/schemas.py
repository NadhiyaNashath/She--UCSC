"""Strict schemas for legal-source ingestion and retrieval."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LegalLanguage = Literal["si", "ta", "en"]
LegalSubject = Literal["me", "someone_else"]
LegalIncidentType = Literal[
    "verbal_harassment",
    "physical_harassment",
    "stalking",
    "indecent_exposure",
    "sexual_assault",
    "assault",
    "threat",
    "theft",
    "unsafe_environment",
    "other",
    "unknown",
]
LegalRedFlag = Literal[
    "sexual_violence",
    "weapon",
    "injury",
    "threat_to_life",
    "minor_involved",
    "repeated_offender",
    "in_danger_now",
]
LegalCategory = Literal[
    "harassment",
    "sexual_violence",
    "physical_violence",
    "threats",
    "property",
    "personal_safety",
    "reporting_procedure",
    "injury",
    "weapon",
    "child_safety",
    "self_reporting",
    "third_party_reporting",
]
LegalAuthorityType = Literal["police", "women_bureau", "legal_aid"]

LEGAL_NOTICE_SI = "මෙය සාමාන්‍ය තොරතුරු පමණක් වන අතර නීති උපදෙස් නොවේ."
LEGAL_NOTICE_TA = "இது பொதுவான தகவல் மட்டுமே; சட்ட ஆலோசனை அல்ல."
LEGAL_NOTICE_EN = "General information only; not legal advice."
LEGAL_RELEVANCE_THRESHOLD = 0.5
LEGAL_RESULT_LIMIT = 10
LEGAL_CHUNK_MAX_CHARACTERS = 1000


class LegalInfoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    incident_type: LegalIncidentType
    red_flags: list[LegalRedFlag] = Field(max_length=7)
    subject: LegalSubject

    @field_validator("red_flags")
    @classmethod
    def unique_red_flags(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("legal_red_flag_duplicate")
        return values


class LegalSourceMetadata(BaseModel):
    """Source metadata supplied by a curator and reviewed before ingestion."""

    model_config = ConfigDict(extra="forbid", strict=True)

    source_id: str = Field(min_length=36, max_length=36, pattern=r"^[0-9a-fA-F-]{36}$")
    title: str = Field(min_length=1, max_length=200)
    jurisdiction: Literal["LK"]
    citation: str = Field(min_length=1, max_length=500)
    source_url: str = Field(min_length=9, max_length=2048, pattern=r"^https://")
    language: LegalLanguage
    version: str = Field(min_length=1, max_length=100)
    version_date: str = Field(min_length=10, max_length=10, pattern=r"^\d{4}-\d{2}-\d{2}$")
    retrieved_at: str = Field(min_length=20, max_length=40)
    verified_by: str = Field(min_length=1, max_length=128)
    verified_at: str = Field(min_length=20, max_length=40)
    reverify_by: str = Field(min_length=20, max_length=40)
    active: bool
    legal_categories: list[LegalCategory] = Field(min_length=1, max_length=12)
    incident_types: list[LegalIncidentType] = Field(min_length=1, max_length=11)
    red_flags: list[LegalRedFlag] = Field(max_length=7)
    subjects: list[LegalSubject] = Field(min_length=1, max_length=2)
    authority_types: list[LegalAuthorityType] = Field(max_length=3)

    @field_validator("source_id")
    @classmethod
    def valid_uuid(cls, value: str) -> str:
        return str(UUID(value))

    @field_validator("title", "citation", "version", "verified_by")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("legal_source_required_text_blank")
        return value

    @field_validator("version_date")
    @classmethod
    def valid_version_date(cls, value: str) -> str:
        date.fromisoformat(value)
        return value

    @field_validator("retrieved_at", "verified_at", "reverify_by")
    @classmethod
    def valid_aware_datetime(cls, value: str) -> str:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("legal_source_timezone_required")
        return value

    @model_validator(mode="after")
    def valid_active_verification_window(self):
        retrieved = datetime.fromisoformat(self.retrieved_at.replace("Z", "+00:00"))
        verified = datetime.fromisoformat(self.verified_at.replace("Z", "+00:00"))
        reverify = datetime.fromisoformat(self.reverify_by.replace("Z", "+00:00"))
        if self.active is not True:
            raise ValueError("legal_source_must_be_active")
        if len(set(self.legal_categories)) != len(self.legal_categories):
            raise ValueError("legal_source_category_duplicate")
        if len(set(self.incident_types)) != len(self.incident_types):
            raise ValueError("legal_source_incident_type_duplicate")
        if len(set(self.red_flags)) != len(self.red_flags):
            raise ValueError("legal_source_red_flag_duplicate")
        if len(set(self.subjects)) != len(self.subjects):
            raise ValueError("legal_source_subject_duplicate")
        if len(set(self.authority_types)) != len(self.authority_types):
            raise ValueError("legal_source_authority_duplicate")
        now = datetime.now(verified.tzinfo)
        if retrieved > verified or verified > now or reverify <= now:
            raise ValueError("legal_source_verification_window_invalid")
        return self


class LegalNotice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    si: str = Field(min_length=1, max_length=100)
    ta: str = Field(min_length=1, max_length=100)
    en: str = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def fixed_notice(self):
        if (self.si, self.ta, self.en) != (
            LEGAL_NOTICE_SI,
            LEGAL_NOTICE_TA,
            LEGAL_NOTICE_EN,
        ):
            raise ValueError("legal_notice_must_be_fixed")
        return self


class LegalPassage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    source_id: str = Field(min_length=36, max_length=36, pattern=r"^[0-9a-fA-F-]{36}$")
    chunk_id: str = Field(min_length=36, max_length=36, pattern=r"^[0-9a-fA-F-]{36}$")
    title: str = Field(min_length=1, max_length=200)
    citation: str = Field(min_length=1, max_length=700)
    source_url: str = Field(min_length=9, max_length=2048, pattern=r"^https://")
    language: LegalLanguage
    version: str = Field(min_length=1, max_length=100)
    verified_at: str = Field(min_length=20, max_length=40)
    passage: str = Field(min_length=1, max_length=LEGAL_CHUNK_MAX_CHARACTERS)
    relevance_score: float = Field(ge=0, le=1)
    demo: bool = False


class LegalAuthorityPointer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    authority_type: LegalAuthorityType
    support_resource_ids: list[Annotated[
        str,
        Field(min_length=36, max_length=36, pattern=r"^[0-9a-fA-F-]{36}$"),
    ]] = Field(max_length=20)

    @field_validator("support_resource_ids")
    @classmethod
    def valid_resource_ids(cls, values: list[str]) -> list[str]:
        try:
            normalized = [str(UUID(value)) for value in values]
        except (TypeError, ValueError):
            raise ValueError("legal_resource_reference_invalid") from None
        if len(set(normalized)) != len(normalized):
            raise ValueError("legal_resource_reference_duplicate")
        return normalized


class LegalInfoToolResult(BaseModel):
    """Exact verified source passages and ID-only authority pointers."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["found", "no_relevant_source_found"]
    mapped_categories: list[LegalCategory] = Field(max_length=12)
    passages: list[LegalPassage] = Field(max_length=LEGAL_RESULT_LIMIT)
    authorities: list[LegalAuthorityPointer] = Field(max_length=3)
    notice: LegalNotice

    @model_validator(mode="after")
    def consistent_status(self):
        if (self.status == "found") != bool(self.passages):
            raise ValueError("legal_result_status_inconsistent")
        return self


class LegalInfoModelResult(BaseModel):
    """Model-safe reference view; never includes source text or citation URLs."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["found", "no_relevant_source_found"]
    mapped_categories: list[LegalCategory] = Field(max_length=12)
    source_ids: list[Annotated[
        str,
        Field(min_length=36, max_length=36, pattern=r"^[0-9a-fA-F-]{36}$"),
    ]] = Field(max_length=LEGAL_RESULT_LIMIT)
    authorities: list[LegalAuthorityPointer] = Field(max_length=3)

    @field_validator("source_ids")
    @classmethod
    def unique_source_ids(cls, values: list[str]) -> list[str]:
        try:
            normalized = [str(UUID(value)) for value in values]
        except (TypeError, ValueError):
            raise ValueError("legal_source_reference_invalid") from None
        if len(set(normalized)) != len(normalized):
            raise ValueError("legal_source_reference_duplicate")
        return normalized

    @model_validator(mode="after")
    def consistent_model_status(self):
        if (self.status == "found") != bool(self.source_ids):
            raise ValueError("legal_model_result_status_inconsistent")
        return self
