"""Build the route-advice eval scenarios from the real routing pipeline (no model calls).

Each fictional trip between public places in the synthetic-hotspot area runs
through POST /journeys/routes with the route model and audit disabled: OSRM
(public router) gives the candidates, the real scorer gives exposure, the
allowed set and the suggestion, and Integrity's corridor assessment gives the
evidence quality. The case record the route graph saw is saved as a scenario.

Labels are derived by rule from the tool output, not written by hand:
  allowed_route_ids    routes the scorer allows (fewest avoidable reported areas)
  min_allowed_exposure the exposure_count every allowed route shares
  rules_pick           the scorer's suggestion, else the quickest allowed route
  model_invoked        whether production would call the route model at all
                       (more than one route and some exposure)

Usage: python scripts/build_route_scenarios.py [--out tests/eval/route_scenarios.jsonl]
"""

import argparse
import json
import os
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
os.environ.update(APP_ENV="dev", HOTSPOT_SOURCE="synthetic", JOURNEY_STORE="memory",
                  HOTSPOT_AREA_NAMES_ENABLED="false", ROUTE_ADVICE_LLM_ENABLED="false",
                  ROUTE_AUDIT_LLM_ENABLED="false")

# Fictional trips between public places inside the synthetic-hotspot box (Colombo).
PLACES = {
    "kotahena": (6.9485, 79.8607), "borella": (6.9147, 79.8777), "fort": (6.9344, 79.8500),
    "maradana": (6.9290, 79.8650), "town_hall": (6.9157, 79.8636), "bambalapitiya": (6.8890, 79.8560),
    "wellawatte": (6.8740, 79.8590), "kirulapone": (6.8790, 79.8780), "rajagiriya": (6.9090, 79.8950),
    "dematagoda": (6.9370, 79.8790),
}
TRIPS = [
    ("kotahena", "borella", "walk", "more", "en"), ("kotahena", "borella", "drive", "default", "en"),
    ("fort", "town_hall", "walk", "default", "en"), ("maradana", "bambalapitiya", "walk", "any", "en"),
    ("fort", "kirulapone", "drive", "more", "en"), ("dematagoda", "town_hall", "walk", "more", "en"),
    ("rajagiriya", "maradana", "drive", "default", "en"), ("wellawatte", "borella", "walk", "more", "en"),
    ("kotahena", "town_hall", "walk", "any", "en"), ("borella", "fort", "drive", "any", "en"),
    ("kotahena", "borella", "walk", "more", "si"), ("fort", "town_hall", "walk", "default", "ta"),
    ("maradana", "bambalapitiya", "walk", "any", "si"), ("dematagoda", "town_hall", "walk", "more", "ta"),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=PROJECT / "tests" / "eval" / "route_scenarios.jsonl")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    from fastapi.testclient import TestClient

    from app.modules.journeys.reasoning import rules_pick
    from app.modules.journeys.store import memory_store
    from main import create_app

    api = TestClient(create_app())
    rows = []
    for index, (start, end, mode, extra, language) in enumerate(TRIPS[:args.limit or None]):
        request = {"from": dict(zip(("lat", "lng"), PLACES[start])), "to": dict(zip(("lat", "lng"), PLACES[end])),
                   "mode": mode, "time_period": "all", "extra_time": extra, "language": language}
        planned = api.post("/journeys/routes", json=request)
        planned.raise_for_status()
        body = planned.json()
        record = memory_store.get_advice(body["advice"]["case_id"])
        tools = record.route_tools
        allowed = [r["route_id"] for r in tools if r.get("allowed")]
        scenario = {
            "id": f"route_{index + 1:02d}_{start}_{end}_{mode}_{extra}_{language}",
            "request": request,
            "uses_street_network": body.get("uses_street_network"),
            "route_tools": tools, "route_context": record.context, "corridor": record.corridor,
            "evidence_quality": record.evidence_quality,
            "labels": {
                "source": "derived by rule from the real scorer's tool output; not hand-labelled",
                "allowed_route_ids": allowed,
                "min_allowed_exposure": min((r["exposure_count"] for r in tools if r.get("allowed")), default=None),
                "rules_pick": rules_pick(tools),
                "model_invoked": len(tools) > 1 and any(r.get("exposure_count") for r in tools),
            },
        }
        rows.append(scenario)
        print(scenario["id"], "routes", len(tools), "allowed", allowed, "exposures",
              [r["exposure_count"] for r in tools], "model_invoked", scenario["labels"]["model_invoked"],
              "street", body.get("uses_street_network"), flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


if __name__ == "__main__":
    main()
