"""SOS call-target contracts and existing event/police placeholders."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.shared.schemas.common import Coordinates, CountryRegion, StubResponse


class SosCallTarget(BaseModel):
    """Saved contact for the device dialer; does not claim a call was placed."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    contact_id: UUID
    name: str = Field(min_length=1, max_length=60)
    phone: str = Field(pattern=r"^\+94[1-9][0-9]{8}$", repr=False)


class TriggerRequest(CountryRegion):
    location: Coordinates


class SosEvent(CountryRegion, StubResponse):
    id: str = "stub-sos"
    status: Literal["stub_only_no_dispatch"] = "stub_only_no_dispatch"
    message: str = "STUB: no alert sent, no emergency dispatch, no event or action stored."


class PoliceStation(CountryRegion, StubResponse):
    id: str = "stub-police-station"
    name: str = "STUB: Fictional Police Station"
    distance_km: float = Field(default=1, ge=0)


class NearbyPoliceResponse(StubResponse):
    stations: list[PoliceStation]
    message: str = "STUB: fictional directory; no location lookup performed."


class EmergencyNumbersResponse(StubResponse):
    country: str
    emergency_numbers: dict[str, str]
    message: str = "STUB endpoint: numbers read from country configuration; no call is placed."
