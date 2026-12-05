"""Write the input and output samples in project/samples/.

    python scripts/generate_samples.py hotspots   # no model
    python scripts/generate_samples.py redaction  # no model
    python scripts/generate_samples.py reports    # from the saved evaluation run, no new model calls
    python scripts/generate_samples.py route      # calls the model (about 5 calls)

Every output is what the code returned. Inputs are fictional, and nothing is
read from or written to the database.
"""

import argparse
import json
import os
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

# Fictional areas and in-memory journeys, whatever .env says.
os.environ.update(APP_ENV="dev", HOTSPOT_SOURCE="synthetic", JOURNEY_STORE="memory",
                  HOTSPOT_AREA_NAMES_ENABLED="false")

SAMPLES = PROJECT / "samples"
EVAL = PROJECT / "docs" / "evidence" / "analysis_eval_full_pipeline.json"
CASES = PROJECT / "tests" / "eval" / "cases.jsonl"

HOTSPOT_QUERY = {"country": "lk", "time_period": "all", "window_days": 30,
                 "bbox": "79.82,6.82,79.95,6.98"}
REPORT_CASES = ("low_verbal_01", "medium_physical_01", "medium_si_01", "medium_ta_01")


def save(name: str, data: object) -> None:
    path = SAMPLES / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {path.relative_to(PROJECT)}")


def plain(value: object) -> object:
    """A model or dataclass as JSON values."""
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return json.loads(json.dumps(asdict(value), default=str))


def client():
    from uuid import UUID

    from fastapi.testclient import TestClient

    from app.core.auth import CurrentUser
    from app.modules.journeys.router import signed_in_user
    from main import create_app

    # Route advice is written only for a signed-in traveller: a fictional one here.
    app = create_app()
    app.dependency_overrides[signed_in_user] = lambda: CurrentUser(
        id=UUID(int=1), email="sample@example.invalid", role="traveller")
    # Not used as a context manager, so no background loop starts.
    return TestClient(app)


def hotspots() -> None:
    from app.modules.hotspots.repository import fetch_eligible
    from app.shared.schemas.hotspots import HotspotQuery

    west, south, east, north = (float(part) for part in HOTSPOT_QUERY["bbox"].split(","))
    query = HotspotQuery(country="lk", south=south, west=west, north=north, east=east,
                         time_period="all", window_days=30)
    reports = [plain(report) for report in fetch_eligible(query)]
    response = client().get("/hotspots", params=HOTSPOT_QUERY)
    response.raise_for_status()
    save("hotspots/input.json", {"request": {"GET /hotspots": HOTSPOT_QUERY}, "eligible_reports": reports})
    save("hotspots/output.json", response.json())


def redaction() -> None:
    from app.modules.reports.service import redact

    text = ("A man followed me from the bus stop. My number is 0771234567, my email is "
            "traveller@example.com and my NIC is 955501234V.")
    save("redaction/input.json", {"step": "pattern redaction (before any model)", "text": text})
    save("redaction/output.json", plain(redact(text)))


def reports() -> None:
    cases = {case["id"]: case for case in
             (json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip())}
    run = json.loads(EVAL.read_text(encoding="utf-8"))
    results = {result["id"]: result for result in run["results"]}
    done = [result["id"] for result in run["results"] if result["completed"]]
    # One of each kind that finished, and one the critic sent back if there is one.
    wanted = [i for i in REPORT_CASES if i in done]
    for prefix in ("high_", "unknown_", "garbage_"):
        wanted += [i for i in done if i.startswith(prefix)][:1]
    wanted += [i for i in done if results[i]["revision_reason_codes"] and i not in wanted][:1]
    # And one that did not finish: in the app such a report goes to an officer.
    wanted += [r["id"] for r in run["results"]
               if not r["completed"] and r["failure_reason_codes"] != ["NOT_RUN"]
               and "RATE_LIMITED" not in r["failure_reason_codes"]][:1]
    for old in (SAMPLES / "reports").glob("*.json"):
        old.unlink()
    for case_id in wanted:
        result = results[case_id]
        calls = result["call_metrics"]
        save(f"reports/{case_id}-input.json",
             {"language": cases[case_id]["language"], "text": cases[case_id]["text"]})
        save(f"reports/{case_id}-output.json", {
            "model": run["primary_model"],
            "completed": result["completed"],
            "result": result["predicted"],
            "failure_reason_codes": result["failure_reason_codes"],
            "agent_trace": {
                "1_classifier": result["classifier"],
                "2_severity_assessor": result["severity_assessments"],
                "3_severity_critic": result["reviews"],
                "4_revision_reasons": result["revision_reason_codes"],
            },
            "model_calls": [{key: call.get(key) for key in
                             ("operation", "status_code", "total_tokens", "latency_ms")}
                            for call in calls["calls"]],
            "total_tokens": calls["total_tokens"],
            "expected_by_the_team": cases[case_id]["expected"],
        })


def route(request: dict, name: str = "route") -> dict:
    from app.modules.journeys.store import memory_store

    api = client()
    # The advice job runs as a background task, finished when this returns.
    planned = api.post("/journeys/routes", json=request)
    planned.raise_for_status()
    body = planned.json()
    case_id = body["advice"]["case_id"]
    advice = api.get(f"/journeys/routes/{case_id}/advice")
    advice.raise_for_status()
    record = memory_store.get_advice(case_id)
    save(f"{name}/input.json", {"POST /journeys/routes": request})
    save(f"{name}/output.json", {"generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                                 "routes": body, "advice": advice.json()})
    save(f"{name}/agent-trace.json", {"route_facts_given_to_agents": record.route_tools,
                                      "evidence_quality": record.evidence_quality,
                                      "messages": record.trace})
    return advice.json()


# Fictional trip between two public places (Kotahena to Borella) with a real choice of routes.
ROUTE_REQUEST = {"from": {"lat": 6.9485, "lng": 79.8607}, "to": {"lat": 6.9147, "lng": 79.8777},
                 "mode": "walk", "time_period": "all", "extra_time": "more", "language": "en"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=("hotspots", "redaction", "reports", "route"))
    what = parser.parse_args().what
    if what == "route":
        os.environ.update(ROUTE_ADVICE_LLM_ENABLED="true", ROUTE_AUDIT_LLM_ENABLED="true")
        advice = route(ROUTE_REQUEST)
        print("advice source:", advice["source"], advice["fallback_reason"])
    else:
        {"hotspots": hotspots, "redaction": redaction, "reports": reports}[what]()


if __name__ == "__main__":
    main()
