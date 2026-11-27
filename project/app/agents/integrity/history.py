"""Read-only, scoped duplicate candidates from the existing reporting tables.

Background-worker use only. No ownership/identity tables, joins, writes, or model
calls. A new client is obtained per lookup; report content is never retained.
"""

from datetime import date, datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.db import get_admin_client
from app.shared.schemas.case_record import ReportRecord
from app.agents.integrity.duplicates import MAX_CANDIDATES, DuplicateContext, DuplicateReport

_FIELDS = ("id,country,region,status,received_at,redacted_source_text,incident_date,"
           "incident_clock_time,incident_timezone,location_kind,district_id,grid_id")


def _snapshot(row: dict) -> DuplicateReport:
    incident_date = date.fromisoformat(row["incident_date"]) if row.get("incident_date") else None
    incident_at = None
    if incident_date and row.get("incident_clock_time") and row.get("incident_timezone"):
        clock = time.fromisoformat(row["incident_clock_time"])
        if clock.tzinfo is not None:
            raise ValueError("invalid_duplicate_metadata")
        try:
            zone = ZoneInfo(row["incident_timezone"])
        except (ZoneInfoNotFoundError, ValueError):
            zone = None
        if zone is not None:
            # An ambiguous/nonexistent local time is not exact-time evidence.
            first = datetime.combine(incident_date, clock, zone)
            second = first.replace(fold=1)
            if first.utcoffset() == second.utcoffset():
                incident_at = first
    kind = row.get("location_kind")
    if kind not in (None, "district", "coarse_point") or row["status"] not in ("received", "withdrawn"):
        raise ValueError("invalid_duplicate_metadata")
    return DuplicateReport(
        id=str(row["id"]), country=row["country"], region=row["region"],
        redacted_text=row["redacted_source_text"], received_at=row["received_at"],
        incident_at=incident_at, incident_date=incident_date,
        grid_id=row.get("grid_id") if kind == "coarse_point" else None,
        district_id=row.get("district_id") if kind == "district" else None,
        withdrawn=row["status"] == "withdrawn",
    )


def load_duplicate_context(report: ReportRecord) -> DuplicateContext | None:
    """Use at most 500 previous active reports in the same country and region.

    Non-UUID scaffold reports have no database history. A truncated search is
    disclosed, so an empty result is never a claim about the entire database.
    Caller must sanitize any provider exception, never log its body or text.
    """
    try:
        report_id = str(UUID(report.id))
    except ValueError:
        return None
    client = get_admin_client()
    rows = (client.table("reports").select(_FIELDS).eq("id", report_id)
            .eq("country", report.country).eq("region", report.region)
            .eq("status", "received").limit(1).execute().data)
    if not isinstance(rows, list) or len(rows) > 1:
        raise ValueError("invalid_duplicate_history")
    if not rows:
        return None
    current = _snapshot(rows[0])
    previous = (client.table("reports").select(_FIELDS)
                .eq("country", report.country).eq("region", report.region)
                .eq("status", "received").neq("id", report_id)
                .lte("received_at", rows[0]["received_at"])
                .order("received_at", desc=True).order("id", desc=True)
                .limit(MAX_CANDIDATES + 1).execute().data)
    if not isinstance(previous, list) or len(previous) > MAX_CANDIDATES + 1:
        raise ValueError("invalid_duplicate_history")
    return DuplicateContext(current=current,
        previous_reports=tuple(_snapshot(row) for row in previous[:MAX_CANDIDATES]),
        candidates_truncated=len(previous) > MAX_CANDIDATES)
