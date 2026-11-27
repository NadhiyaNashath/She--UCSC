"""Validate a curated CSV and emit owner-applied SQL; never connects to a database."""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.countries import get_country
from app.modules.support_resources.schemas import SupportResourceRecord

_COLUMNS = [
    "resource_id",
    "category",
    "name_si",
    "name_ta",
    "name_en",
    "contact_details_json",
    "languages_supported_json",
    "districts_served_json",
    "hours",
    "hours_language",
    "source_url",
    "verified_by",
    "verified_at",
    "reverify_by",
    "active",
]


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _json_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _sql_text_array(values: list[str]) -> str:
    items = ",".join(_sql_literal(value) for value in values)
    return f"array[{items}]::text[]"


def _timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp_timezone_required")
    return parsed.astimezone(timezone.utc)


def read_validated_rows(path: Path) -> list[dict]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != _COLUMNS:
                raise ValueError("header_invalid")
            source_rows = list(reader)
    except (OSError, UnicodeError, csv.Error):
        raise ValueError("csv_read_failed") from None
    if not source_rows:
        raise ValueError("csv_empty")

    districts = set(get_country("lk").districts)
    validated = []
    seen_ids = set()
    for row_number, row in enumerate(source_rows, start=2):
        if any(value is None for value in row.values()) or set(row) != set(_COLUMNS):
            raise ValueError(f"row_{row_number}_incomplete")
        if any(not str(value).strip() or str(value).strip().upper() == "TODO" for value in row.values()):
            raise ValueError(f"row_{row_number}_incomplete")
        try:
            resource_id = UUID(row["resource_id"])
            contacts = json.loads(row["contact_details_json"])
            languages = json.loads(row["languages_supported_json"])
            served_districts = json.loads(row["districts_served_json"])
            active_value = row["active"].strip().lower()
            if active_value not in {"true", "false"}:
                raise ValueError
            data = {
                "resource_id": resource_id,
                "country": "lk",
                "category": row["category"],
                "name_si": row["name_si"],
                "name_ta": row["name_ta"],
                "name_en": row["name_en"],
                "contact_details": contacts,
                "languages_supported": languages,
                "districts_served": served_districts,
                "hours": row["hours"],
                "hours_language": row["hours_language"],
                "source_url": row["source_url"],
                "verified_by": row["verified_by"],
                "verified_at": _timestamp(row["verified_at"]),
                "reverify_by": _timestamp(row["reverify_by"]),
                "active": active_value == "true",
            }
            record = SupportResourceRecord.model_validate(data)
            if not set(record.districts_served).issubset(districts):
                raise ValueError
            if resource_id in seen_ids:
                raise ValueError
            seen_ids.add(resource_id)
        except (ValueError, TypeError, json.JSONDecodeError):
            raise ValueError(f"row_{row_number}_invalid_or_incomplete") from None
        validated.append(record.model_dump(mode="json"))
    return validated


def emit_sql(rows: list[dict]) -> str:
    statements = ["begin;"]
    for row in rows:
        values = [
            _sql_literal(row["resource_id"]),
            _sql_literal(row["country"]),
            _sql_literal(row["category"]),
            *[_sql_literal(row[f"name_{language}"]) for language in ("si", "ta", "en")],
            _sql_literal(_json_text(row["contact_details"])),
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
        statements.append(
            "insert into public.support_resources "
            "(resource_id,country,category,name_si,name_ta,name_en,contact_details,"
            "languages_supported,districts_served,hours,hours_language,source_url,"
            "verified_by,verified_at,reverify_by,active) values "
            f"({','.join(values[:6])},{values[6]}::jsonb,{values[7]},"
            f"{values[8]},{','.join(values[9:15])},{values[15]});"
        )
    statements.append("commit;")
    return "\n".join(statements) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path)
    args = parser.parse_args()
    try:
        rows = read_validated_rows(args.csv_file)
        sys.stdout.write(emit_sql(rows))
    except (ValueError, KeyError):
        print("Support resource import rejected: invalid or incomplete input.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
