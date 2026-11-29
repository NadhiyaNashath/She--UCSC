"""Validated, data-driven mapping from final analysis to lookup policy."""

import json
from pathlib import Path
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict

from app.agents.incident_analysis.schemas import IncidentAnalysisOutput, IncidentType, RedFlag, Severity
from app.modules.legal_info.schemas import LegalCategory
from app.modules.support_resources.schemas import SupportLanguage, SupportResourceCategory


class LookupCategoryRule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    support_categories: list[SupportResourceCategory]
    legal_tags: list[LegalCategory]


class LookupMappingDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: Literal[1]
    emergency_priority_categories: list[SupportResourceCategory]
    emergency_priority_red_flags: list[RedFlag]
    language_aliases: dict[str, SupportLanguage]
    incident_types: dict[str, LookupCategoryRule]
    severities: dict[str, LookupCategoryRule]
    red_flags: dict[str, LookupCategoryRule]


class AnalysisLookupPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    incident_type: IncidentType
    severity: Severity
    red_flags: list[RedFlag]
    support_categories: list[SupportResourceCategory]
    legal_tags: list[LegalCategory]
    language: SupportLanguage
    prioritize_emergency: bool


def _load_mapping() -> LookupMappingDocument:
    path = Path(__file__).with_name("resource_lookup_mapping.json")
    try:
        document = LookupMappingDocument.model_validate_json(
            path.read_text(encoding="utf-8"),
        )
    except Exception as error:
        raise RuntimeError("incident_lookup_mapping_invalid") from error
    expected = {
        "incident_types": set(get_args(IncidentType)),
        "severities": set(get_args(Severity)),
        "red_flags": set(get_args(RedFlag)),
    }
    for name, keys in expected.items():
        if set(getattr(document, name)) != keys:
            raise RuntimeError(f"incident_lookup_mapping_{name}_incomplete")
    if set(document.language_aliases) != {"si", "si_en", "ta", "ta_en", "en", "unknown"}:
        raise RuntimeError("incident_lookup_mapping_languages_incomplete")
    if len(set(document.emergency_priority_categories)) != len(document.emergency_priority_categories):
        raise RuntimeError("incident_lookup_mapping_emergency_categories_duplicate")
    return document


_MAPPING = _load_mapping()
EMERGENCY_RESOURCE_CATEGORIES = tuple(_MAPPING.emergency_priority_categories)


def resolve_lookup_language(language: str) -> SupportLanguage:
    """Normalize supported and romanized source-language codes."""
    return _MAPPING.language_aliases.get(language, "en")


def should_run_resource_lookups(analysis: IncidentAnalysisOutput) -> bool:
    """Single lookup gate, evaluated against the current final analysis."""
    return not (
        analysis.incident_type == "garbage"
        or (
            analysis.incident_type == "unknown"
            and analysis.confidence < 0.5
        )
    )


def _combined_categories(rules: list[LookupCategoryRule], field: str) -> list:
    values = []
    for rule in rules:
        values.extend(getattr(rule, field))
    return list(dict.fromkeys(values))


def map_final_analysis(
    analysis: IncidentAnalysisOutput,
    report_language: str,
) -> AnalysisLookupPolicy:
    """Resolve the final analysis to ordered support categories and legal tags."""
    incident_rule = _MAPPING.incident_types[analysis.incident_type]
    severity_rule = _MAPPING.severities[analysis.severity]
    flag_rules = [_MAPPING.red_flags[flag] for flag in analysis.red_flags]
    support_categories = _combined_categories(
        [incident_rule, severity_rule, *flag_rules],
        "support_categories",
    )
    legal_tags = _combined_categories(
        [incident_rule, severity_rule, *flag_rules],
        "legal_tags",
    )
    prioritize_emergency = (
        analysis.incident_type != "garbage"
        and (
            analysis.severity == "high"
            or bool(set(analysis.red_flags).intersection(
                _MAPPING.emergency_priority_red_flags,
            ))
        )
    )
    if prioritize_emergency:
        support_categories = [
            *(
                category for category in EMERGENCY_RESOURCE_CATEGORIES
                if category in support_categories
            ),
            *(
                category for category in support_categories
                if category not in EMERGENCY_RESOURCE_CATEGORIES
            ),
        ]
    if analysis.incident_type == "garbage":
        support_categories = []
        legal_tags = []
    return AnalysisLookupPolicy(
        incident_type=analysis.incident_type,
        severity=analysis.severity,
        red_flags=analysis.red_flags,
        support_categories=support_categories,
        legal_tags=legal_tags,
        language=resolve_lookup_language(report_language),
        prioritize_emergency=prioritize_emergency,
    )


def legal_tags_for(
    incident_type: str,
    red_flags: list[str],
) -> tuple[LegalCategory, ...]:
    """Legacy/direct legal lookup mapping with no report-severity context."""
    if incident_type not in _MAPPING.incident_types:
        raise ValueError("incident_lookup_mapping_incident_type_invalid")
    if any(flag not in _MAPPING.red_flags for flag in red_flags):
        raise ValueError("incident_lookup_mapping_red_flag_invalid")
    rules = [
        _MAPPING.incident_types[incident_type],
        _MAPPING.severities["unknown"],
        *[_MAPPING.red_flags[flag] for flag in red_flags],
    ]
    return tuple(_combined_categories(rules, "legal_tags"))
