"""SOS call-target contracts and existing event/police placeholders."""

from datetime import timedelta
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.shared.schemas.common import Coordinates, CountryRegion, StubResponse


class SosCallTarget(BaseModel):
    """Saved contact for the device dialer; does not claim a call was placed."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    contact_id: UUID
    name: str = Field(min_length=1, max_length=60)
    phone: str = Field(pattern=r"^\+94[1-9][0-9]{8}$", repr=False)


class SharedPosition(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False, strict=True, repr=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False, strict=True, repr=False)


class LocationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    position: SharedPosition = Field(repr=False)
    accuracy_m: float = Field(ge=0, le=100_000, allow_inf_nan=False, strict=True)


class SharedEmergencyLocation(LocationUpdate):
    share_id: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)
    updated_at: AwareDatetime
    expires_at: AwareDatetime

    @model_validator(mode="after")
    def bounded_lifetime(self):
        lifetime = self.expires_at - self.updated_at
        if lifetime <= timedelta(0) or lifetime > timedelta(minutes=30):
            raise ValueError("Invalid location share lifetime")
        return self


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
