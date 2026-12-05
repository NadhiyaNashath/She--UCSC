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

TRIPS are the first set: time_period "all", built on the public router.
CHOICE_TRIPS were picked because the scorer allows two or more routes, so the
model has a real choice; several are in the evening or at night, which weighs
only the reports of that period. They need SafeStep's own OSRM (infra/osrm and
OSRM_REGIONS), and the script stops if one no longer offers a choice.

Scenarios already in the output file are kept as they are, because recorded
runs refer to them; --rebuild builds every one again.

Usage: python scripts/build_route_scenarios.py [--out tests/eval/route_scenarios.jsonl] [--rebuild]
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
# (from, to, mode, extra_time, language, time_period)
CHOICE_TRIPS = [
    ("kotahena", "borella", "walk", "default", "en", "all"),
    ("kotahena", "town_hall", "walk", "default", "si", "evening"),
    ("kotahena", "town_hall", "drive", "default", "en", "evening"),
    ("fort", "rajagiriya", "walk", "default", "en", "evening"),
    ("kotahena", "bambalapitiya", "drive", "default", "ta", "night"),
    ("borella", "bambalapitiya", "drive", "more", "en", "night"),
    ("fort", "bambalapitiya", "walk", "default", "si", "night"),
    ("fort", "wellawatte", "drive", "any", "en", "night"),
    ("maradana", "bambalapitiya", "drive", "default", "en", "night"),
    ("town_hall", "wellawatte", "drive", "default", "si", "night"),
    ("bambalapitiya", "rajagiriya", "drive", "any", "en", "night"),
    ("bambalapitiya", "dematagoda", "drive", "default", "ta", "night"),
    ("kotahena", "wellawatte", "drive", "default", "en", "all"),
    ("borella", "dematagoda", "walk", "default", "en", "all"),
    ("fort", "dematagoda", "drive", "more", "ta", "all"),
    ("maradana", "wellawatte", "drive", "default", "en", "all"),
]


def specs() -> list[tuple[str, dict, bool]]:
    """(scenario id, route request, picked for its choice of routes), in file order."""
    rows = [(trip, "all", False) for trip in TRIPS] + [(trip[:5], trip[5], True) for trip in CHOICE_TRIPS]
    out = []
    for index, ((start, end, mode, extra, language), period, choice) in enumerate(rows, 1):
        name = f"route_{index:02d}_{start}_{end}_{mode}_{extra}_{language}"
        request = {"from": dict(zip(("lat", "lng"), PLACES[start])), "to": dict(zip(("lat", "lng"), PLACES[end])),
                   "mode": mode, "time_period": period, "extra_time": extra, "language": language}
        out.append((f"{name}_{period}" if choice else name, request, choice))
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=PROJECT / "tests" / "eval" / "route_scenarios.jsonl")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()

    from uuid import UUID

    from fastapi.testclient import TestClient

    from app.core.auth import CurrentUser
    from app.modules.journeys.config import get_journey_settings
    from app.modules.journeys.reasoning import rules_pick
    from app.modules.journeys.router import signed_in_user
    from app.modules.journeys.store import memory_store
    from main import create_app

    kept = {}
    if args.out.exists() and not args.rebuild:
        kept = {row["id"]: row for row in map(json.loads, args.out.read_text(encoding="utf-8").splitlines())}
    wanted = specs()[:args.limit or None]
    if any(choice and name not in kept for name, _, choice in wanted) and not get_journey_settings().osrm_regions:
        sys.exit("The trips with a choice of routes need SafeStep's own OSRM: see infra/osrm and OSRM_REGIONS.")

    app = create_app()
    # Route advice is written only for a signed-in traveller: a fictional one here.
    app.dependency_overrides[signed_in_user] = lambda: CurrentUser(
        id=UUID(int=1), email="eval@example.invalid", role="traveller")
    api = TestClient(app)
    rows = []
    for name, request, choice in wanted:
        if name in kept:
            rows.append(kept[name])
            continue
        planned = api.post("/journeys/routes", json=request)
        planned.raise_for_status()
        body = planned.json()
        record = memory_store.get_advice(body["advice"]["case_id"])
        tools = record.route_tools
        allowed = [r["route_id"] for r in tools if r.get("allowed")]
        scenario = {
            "id": name,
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
        if choice and (len(allowed) < 2 or not scenario["labels"]["model_invoked"]):
            sys.exit(f"{name} no longer offers a choice of routes (allowed {allowed}); pick another trip.")
        rows.append(scenario)
        print(scenario["id"], "routes", len(tools), "allowed", allowed, "exposures",
              [r["exposure_count"] for r in tools], "model_invoked", scenario["labels"]["model_invoked"],
              "street", body.get("uses_street_network"), flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    several = sum(len(r["labels"]["allowed_route_ids"]) > 1 for r in rows)
    print(f"{len(rows)} scenarios, {several} with two or more allowed routes")


if __name__ == "__main__":
    main()
