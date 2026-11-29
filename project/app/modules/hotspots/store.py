"""Owner A: precomputed hotspot areas, stored by grid cell (migration 014).

Aggregates only. Withdrawal must reach the map at once, so a snapshot older than
any undelivered ``hotspot_invalidate`` outbox event is never served.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.modules.hotspots.clustering import Cluster

INVALIDATE_EVENT = "hotspot_invalidate"
MAX_EVENTS = 1_000
# Saved areas have a slot of their own for the current area rules, so a backend
# still running older rules cannot overwrite them. The tables have no column for
# this, so it is added to the stored number of days (30 is kept as 331; the table
# allows up to 365). Raise it by one when the rules for building areas change.
AREA_RULES_SLOT = 301


@dataclass(frozen=True, slots=True)
class Snapshot:
    computed_at: datetime
    suppressed_area_count: int
    clusters: list[Cluster]


class HotspotStore(Protocol):
    def read(self, country: str, time_period: str, window_days: int) -> Snapshot | None: ...
    def write(self, country: str, time_period: str, window_days: int, snapshot: Snapshot) -> None: ...
    def pending_invalidations(self, since: datetime | None = None) -> list[int]: ...
    def mark_delivered(self, ids: list[int], at: datetime) -> None: ...


def _key(country: str, time_period: str, window_days: int) -> dict:
    return {"country": country, "time_period": time_period, "window_days": window_days + AREA_RULES_SLOT}


def _row(country: str, time_period: str, window_days: int, at: datetime, c: Cluster) -> dict:
    return {
        **_key(country, time_period, window_days), "region": c.region,
        "computed_at": at.isoformat(), "area_id": c.id, "cell_id": c.cell_id,
        "centre_latitude": c.latitude, "centre_longitude": c.longitude, "radius_m": c.radius_m,
        "report_count": c.report_count, "intensity": c.intensity,
        "incident_categories": c.incident_categories, "safety_concerns": c.safety_concerns,
        "peak_time_period": c.peak_time_period, "most_recent_report_days_ago": c.most_recent_report_days_ago,
        "mean_confidence": c.mean_confidence, "evidence_level": c.evidence_level,
    }


def _cluster(row: dict) -> Cluster:
    return Cluster(
        id=row["area_id"], latitude=float(row["centre_latitude"]), longitude=float(row["centre_longitude"]),
        radius_m=float(row["radius_m"]), report_count=int(row["report_count"]), intensity=float(row["intensity"]),
        incident_categories=list(row.get("incident_categories") or []),
        safety_concerns=list(row.get("safety_concerns") or []), peak_time_period=row.get("peak_time_period"),
        most_recent_report_days_ago=int(row["most_recent_report_days_ago"]),
        mean_confidence=row.get("mean_confidence"), evidence_level=row["evidence_level"],
        region=row["region"], cell_id=row["cell_id"],
    )


class SupabaseHotspotStore:
    """Service-role access. Errors surface as exceptions; callers fall back to live clustering."""

    def __init__(self) -> None:
        from app.core.db import get_admin_client

        self._db = get_admin_client()

    def read(self, country: str, time_period: str, window_days: int) -> Snapshot | None:
        key = _key(country, time_period, window_days)
        runs = self._db.table("hotspot_runs").select("*").match(key).limit(1).execute().data
        if not runs:
            return None
        run = runs[0]
        rows = (self._db.table("hotspot_areas").select("*").match({**key, "computed_at": run["computed_at"]})
                .execute().data)
        clusters = sorted((_cluster(r) for r in rows), key=lambda c: int(c.id.rsplit("-", 1)[-1]))
        return Snapshot(datetime.fromisoformat(str(run["computed_at"]).replace("Z", "+00:00")),
                        int(run["suppressed_area_count"]), clusters)

    def write(self, country: str, time_period: str, window_days: int, snapshot: Snapshot) -> None:
        # New rows first, then the run row points at them, then old rows go: a
        # reader always sees one complete snapshot.
        key = _key(country, time_period, window_days)
        at = snapshot.computed_at
        if snapshot.clusters:
            self._db.table("hotspot_areas").insert(
                [_row(country, time_period, window_days, at, c) for c in snapshot.clusters]).execute()
        self._db.table("hotspot_runs").upsert(
            {**key, "computed_at": at.isoformat(), "suppressed_area_count": snapshot.suppressed_area_count},
            on_conflict="country,time_period,window_days").execute()
        self._db.table("hotspot_areas").delete().match(key).lt("computed_at", at.isoformat()).execute()

    def pending_invalidations(self, since: datetime | None = None) -> list[int]:
        """Withdrawals not yet handled. With ``since``, also any made after that
        time: a backend saving to another slot marks them handled without
        updating this one's areas."""
        events = self._db.table("report_outbox").select("id").eq("event_type", INVALIDATE_EVENT)
        events = (events.is_("delivered_at", "null") if since is None
                  else events.or_(f'delivered_at.is.null,created_at.gt."{since.isoformat()}"'))
        return [int(r["id"]) for r in events.limit(MAX_EVENTS).execute().data]

    def mark_delivered(self, ids: list[int], at: datetime) -> None:
        if ids:
            (self._db.table("report_outbox").update({"delivered_at": at.isoformat()}).in_("id", ids)
             .eq("event_type", INVALIDATE_EVENT).execute())
