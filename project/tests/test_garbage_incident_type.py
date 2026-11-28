from app.agents.incident_analysis.job import apply_garbage_confidence_safeguard
from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
from app.agents.orchestrator.rules import escalation_decision


def _analysis(**overrides):
    base = dict(
        incident_type="garbage", severity="low", confidence=0.9,
        red_flags=[], missing_details=[], summary_en="x",
    )
    base.update(overrides)
    return IncidentAnalysisOutput(**base)


def test_garbage_high_confidence_not_escalated():
    assert escalation_decision(_analysis())[0] is False


def test_garbage_low_confidence_downgraded_to_unknown():
    out = apply_garbage_confidence_safeguard(_analysis(confidence=0.4))
    assert out.incident_type == "unknown"
    assert escalation_decision(out)[0] is False


def test_garbage_with_red_flag_escalates():
    assert escalation_decision(_analysis(red_flags=["weapon"]))[0] is True


def test_garbage_high_severity_escalates_without_changing_severity():
    assert escalation_decision(_analysis(severity="high")) == (
        True, "high", "high_severity", "high",
    )


def test_short_real_texts_not_converted():
    for text_type in ["other", "unknown"]:
        out = apply_garbage_confidence_safeguard(_analysis(incident_type=text_type, confidence=0.1))
        assert out.incident_type == text_type
