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


class ConsentNoticeLocale(SharedModel):
    """Versioned, published consent copy returned through country configuration."""

    published: Literal[True]
    text_needs_native_review: bool
    title: str = Field(min_length=1)
    intro: str = Field(min_length=1)
    option_anonymous_label: str = Field(min_length=1)
    option_anonymous_text: str = Field(min_length=1)
    option_share_label: str = Field(min_length=1)
    option_share_text: str = Field(min_length=1)
    footer: str = Field(min_length=1)


class ReportingCountryConfig(SharedModel):
    """Server policy only. Region selection is never derived from device GPS."""

    timezones: list[str] = Field(min_length=1)
    regions: dict[str, str] = Field(min_length=1)
    district_regions: dict[str, str]
    consent_notices: dict[str, dict[Literal["en", "si", "ta"], ConsentNoticeLocale]] = Field(min_length=1)
    district_region_mapping_needs_review: bool = True

    @model_validator(mode="after")
    def valid_reporting_policy(self) -> "ReportingCountryConfig":
        if any(re.fullmatch(r"(?:UTC|[A-Za-z_+-]+(?:/[A-Za-z0-9_+-]+)+)", zone) is None for zone in self.timezones):
            raise ValueError("Invalid reporting timezone")
        if any(re.fullmatch(r"[a-z][a-z-]{0,63}", region) is None for region in self.regions):
            raise ValueError("Invalid reporting region")
        if any(not 1 <= len(version) <= 64 for version in self.consent_notices):
            raise ValueError("Invalid consent notice version")
        for locales in self.consent_notices.values():
            if set(locales) != {"en", "si", "ta"}:
                raise ValueError("Every consent notice requires en, si and ta")
            if not locales["si"].text_needs_native_review or not locales["ta"].text_needs_native_review:
                raise ValueError("Sinhala and Tamil consent notices require native review")
        return self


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
    # Country files without reporting remain valid for unrelated modules. A
    # reporting route must fail closed if this section is absent.
    reporting: ReportingCountryConfig | None = None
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
        if self.reporting is not None:
            if set(self.reporting.district_regions) != set(self.districts):
                raise ValueError("Every district requires exactly one reporting region")
            if any(region not in self.reporting.regions for region in self.reporting.district_regions.values()):
                raise ValueError("District reporting region is not configured")
        return self

    def district_region(self, district_id: str) -> str:
        """Configured administrative partition, never a coordinate-derived value."""
        try:
            if self.reporting is None:
                raise KeyError
            return self.reporting.district_regions[district_id]
        except KeyError:
            raise KeyError("Unknown district") from None

    def permits_reporting_scope(self, region: str) -> bool:
        return self.reporting is not None and region in self.reporting.regions

    def permits_timezone(self, timezone: str) -> bool:
        return self.reporting is not None and timezone in self.reporting.timezones

    def publishes_consent_notice(self, version: str, locale: Literal["en", "si", "ta"]) -> bool:
        return self.reporting is not None and version in self.reporting.consent_notices and locale in self.reporting.consent_notices[version]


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
