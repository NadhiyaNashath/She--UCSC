"""Owner D: schema for orchestrator-owned append-only message traces."""

from pydantic import AwareDatetime, Field

from app.shared.schemas.common import CountryRegion


class TraceEntry(CountryRegion):
    """One message event; content must contain only redacted stub summaries."""

    sender: str = Field(min_length=1)
    receiver: str = Field(min_length=1)
    content: str = Field(min_length=1)
    timestamp: AwareDatetime
    latency_ms: float = Field(ge=0, allow_inf_nan=False)
