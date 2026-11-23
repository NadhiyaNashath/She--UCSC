"""Owner D: shared validation primitives and geographic record scope."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["traveller", "authority"]
TravelMode = Literal["walk", "drive"]
AgentName = Literal["incident_analysis", "integrity", "route_risk"]
Decision = Literal["hold", "ask_follow_up", "escalate", "accept"]
Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]


class SharedModel(BaseModel):
    """Reject undeclared fields, including accidental identity attributes."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class StubResponse(SharedModel):
    """Explicit marker for placeholder outputs."""

    stub: Literal[True] = True


class CountryRegion(SharedModel):
    """Required partition fields for every future persisted domain record."""

    country: str = Field(pattern=r"^[a-z]{2}$")
    region: str = Field(min_length=1)


class Coordinates(SharedModel):
    """Coordinate shape; privacy coarsening is enforced by tools later."""

    lat: Latitude
    lng: Longitude
