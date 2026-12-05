"""Show report Integrity node results using local example data only.

Run from project/: .venv/Scripts/python.exe -m scripts.demo_report_integrity
No database or model API is used. Edit SCENARIOS to try other inputs.
"""

from datetime import UTC, date, datetime

from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.duplicates import DuplicateContext, DuplicateReport
from app.agents.integrity.missing_information import ReportInformation
from app.agents.integrity.node import build_report_integrity_node
from app.shared.schemas.agent_message import IncidentAnalysisOutput
from app.shared.schemas.case_record import CaseRecord, ReportRecord

SCENARIOS = [
    # name, severity, summary, time/location provided, completed retries
    ("Complete information", "low", "A following incident was reported.", True, 0),
    ("High severity with missing time and location", "high", "An incident was reported.", False, 0),
    ("Analysis summary left empty", "low", "", True, 0),
    ("Missing information after one reanalysis", "high", "An incident was reported.", False, 1),
]


def main():
    print("LOCAL DEMONSTRATION - supplied example metadata, no database or API calls")
    print("request_reanalysis reports disagreement; Anuki's graph controls the retry limit.")
    text = "Someone followed me near the station yesterday evening."
    for name, severity, summary, provided, retries in SCENARIOS:
        report = ReportRecord(id="demo-report", country="lk", region="western", redacted_text=text)
        case = CaseRecord(id="demo-case", country="lk", region="western", report=report,
            incident_analysis=IncidentAnalysisOutput(severity=severity, summary=summary))
        context = DuplicateContext(
            current=DuplicateReport(id=report.id, country=report.country, region=report.region,
                redacted_text=text, received_at=datetime(2026, 12, 5, tzinfo=UTC),
                incident_date=date(2026, 12, 4) if provided else None,
                grid_id="demo-grid" if provided else None),
            current_information=ReportInformation(
                incident_time_provided=provided, approximate_location_provided=provided))
        node = build_report_integrity_node(IntegrityAgent(history_loader=lambda _report: context))
        result = node({"case": case, "completed_retries": retries})
        output = result["messages"][0].content
        print(f"\n{name}")
        print(f"  Input: severity={severity}, summary={summary!r}, time/location provided={provided}, retries={retries}")
        print(output.model_dump_json(indent=2, include={
            "passed", "evidence_quality", "request_reanalysis", "reason", "reasons"}))


if __name__ == "__main__":
    main()
