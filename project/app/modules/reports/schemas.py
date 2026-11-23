"""Owner D: identity-free report intake, consent, and follow-up contracts."""

from typing import Literal

from pydantic import Field

from app.shared.schemas.common import CountryRegion, StubResponse


class ReportRequest(CountryRegion):
    """Never carry reporter identity; a separate identity vault is not built yet.

    NIC verification stores only a verified flag and timestamp, never NIC numbers.
    Raw text is discarded by this stub; future processing must redact before storage.
    """

    text: str = Field(min_length=1, max_length=10000)
    consent: bool = False
    channel: Literal["text", "voice"] = "text"


class FollowupRequest(CountryRegion):
    """Identity-free follow-up; voice transcription is a future placeholder."""

    text: str = Field(min_length=1, max_length=10000)


class ConsentRequest(CountryRegion):
    consent: bool


class ReportResponse(CountryRegion, StubResponse):
    id: str
    status: Literal["stub_received", "stub_followup_received", "stub_consent_received"]
    job_status: Literal["stub_scheduled"] | None = None
    message: str = "STUB: no report, consent, or follow-up is stored; no real analysis runs."
