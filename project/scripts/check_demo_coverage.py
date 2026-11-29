"""Read-only coverage check; fails only for eligible lookup coverage gaps."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.incident_analysis.resource_lookup_mapping import map_final_analysis
from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
from app.core.countries import get_country
from app.core.db import get_admin_client
from pydantic import ValidationError
from app.modules.legal_info.schemas import LegalSourceMetadata
from app.modules.legal_info.service import _chunk_citation_matches_source
from app.modules.support_resources.repository import is_currently_servable
from app.modules.support_resources.schemas import SupportResourceRecord

LANGUAGES = ("en", "si", "ta")
LANGUAGE_FALLBACK = {
    "en": ("en",),
    "si": ("si", "en"),
    "ta": ("ta", "en"),
}
_LEGAL_CHUNK_COLUMNS = (
    "chunk_id,source_id,source_title,source_citation,source_url,language,"
    "source_version,source_version_date,source_verified_at,provision_citation,"
    "passage,legal_categories,incident_types,red_flags,subjects"
)


def _read_all(client, table: str, columns: str) -> list[dict]:
    rows = []
    offset = 0
    while True:
        batch = (
            client.table(table)
            .select(columns)
            .range(offset, offset + 999)
            .execute()
            .data
        )
        rows.extend(batch)
        if len(batch) < 1000:
            return rows
        offset += 1000


def _lookup_eligible(
    incident_type: str,
    language: str,
    support_rows: list[dict],
    legal_sources: dict[str, LegalSourceMetadata],
    chunks: list[dict],
    now: datetime,
) -> tuple[bool, bool, list[str], list[str]]:
    confidence = 0.5 if incident_type == "unknown" else 0.9
    analysis = IncidentAnalysisOutput(
        incident_type=incident_type,
        severity="low",
        confidence=confidence,
        red_flags=[],
        missing_details=[],
        summary_en="DEMO coverage check",
    )
    policy = map_final_analysis(analysis, language)
    districts = set(get_country("lk").districts)
    support_found = False
    for row in support_rows:
        try:
            record = SupportResourceRecord.model_validate_json(
                json.dumps(row, ensure_ascii=False),
            )
        except (ValidationError, TypeError, ValueError):
            continue
        if (
            record.country == "lk"
            and record.category in policy.support_categories
            and is_currently_servable(record, now=now)
            and set(record.districts_served) == districts
            and set(record.languages_supported).intersection(
                LANGUAGE_FALLBACK[language],
            )
        ):
            support_found = True
            break

    legal_categories = set(policy.legal_tags) | {"self_reporting"}
    legal_found = False
    for chunk in chunks:
        source = legal_sources.get(str(chunk.get("source_id")))
        if source is None:
            continue
        if (
            source.jurisdiction != "LK"
            or source.language != language
            or not source.active
            or incident_type not in source.incident_types
            or "me" not in source.subjects
            or not legal_categories.intersection(source.legal_categories)
            or not (
                datetime.fromisoformat(source.verified_at.replace("Z", "+00:00"))
                <= now
                < datetime.fromisoformat(source.reverify_by.replace("Z", "+00:00"))
            )
        ):
            continue
        row = dict(chunk)
        row["legal_sources"] = source.model_dump()
        if _chunk_citation_matches_source(row, source):
            legal_found = True
            break
    return (
        support_found,
        legal_found,
        policy.support_categories,
        policy.legal_tags,
    )


def main() -> int:
    client = get_admin_client()
    support_rows = _read_all(
        client,
        "support_resources",
        "resource_id,country,category,name_si,name_ta,name_en,contact_details,"
        "languages_supported,districts_served,hours,hours_language,source_url,"
        "verified_by,verified_at,reverify_by,active",
    )
    source_rows = _read_all(
        client,
        "legal_sources",
        "source_id,title,jurisdiction,citation,source_url,language,version,"
        "version_date,retrieved_at,verified_by,verified_at,reverify_by,active,"
        "legal_categories,incident_types,red_flags,subjects,authority_types",
    )
    chunks = _read_all(client, "legal_source_chunks", _LEGAL_CHUNK_COLUMNS)
    print(
        "Current row counts: "
        f"support_resources={len(support_rows)}, "
        f"legal_sources={len(source_rows)}, "
        f"legal_source_chunks={len(chunks)}"
    )
    print("incident_type | language | support_categories | legal_tags | card | passage")
    now = datetime.now(timezone.utc)
    legal_sources = {}
    for row in source_rows:
        try:
            source = LegalSourceMetadata.model_validate(row)
        except (ValidationError, TypeError, ValueError):
            continue
        legal_sources[source.source_id] = source

    missing = []
    for incident_type in sorted(legal_sources_type_keys()):
        if incident_type == "garbage":
            continue
        for language in LANGUAGES:
            support_found, legal_found, categories, tags = _lookup_eligible(
                incident_type,
                language,
                support_rows,
                legal_sources,
                chunks,
                now,
            )
            card_status = "yes" if support_found else "NO"
            passage_status = "yes" if legal_found else "NO"
            print(
                f"{incident_type} | {language} | {','.join(categories)} | "
                f"{','.join(tags)} | {card_status} | {passage_status}"
            )
            if not support_found or not legal_found:
                missing.append((incident_type, language))

    print("Excluded by design: garbage (all confidence levels).")
    print("Excluded by design: unknown with confidence below 0.5.")
    if missing:
        print(
            "Coverage gaps: "
            + ", ".join(f"{incident}/{language}" for incident, language in missing)
        )
        return 1
    return 0


def legal_sources_type_keys() -> set[str]:
    mapping_path = (
        PROJECT_ROOT
        / "app"
        / "agents"
        / "incident_analysis"
        / "resource_lookup_mapping.json"
    )
    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    return set(mapping["incident_types"]) - {"garbage"}


if __name__ == "__main__":
    raise SystemExit(main())
