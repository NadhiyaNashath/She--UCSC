from typing import get_args

from app.agents.incident_analysis.resource_lookup_mapping import (
    EMERGENCY_RESOURCE_CATEGORIES,
    map_final_analysis,
    should_run_resource_lookups,
)
from app.agents.incident_analysis.schemas import (
    IncidentAnalysisOutput,
    IncidentType,
    Severity,
)
from app.modules.legal_info.schemas import LegalCategory
from app.modules.support_resources.schemas import SupportResourceCategory


def _analysis(incident_type, severity, *, confidence=0.8, red_flags=None):
    return IncidentAnalysisOutput.model_validate({
        "incident_type": incident_type,
        "severity": severity,
        "confidence": confidence,
        "red_flags": red_flags or [],
        "missing_details": [],
        "summary_en": "A fictional incident was reported.",
    })


def test_mapping_covers_every_incident_type_and_severity_with_valid_categories():
    valid_support = set(get_args(SupportResourceCategory))
    valid_legal = set(get_args(LegalCategory))

    for incident_type in get_args(IncidentType):
        for severity in get_args(Severity):
            policy = map_final_analysis(_analysis(incident_type, severity), "en")
            assert set(policy.support_categories) <= valid_support
            assert set(policy.legal_tags) <= valid_legal
            if incident_type == "garbage":
                assert policy.support_categories == []
                assert policy.legal_tags == []
            else:
                assert policy.support_categories
                assert policy.legal_tags


def test_high_severity_and_life_threat_order_emergency_categories_first():
    high = map_final_analysis(_analysis("theft", "high"), "en")
    threat = map_final_analysis(
        _analysis("verbal_harassment", "medium", red_flags=["threat_to_life"]),
        "en",
    )

    assert high.prioritize_emergency is True
    assert high.support_categories[:3] == list(EMERGENCY_RESOURCE_CATEGORIES)
    assert threat.prioritize_emergency is True
    assert threat.support_categories[:3] == list(EMERGENCY_RESOURCE_CATEGORIES)


def test_lookup_gate_and_report_language_aliases():
    assert should_run_resource_lookups(_analysis("garbage", "unknown")) is False
    assert should_run_resource_lookups(
        _analysis("unknown", "unknown", confidence=0.49),
    ) is False
    assert should_run_resource_lookups(
        _analysis("unknown", "unknown", confidence=0.5),
    ) is True
    assert map_final_analysis(_analysis("stalking", "medium"), "si_en").language == "si"
    assert map_final_analysis(_analysis("stalking", "medium"), "ta_en").language == "ta"
