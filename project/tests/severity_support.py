from app.agents.incident_analysis.severity_assessor import (
    MockSeverityAssessor,
    SEVERITY_FACTOR_NAMES,
)


def severity_result(severity="medium", confidence=0.9, factor_values=None):
    factor_values = factor_values or {}
    return {
        "factors": {
            name: {
                "value": factor_values.get(name, "unknown"),
                "evidence_note": "not stated",
            }
            for name in SEVERITY_FACTOR_NAMES
        },
        "severity": severity,
        "confidence": confidence,
        "rationale": f"The available evidence supports {severity} severity.",
    }


def default_severity_assessor(severity="medium", confidence=0.9, factor_values=None):
    return MockSeverityAssessor([
        severity_result(severity, confidence, factor_values),
    ])
