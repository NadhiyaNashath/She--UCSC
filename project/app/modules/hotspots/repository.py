"""Owner A: read eligible, coarsened report locations for clustering.

Two sources, one shape:

* Supabase ``public.hotspot_eligible_reports`` (migration 004). The view owns
  eligibility (received, not withdrawn, coarse_point only), so this code cannot
  widen it by accident. District-only reports are never in it and are never
  turned into points here. Of those, only **accepted** reports are used: ones
  Incident Analysis has classified (``report_analyses``, completed) that needed
  no review (no ``report_cases`` row), or whose review confirmed them. Reports
  awaiting review and dismissed ones are left out, as are reports the anomaly
  checks flagged (``report_integrity_checks``) and, without a confirming review,
  reports classified as garbage. This code narrows the view and never widens it.
* A committed **fictional** fixture, only when ``APP_ENV`` is ``dev`` or
  ``test`` and Supabase is not configured, so the map is demonstrable offline.

Production without Supabase fails closed (MapDataError -> 503); it never serves
fixture data as if it were real.
"""

import json
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import PROJECT_DIR, get_settings
from app.modules.hotspots.clustering import EligibleReport
from app.shared.schemas.hotspots import HotspotQuery

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "synthetic_eligible_reports.json"
TIME_PERIODS = {"morning", "afternoon", "evening", "night", "late_night", "unknown"}
MAX_ROWS = 5_000
PAGE_ROWS = 1_000
# A report in review is not yet accepted. Only this case state, or no case at all
# (nothing needed review), counts.
CONFIRMED_CASE = "confirmed"
# Incident Analysis's type for text that describes no incident (gibberish).
GARBAGE_TYPE = "garbage"
# Ids per lookup, so a request URL stays short.
LOOKUP_BATCH = 200


class MapDataError(RuntimeError):
    """Eligible reports could not be read. Carries no query values."""


def _matches_period(period: str, wanted: str) -> bool:
    # An unknown time is not evidence the incident happened at another time,
    # so unknown-time reports are kept under every filter.
    return wanted == "all" or period in (wanted, "unknown")


def _in_box(lat: float, lng: float, query: HotspotQuery) -> bool:
    return query.south <= lat <= query.north and query.west <= lng <= query.east


@lru_cache
def _fixture_rows() -> tuple[dict, ...]:
    try:
        payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MapDataError("synthetic_fixture_unreadable") from exc
    return tuple(payload.get("reports", []))


def _fixture_reports(query: HotspotQuery) -> list[EligibleReport]:
    reports = []
    for row in _fixture_rows():
        try:
            report = EligibleReport(
                latitude=float(row["centroid_latitude"]),
                longitude=float(row["centroid_longitude"]),
                time_period=row["time_period"] if row["time_period"] in TIME_PERIODS else "unknown",
                age_days=int(row["days_ago"]),
                incident_category=row.get("incident_category"),
                safety_concern=row.get("safety_concern"),
                severity=row.get("severity"),
                confidence=row.get("confidence"),
                region=row.get("region"),
            )
        except (KeyError, TypeError, ValueError):
            continue
        if row.get("country") != query.country or (query.region and row.get("region") != query.region):
            continue
        if report.age_days > query.window_days or not _in_box(report.latitude, report.longitude, query):
            continue
        if _matches_period(report.time_period, query.time_period):
            reports.append(report)
    return reports


def _classifications(client, ids: list[str]) -> dict[str, dict]:
    """Completed analyses of the accepted reports among these.

    A report with an anomaly flag (such as a possible duplicate) is always left
    out: anomalies are not sent to the authority, so a confirmation of the case
    says nothing about the flag. Gibberish is left out unless a review confirmed
    it.
    """
    found: dict[str, dict] = {}
    confirmed: set[str] = set()
    not_accepted: set[str] = set()
    flagged: set[str] = set()
    for start in range(0, len(ids), LOOKUP_BATCH):
        batch = ids[start:start + LOOKUP_BATCH]
        analyses = (client.table("report_analyses").select("report_id,incident_type,severity,confidence")
                    .eq("state", "completed").in_("report_id", batch).execute().data)
        cases = (client.table("report_cases").select("report_id,state")
                 .in_("report_id", batch).execute().data)
        checks = (client.table("report_integrity_checks").select("report_id,flags")
                  .in_("report_id", batch).execute().data)
        found.update({str(row["report_id"]): row for row in analyses})
        for row in cases:
            (confirmed if row["state"] == CONFIRMED_CASE else not_accepted).add(str(row["report_id"]))
        flagged.update(str(row["report_id"]) for row in checks if row.get("flags"))
    return {report_id: row for report_id, row in found.items()
            if report_id not in not_accepted and report_id not in flagged
            and (row.get("incident_type") != GARBAGE_TYPE or report_id in confirmed)}


def _eligible_rows(client, query: HotspotQuery, since: datetime) -> list[dict]:
    """Every matching report up to ``MAX_ROWS``, read in pages.

    The database API answers with at most 1,000 rows at a time, so one request
    would silently leave out the rest.
    """
    rows: list[dict] = []
    while len(rows) < MAX_ROWS:
        request = (
            client.table("hotspot_eligible_reports")
            .select("report_id,region,centroid_latitude,centroid_longitude,time_period,received_at")
            .eq("country", query.country)
            .gte("centroid_latitude", query.south).lte("centroid_latitude", query.north)
            .gte("centroid_longitude", query.west).lte("centroid_longitude", query.east)
            .gte("received_at", since.isoformat())
        )
        if query.region:
            request = request.eq("region", query.region)
        # Newest first, so the cap drops the oldest; the id makes the order stable.
        request = request.order("received_at", desc=True).order("report_id")
        page = request.range(len(rows), min(len(rows) + PAGE_ROWS, MAX_ROWS) - 1).execute().data
        if not isinstance(page, list):
            raise MapDataError("eligible_reports_unavailable")
        rows += page
        if len(page) < PAGE_ROWS:
            break
    return rows


def _supabase_reports(query: HotspotQuery) -> list[EligibleReport]:
    from app.core.db import get_admin_client

    since = datetime.now(UTC) - timedelta(days=query.window_days)
    try:
        client = get_admin_client()
        rows = _eligible_rows(client, query, since)
        analyses = _classifications(client, [str(row["report_id"]) for row in rows])
    except Exception:  # noqa: BLE001 - provider errors must not leak details
        # Without the classifications and checks, nothing can be shown to be accepted.
        raise MapDataError("eligible_reports_unavailable") from None

    now = datetime.now(UTC)
    reports = []
    for row in rows:
        analysis = analyses.get(str(row.get("report_id")))
        if analysis is None:
            continue  # not classified (yet), or not accepted
        try:
            confidence = analysis.get("confidence")
            received = datetime.fromisoformat(str(row["received_at"]).replace("Z", "+00:00"))
            period = row.get("time_period") or "unknown"
            report = EligibleReport(
                latitude=float(row["centroid_latitude"]),
                longitude=float(row["centroid_longitude"]),
                time_period=period if period in TIME_PERIODS else "unknown",
                age_days=max(0, (now - received).days),
                region=row.get("region"),
                incident_category=analysis.get("incident_type"),
                severity=analysis.get("severity"),
                confidence=None if confidence is None else float(confidence),
            )
        except (KeyError, TypeError, ValueError):
            continue  # a malformed row is skipped rather than failing the map
        if _matches_period(report.time_period, query.time_period):
            reports.append(report)
    return reports


class HotspotSourceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_DIR / ".env", extra="ignore", env_ignore_empty=True)

    # "synthetic" keeps the labelled fictional areas even when Supabase is
    # configured, so a developer can use Supabase for the rest of the app while
    # there are too few real reports to form an area. Honoured only in
    # APP_ENV=dev|test, so production never shows fixture data.
    hotspot_source: Literal["auto", "synthetic"] = "auto"


def uses_synthetic_data() -> bool:
    settings = get_settings()
    if HotspotSourceSettings().hotspot_source == "synthetic" and settings.app_env in ("dev", "test"):
        return True
    return not (settings.supabase_url and settings.supabase_secret_key)


def fetch_eligible(query: HotspotQuery) -> list[EligibleReport]:
    """Blocking read; call from a worker thread in async code."""
    if not uses_synthetic_data():
        return _supabase_reports(query)
    if get_settings().app_env in ("dev", "test"):
        return _fixture_reports(query)
    raise MapDataError("eligible_reports_not_configured")
