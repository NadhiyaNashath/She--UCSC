"""Strict records and view models for curated support resources."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.legal_info.schemas import LegalInfoToolResult

SupportResourceCategory = Literal[
    "counseling",
    "legal_aid",
    "shelter",
    "helpline",
    "police",
    "women_bureau",
    "medical",
]
SupportLanguage = Literal["si", "ta", "en"]


class SupportResourceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    category: SupportResourceCategory


class SupportContactDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    phones: list[str] = Field(default_factory=list, max_length=5)
    emails: list[str] = Field(default_factory=list, max_length=5)
    websites: list[str] = Field(default_factory=list, max_length=5)
    addresses: dict[SupportLanguage, str] = Field(default_factory=dict)

    @field_validator("phones", "emails", "websites")
    @classmethod
    def validate_contacts(cls, values: list[str]) -> list[str]:
        if any(not isinstance(value, str) or not 1 <= len(value.strip()) <= 200 for value in values):
            raise ValueError("support_contact_invalid")
        if len(set(values)) != len(values):
            raise ValueError("support_contact_duplicate")
        return values

    @field_validator("addresses")
    @classmethod
    def validate_addresses(cls, values: dict[str, str]) -> dict[str, str]:
        if any(not 1 <= len(value.strip()) <= 500 for value in values.values()):
            raise ValueError("support_address_invalid")
        return values

    @model_validator(mode="after")
    def require_contact_method(self):
        if not (self.phones or self.emails or self.websites or self.addresses):
            raise ValueError("support_contact_required")
        return self


class SupportResourceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    resource_id: UUID
    country: Literal["lk"]
    category: SupportResourceCategory
    name_si: str = Field(min_length=1, max_length=200)
    name_ta: str = Field(min_length=1, max_length=200)
    name_en: str = Field(min_length=1, max_length=200)
    contact_details: SupportContactDetails
    languages_supported: list[SupportLanguage] = Field(min_length=1, max_length=3)
    districts_served: list[str] = Field(min_length=1, max_length=25)
    hours: str = Field(min_length=1, max_length=300)
    hours_language: SupportLanguage
    source_url: str = Field(min_length=9, max_length=2048, pattern=r"^https://")
    verified_by: str = Field(min_length=1, max_length=128)
    verified_at: datetime
    reverify_by: datetime
    active: bool

    @field_validator("name_si", "name_ta", "name_en", "hours", "verified_by")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("support_required_text_blank")
        return value

    @field_validator("languages_supported")
    @classmethod
    def unique_languages(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("support_language_duplicate")
        return values

    @field_validator("districts_served")
    @classmethod
    def unique_districts(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("support_district_duplicate")
        if any(not value or len(value) > 64 for value in values):
            raise ValueError("support_district_invalid")
        return values

    @model_validator(mode="after")
    def valid_verification_window(self):
        if self.verified_at.tzinfo is None or self.reverify_by.tzinfo is None:
            raise ValueError("support_verification_timezone_required")
        if self.reverify_by <= self.verified_at:
            raise ValueError("support_reverification_window_invalid")
        return self


class SupportResourceReference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    resource_id: str = Field(min_length=36, max_length=36, pattern=r"^[0-9a-fA-F-]{36}$")
    category: SupportResourceCategory


class SupportResourceToolResult(BaseModel):
    """Only this minimal reference view is ever returned to the model."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["found", "no_result", "not_configured"]
    resources: list[SupportResourceReference] = Field(max_length=20)


class SupportResourceCard(BaseModel):
    """Backend-side, verbatim card. Never pass this model to an analyst/reviewer."""

    model_config = ConfigDict(extra="forbid", strict=True)

    resource_id: UUID
    category: SupportResourceCategory
    display_name: str = Field(min_length=1, max_length=200)
    display_language: SupportLanguage
    contact_details: SupportContactDetails
    hours: str = Field(min_length=1, max_length=300)
    hours_language: SupportLanguage
    source_url: str = Field(min_length=9, max_length=2048, pattern=r"^https://")


class SupportResourceJobResult(BaseModel):
    """Ephemeral backend guidance result; deliberately not part of any report API."""

    model_config = ConfigDict(extra="forbid", strict=True)

    emergency_state: Literal["not_requested", "ready", "not_configured", "unavailable"]
    resources: list[SupportResourceCard] = Field(max_length=60)
    legal_info: list[LegalInfoToolResult] = Field(max_length=3)
