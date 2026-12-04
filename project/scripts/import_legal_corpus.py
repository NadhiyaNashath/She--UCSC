"""Validate supplied legal sources and emit reviewed SQL; never connects to a DB."""

import argparse
import json
import re
import sys
from pathlib import Path
from uuid import UUID, uuid5

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from pydantic import ValidationError  # noqa: E402

from app.modules.legal_info.schemas import (
    LEGAL_CHUNK_MAX_CHARACTERS,
    LegalSourceMetadata,
)

_TODO = re.compile(r"\bTODO\b|REPLACE-WITH|PLACEHOLDER", re.IGNORECASE)


def _sql_text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _sql_array(values: list[str]) -> str:
    if not values:
        return "array[]::text[]"
    return "array[" + ", ".join(_sql_text(value) for value in values) + "]::text[]"


def read_metadata(path: Path) -> LegalSourceMetadata:
    try:
        raw = path.read_text(encoding="utf-8")
        if _TODO.search(raw):
            raise ValueError("legal_metadata_placeholder")
        metadata = LegalSourceMetadata.model_validate_json(raw)
        if metadata.verified_by.strip().lower().startswith(("todo", "unassigned")):
            raise ValueError("legal_metadata_unverified")
        return metadata
    except (OSError, UnicodeError, ValueError, ValidationError):
        raise ValueError("legal_metadata_invalid") from None


def _markdown_sections(document: str) -> list[tuple[str, str]]:
    if not document.strip() or _TODO.search(document):
        raise ValueError("legal_document_placeholder")
    sections: list[tuple[str, list[str]]] = []
    section_label = None
    subsection_label = None
    current: list[str] = []

    def flush():
        nonlocal current
        if section_label is None:
            if any(line.strip() for line in current):
                raise ValueError("legal_text_outside_provision")
            return
        text = "\n".join(current).strip()
        if not text:
            raise ValueError("legal_provision_empty")
        label = section_label
        if subsection_label:
            label = f"{section_label} / {subsection_label}"
        sections.append((label, text))
        current = []

    for line in document.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.startswith("## ") and not line.startswith("### "):
            flush()
            section_label = line[3:].strip()
            subsection_label = None
            current = []
            if not section_label or _TODO.search(section_label):
                raise ValueError("legal_provision_heading_invalid")
        elif line.startswith("### "):
            if section_label is None:
                raise ValueError("legal_subsection_without_section")
            flush()
            subsection_label = line[4:].strip()
            current = []
            if not subsection_label or _TODO.search(subsection_label):
                raise ValueError("legal_provision_heading_invalid")
        elif section_label is None and line.startswith("# "):
            continue
        elif section_label is None and not line.strip():
            continue
        else:
            current.append(line)
    flush()
    if not sections:
        raise ValueError("legal_document_has_no_provisions")
    return sections


def chunk_document(document: str) -> list[tuple[str, str]]:
    """Split at provision headings and paragraph boundaries, preserving citation."""
    chunks: list[tuple[str, str]] = []
    for citation, provision_text in _markdown_sections(document):
        paragraphs = [part.strip() for part in re.split(r"\n\s*\n", provision_text) if part.strip()]
        current: list[str] = []
        current_length = 0
        for paragraph in paragraphs:
            if len(paragraph) > LEGAL_CHUNK_MAX_CHARACTERS:
                raise ValueError("legal_paragraph_exceeds_chunk_limit")
            next_length = current_length + (2 if current else 0) + len(paragraph)
            if current and next_length > LEGAL_CHUNK_MAX_CHARACTERS:
                chunks.append((citation, "\n\n".join(current)))
                current = []
                current_length = 0
            current.append(paragraph)
            current_length += (2 if current_length else 0) + len(paragraph)
        if current:
            chunks.append((citation, "\n\n".join(current)))
    if not chunks:
        raise ValueError("legal_document_has_no_chunks")
    return chunks


def emit_sql(metadata: LegalSourceMetadata, document: str) -> str:
    chunks = chunk_document(document)
    source_id = UUID(metadata.source_id)
    source_columns = (
        "source_id,title,jurisdiction,citation,source_url,language,version,version_date,"
        "retrieved_at,verified_by,verified_at,reverify_by,active,legal_categories,"
        "incident_types,red_flags,subjects,authority_types"
    )
    source_values = [
        f"{source_id}::uuid",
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
    source_update = ", ".join(
        f"{column}=excluded.{column}"
        for column in source_columns.split(",")
        if column != "source_id"
    )
    statements = [
        "begin;",
        f"insert into public.legal_sources ({source_columns}) values "
        f"({', '.join(source_values)}) on conflict (source_id) do update set {source_update};",
        f"delete from public.legal_source_chunks where source_id = '{source_id}';",
    ]
    for index, (citation, passage) in enumerate(chunks):
        chunk_id = uuid5(source_id, f"legal-chunk:{index}")
        values = [
            f"{chunk_id}::uuid",
            f"{source_id}::uuid",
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
        statements.append(
            "insert into public.legal_source_chunks "
            "(chunk_id,source_id,chunk_index,source_title,source_citation,source_url,"
            "language,source_version,source_version_date,source_verified_at,"
            "provision_citation,passage,legal_categories,incident_types,red_flags,subjects) values "
            f"({', '.join(values)});"
        )
    statements.extend(("commit;", "notify pgrst, 'reload schema';"))
    return "\n".join(statements) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", required=True, type=Path)
    parser.add_argument("--document", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        metadata = read_metadata(args.metadata)
        document = args.document.read_text(encoding="utf-8")
        sys.stdout.write(emit_sql(metadata, document))
    except (OSError, UnicodeError, ValueError, ValidationError):
        sys.stderr.write("legal_ingest_invalid\n")
        return 2
    return 0


if __name__ == "__main__":
    # Sinhala and Tamil sources: write UTF-8 even where the console default
    # (Windows cp1252) cannot encode them.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
