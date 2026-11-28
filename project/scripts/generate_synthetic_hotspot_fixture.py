"""Owner A: build the FICTIONAL hotspot fixture used when Supabase is not configured.

Input is the previous project's synthetic map dataset (invented reports placed on
public landmarks; not real reports and not real risk). Every point is passed
through the reports module's spherical-bands-v1 ``coarsen`` tool, so the fixture
has exactly the shape of ``hotspot_eligible_reports``: ~1 km cell centres only,
no text, no ids, no raw coordinates.

    python scripts/generate_synthetic_hotspot_fixture.py path/to/synthetic_map_reports.json
"""

import json
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.modules.reports.service import coarsen  # noqa: E402  (script, not a module)

OUTPUT = Path(__file__).resolve().parents[1] / "app/modules/hotspots/fixtures/synthetic_eligible_reports.json"
# The source dataset was generated on this date; ages are kept relative to it so
# the fixture never silently ages out of the 30-day window.
SOURCE_DATE = date(2026, 10, 24)


def severity_band(value: int | None) -> str | None:
    if value is None:
        return None
    return "low" if value < 4 else "medium" if value < 7 else "high"


def main(source: Path) -> None:
    rows = json.loads(source.read_text(encoding="utf-8"))["reports"]
    out = []
    for row in rows:
        lat, lng = coarsen(float(row["latitude"]), float(row["longitude"]))
        occurred = datetime.fromisoformat(row["occurred_at"]).date()
        period = row.get("reported_time") or "unknown"
        out.append({
            "country": "lk",
            "region": "lk",
            "centroid_latitude": lat,
            "centroid_longitude": lng,
            "resolution_m": 1000,
            "time_period": "unknown" if period == "not_sure" else period,
            "days_ago": max(0, (SOURCE_DATE - occurred).days),
            # Analysis-shaped fields, present only so the map's category UI can be
            # exercised before report_analysis exists. Fictional.
            "incident_category": row.get("incident_category"),
            "safety_concern": row.get("safety_concern_category"),
            "severity": severity_band(row.get("severity")),
            "confidence": row.get("confidence"),
        })
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps({
        "synthetic": True,
        "warning": "Invented data. Not real reports and not real risk at these places.",
        "grid_version": "spherical-bands-v1",
        "generated_by": "scripts/generate_synthetic_hotspot_fixture.py",
        "reports": out,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(out)} fictional rows")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
