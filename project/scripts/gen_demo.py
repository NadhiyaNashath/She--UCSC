"""Generate synthetic legal demo sources for lookup-eligible incident types."""

import json
from pathlib import Path
from uuid import UUID, uuid5

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCES = PROJECT_ROOT / "data" / "legal" / "sources"
MAPPING_PATH = (
    PROJECT_ROOT
    / "app"
    / "agents"
    / "incident_analysis"
    / "resource_lookup_mapping.json"
)
SOURCE_NAMESPACE = UUID("a35fb21b-2b98-5f8c-bb43-0c817c291f20")
VERIFIED_AT = "2026-11-28T00:00:00+00:00"
REVERIFY_BY = "2035-12-31T23:59:59+00:00"
LANGUAGES = {
    "en": "English",
    "si": "Sinhala",
    "ta": "Tamil",
}
PASSAGES = {
    "en": (
        "Synthetic DEMO text only. This is not law or legal advice. "
        "Contact an appropriate authority or qualified professional for real assistance."
    ),
    "si": (
        "මෙය කෘත්‍රිම DEMO පාඨයක් පමණි. මෙය නීතියක් හෝ නීති උපදෙසක් නොවේ. "
        "සැබෑ සහාය සඳහා සුදුසු බලධාරියෙකු හෝ සුදුසුකම් ලත් වෘත්තිකයෙකු අමතන්න."
    ),
    "ta": (
        "இது கற்பனை DEMO உரை மட்டுமே. இது சட்டமோ சட்ட ஆலோசனையோ அல்ல. "
        "உண்மையான உதவிக்கு பொருத்தமான அதிகாரியை அல்லது தகுதியான நிபுணரை அணுகவும்."
    ),
}


def _existing_source_id(path: Path, incident_type: str, language: str) -> str:
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        return str(UUID(existing["source_id"]))
    return str(uuid5(SOURCE_NAMESPACE, f"{incident_type}:{language}"))


def main() -> int:
    mapping = json.loads(MAPPING_PATH.read_text(encoding="utf-8"))
    incident_types = sorted(
        incident_type
        for incident_type in mapping["incident_types"]
        if incident_type != "garbage"
    )
    SOURCES.mkdir(parents=True, exist_ok=True)
    generated = 0

    for incident_type in incident_types:
        for language, language_name in LANGUAGES.items():
            stem = f"demo-{incident_type}-{language}"
            metadata_path = SOURCES / f"{stem}.json"
            document_path = SOURCES / f"{stem}.md"
            title = (
                f"DEMO Synthetic Example - {incident_type} - {language_name} "
                "- NOT LAW"
            )
            source_id = _existing_source_id(
                metadata_path,
                incident_type,
                language,
            )
            metadata = {
                "source_id": source_id,
                "title": title,
                "jurisdiction": "LK",
                "citation": (
                    f"DEMO - SYNTHETIC EXAMPLE, NOT LAW "
                    f"({incident_type}, {language})"
                ),
                "source_url": "https://example.com/demo-not-real",
                "language": language,
                "version": "demo-2",
                "version_date": "2026-11-28",
                "retrieved_at": VERIFIED_AT,
                "verified_by": "DEMO synthetic data, not verified, not law",
                "verified_at": VERIFIED_AT,
                "reverify_by": REVERIFY_BY,
                "active": True,
                "legal_categories": mapping["incident_types"][incident_type][
                    "legal_tags"
                ],
                "incident_types": [incident_type],
                "red_flags": [],
                "subjects": ["me", "someone_else"],
                "authority_types": ["police"],
            }
            metadata_path.write_text(
                json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            document = (
                f"# {title}\n\n"
                "## Synthetic DEMO passage, not law\n\n"
                f"{PASSAGES[language]}\n"
            )
            document_path.write_text(document, encoding="utf-8")
            generated += 1

    print(f"Generated {generated} DEMO source pairs for {len(incident_types)} incident types.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
