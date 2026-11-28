"""Generate paste-ready, insert-only demo SQL from checked-in source files."""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid5

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.countries import get_country
from scripts.import_legal_corpus import (
    _sql_array,
    _sql_text,
    chunk_document,
    read_metadata,
)
from scripts.import_support_resources import (
    _json_text,
    _sql_literal,
    _sql_text_array,
    read_validated_rows,
)

LEGAL_SOURCES = PROJECT_ROOT / "data" / "legal" / "sources"
SUPPORT_CSV = PROJECT_ROOT / "data" / "support_resources.csv"
OUTPUT = PROJECT_ROOT / "scripts" / "demo_data_insert.sql"
EXPECTED_LANGUAGES = {"en", "si", "ta"}
EXPECTED_SUPPORT_CATEGORIES = {"helpline", "police", "medical", "legal_aid"}


def _source_insert(metadata) -> str:
    columns = (
        "source_id,title,jurisdiction,citation,source_url,language,version,"
        "version_date,retrieved_at,verified_by,verified_at,reverify_by,active,"
        "legal_categories,incident_types,red_flags,subjects,authority_types"
    )
    values = [
        _sql_text(str(UUID(metadata.source_id))) + "::uuid",
        _sql_text(metadata.title),
        _sql_text(metadata.jurisdiction),
        _sql_text(metadata.citation),
        _sql_text(metadata.source_url),
        _sql_text(metadata.language),
        _sql_text(metadata.version),
        _sql_text(metadata.version_date) + "::date",
        _sql_text(metadata.retrieved_at) + "::timestamptz",
        _sql_text(metadata.verified_by),
        _sql_text(metadata.verified_at) + "::timestamptz",
        _sql_text(metadata.reverify_by) + "::timestamptz",
        "true",
        _sql_array(metadata.legal_categories),
        _sql_array(metadata.incident_types),
        _sql_array(metadata.red_flags),
        _sql_array(metadata.subjects),
        _sql_array(metadata.authority_types),
    ]
    return (
        "insert into public.legal_sources "
        f"({columns}) values ({', '.join(values)}) "
        "on conflict (source_id) do nothing;"
    )


def _chunk_insert(metadata, index: int, citation: str, passage: str) -> str:
    source_id = UUID(metadata.source_id)
    chunk_id = uuid5(source_id, f"legal-chunk:{index}")
    columns = (
        "chunk_id,source_id,chunk_index,source_title,source_citation,source_url,"
        "language,source_version,source_version_date,source_verified_at,"
        "provision_citation,passage,legal_categories,incident_types,red_flags,subjects"
    )
    values = [
        _sql_text(str(chunk_id)) + "::uuid",
        _sql_text(str(source_id)) + "::uuid",
        str(index),
        _sql_text(metadata.title),
        _sql_text(metadata.citation),
        _sql_text(metadata.source_url),
        _sql_text(metadata.language),
        _sql_text(metadata.version),
        _sql_text(metadata.version_date) + "::date",
        _sql_text(metadata.verified_at) + "::timestamptz",
        _sql_text(citation),
        _sql_text(passage),
        _sql_array(metadata.legal_categories),
        _sql_array(metadata.incident_types),
        _sql_array(metadata.red_flags),
        _sql_array(metadata.subjects),
    ]
    return (
        "insert into public.legal_source_chunks "
        f"({columns}) values ({', '.join(values)}) "
        "on conflict (chunk_id) do nothing;"
    )


def _support_insert(row: dict) -> str:
    columns = (
        "resource_id,country,category,name_si,name_ta,name_en,contact_details,"
        "languages_supported,districts_served,hours,hours_language,source_url,"
        "verified_by,verified_at,reverify_by,active"
    )
    values = [
        _sql_literal(row["resource_id"]),
        _sql_literal("lk"),
        _sql_literal(row["category"]),
        *[_sql_literal(row[f"name_{language}"]) for language in ("si", "ta", "en")],
        _sql_literal(_json_text(row["contact_details"])) + "::jsonb",
        _sql_text_array(row["languages_supported"]),
        _sql_text_array(row["districts_served"]),
        _sql_literal(row["hours"]),
        _sql_literal(row["hours_language"]),
        _sql_literal(row["source_url"]),
        _sql_literal(row["verified_by"]),
        _sql_literal(row["verified_at"]),
        _sql_literal(row["reverify_by"]),
        "true" if row["active"] else "false",
    ]
    return (
        "insert into public.support_resources "
        f"({columns}) values ({','.join(values)}) "
        "on conflict (resource_id) do nothing;"
    )


def _validate_sources(sources: list[tuple[object, list[tuple[str, str]]]]) -> None:
    now = datetime.now(timezone.utc)
    min_reverify = now + timedelta(days=183)
    source_ids = [str(UUID(metadata.source_id)) for metadata, _ in sources]
    chunk_ids = [
        str(uuid5(UUID(metadata.source_id), f"legal-chunk:{index}"))
        for metadata, chunks in sources
        for index, _ in enumerate(chunks)
    ]
    if len(set(source_ids)) != len(source_ids):
        raise ValueError("demo_source_id_duplicate")
    if len(set(chunk_ids)) != len(chunk_ids):
        raise ValueError("demo_chunk_id_duplicate")

    mapping = json.loads(
        (
            PROJECT_ROOT
            / "app"
            / "agents"
            / "incident_analysis"
            / "resource_lookup_mapping.json"
        ).read_text(encoding="utf-8")
    )
    expected_types = set(mapping["incident_types"]) - {"garbage"}
    found_pairs = set()
    for metadata, chunks in sources:
        verified = datetime.fromisoformat(metadata.verified_at.replace("Z", "+00:00"))
        reverify = datetime.fromisoformat(metadata.reverify_by.replace("Z", "+00:00"))
        if (
            "DEMO" not in metadata.title.upper()
            or "NOT LAW" not in metadata.citation.upper()
            or "DEMO" not in metadata.verified_by.upper()
            or reverify < min_reverify
            or not chunks
        ):
            raise ValueError("demo_legal_source_marker_or_date_invalid")
        incident_type = metadata.incident_types[0]
        if (
            incident_type not in expected_types
            or len(metadata.incident_types) != 1
            or metadata.language not in EXPECTED_LANGUAGES
            or verified > now
            or set(metadata.legal_categories)
            != set(mapping["incident_types"][incident_type]["legal_tags"])
        ):
            raise ValueError("demo_legal_source_coverage_invalid")
        found_pairs.add((incident_type, metadata.language))
    expected_pairs = {
        (incident_type, language)
        for incident_type in expected_types
        for language in EXPECTED_LANGUAGES
    }
    if found_pairs != expected_pairs:
        raise ValueError("demo_legal_source_language_coverage_incomplete")


def _validate_support(rows: list[dict]) -> None:
    if {row["category"] for row in rows} != EXPECTED_SUPPORT_CATEGORIES:
        raise ValueError("demo_support_category_coverage_invalid")
    districts = set(get_country("lk").districts)
    now = datetime.now(timezone.utc)
    min_reverify = now + timedelta(days=183)
    for row in rows:
        if (
            set(row["districts_served"]) != districts
            or set(row["languages_supported"]) != EXPECTED_LANGUAGES
            or "DEMO" not in row["verified_by"].upper()
            or "DEMO" not in row["name_en"].upper()
            or row["reverify_by"] < min_reverify.isoformat()
        ):
            raise ValueError("demo_support_row_marker_or_coverage_invalid")


def main() -> int:
    source_entries = []
    for metadata_path in sorted(LEGAL_SOURCES.glob("demo-*.json")):
        metadata = read_metadata(metadata_path)
        document = metadata_path.with_suffix(".md").read_text(encoding="utf-8")
        source_entries.append((metadata, chunk_document(document)))
    _validate_sources(source_entries)

    support_rows = read_validated_rows(SUPPORT_CSV)
    _validate_support(support_rows)

    statements = [
        "-- DEMO DATA ONLY. Paste into Supabase SQL Editor; never use in production.",
        "-- Generated by python scripts/build_demo_data_insert.py.",
        "-- Existing IDs are preserved with ON CONFLICT DO NOTHING.",
        "begin;",
    ]
    statements.extend(_support_insert(row) for row in support_rows)
    for metadata, chunks in source_entries:
        statements.append(_source_insert(metadata))
        statements.extend(
            _chunk_insert(metadata, index, citation, passage)
            for index, (citation, passage) in enumerate(chunks)
        )
    statements.append("commit;")
    OUTPUT.write_text("\n".join(statements) + "\n", encoding="utf-8")
    print(
        "Generated scripts/demo_data_insert.sql: "
        f"support_resources={len(support_rows)}, "
        f"legal_sources={len(source_entries)}, "
        f"legal_source_chunks={sum(len(chunks) for _, chunks in source_entries)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
