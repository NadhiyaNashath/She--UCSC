"""Owner D: report acknowledgements; discard raw text and retain no identity/state."""

from app.modules.reports.schemas import ConsentRequest, FollowupRequest, ReportRequest, ReportResponse
from app.shared.schemas.common import Coordinates

LOCATION_GRID_KM: float = 1.0


def redact(text: str) -> str:
    """STUB: discard the entire input; no actual redaction/detection implemented."""
    return "STUB: report text withheld; redaction implementation pending."


def coarsen(lat: float, lng: float) -> tuple[float, float]:
    """STUB: return one fictional ~1 km grid point, never the submitted location.

    LOCATION_GRID_KM specifies the future privacy resolution. This fixed output
    is not a geographic transformation and must not be used for navigation.
    """
    Coordinates(lat=lat, lng=lng)
    return (7.87, 80.77)


def intake(payload: ReportRequest) -> ReportResponse:
    return ReportResponse(id="stub-report", country=payload.country, region=payload.region, status="stub_received")


def followup(report_id: str, payload: FollowupRequest) -> ReportResponse:
    return ReportResponse(id=report_id, country=payload.country, region=payload.region, status="stub_followup_received")


def consent(report_id: str, payload: ConsentRequest) -> ReportResponse:
    return ReportResponse(id=report_id, country=payload.country, region=payload.region, status="stub_consent_received")
