"""Owner B: SOS event and police-directory placeholder contracts."""

from typing import Literal

from pydantic import Field

from app.shared.schemas.common import Coordinates, CountryRegion, StubResponse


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
