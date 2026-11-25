"""Owner D: discover and validate country JSON without country-specific code."""

import re
from typing import Literal

from pydantic import Field, model_validator

from app.core.config import get_settings
from app.shared.schemas.common import Coordinates, SharedModel, TravelMode


class BoundingBox(SharedModel):
    """Map bounds in decimal degrees."""

    south: float = Field(ge=-90, le=90)
    west: float = Field(ge=-180, le=180)
    north: float = Field(ge=-90, le=90)
    east: float = Field(ge=-180, le=180)

    @model_validator(mode="after")
    def validate_order(self) -> "BoundingBox":
        """Require non-empty, non-antimeridian bounds for this stub."""
        if self.south >= self.north or self.west >= self.east:
            raise ValueError("Invalid bounding box order")
        return self


class MapRegion(SharedModel):
    """Country map defaults, loaded from configuration."""

    bounding_box: BoundingBox
    default_centre: Coordinates
    default_zoom: int = Field(ge=0, le=22)


class DistrictRecord(SharedModel):
    """Public district centre from reviewed configuration, not device GPS."""

    centre: Coordinates = Field(repr=False)
    names: dict[Literal["en", "si", "ta"], str] = Field(default_factory=dict)
    names_need_native_review: bool = True


class CountryRecord(SharedModel):
    """Real country configuration, independent of fictional feature stubs."""

    code: str = Field(pattern=r"^[a-z]{2}$")
    name: str = Field(min_length=1)
    default_language: str = Field(pattern=r"^[a-z]{2}$")
    enabled_languages: list[str] = Field(min_length=1)
    emergency_numbers: dict[str, str]
    map_region: MapRegion
    routing_region: str = Field(min_length=1)
    enabled_travel_modes: list[TravelMode] = Field(min_length=1)
    districts: dict[str, DistrictRecord] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_languages(self) -> "CountryRecord":
        """A country's default language must be available."""
        if self.default_language not in self.enabled_languages:
            raise ValueError("default_language must be enabled")
        if any(re.fullmatch(r"[a-z]{2}", lang) is None for lang in self.enabled_languages):
            raise ValueError("Language codes must be two lowercase letters")
        if any(not 1 <= len(key) <= 64 or key != key.strip() or "\x00" in key for key in self.districts):
            raise ValueError("Invalid district configuration")
        return self


def get_country(code: str) -> CountryRecord:
    """Load a fresh validated record; missing or invalid codes raise KeyError."""
    normalized = code.lower()
    if re.fullmatch(r"[a-z]{2}", normalized) is None:
        raise KeyError(code)
    path = get_settings().countries_dir / f"{normalized}.json"
    if not path.is_file():
        raise KeyError(code)
    record = CountryRecord.model_validate_json(path.read_text(encoding="utf-8"))
    if record.code != normalized:
        raise ValueError("Country filename and code must match")
    return record


def load_countries() -> dict[str, CountryRecord]:
    """Discover every configured country without maintaining a code registry."""
    return {path.stem: get_country(path.stem) for path in sorted(get_settings().countries_dir.glob("*.json"))}
