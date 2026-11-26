"""Owner A: background job running the route graph (Route Risk -> Integrity audit).

Scheduled after the /journeys/routes response is sent; never inside a request.
Reads and writes only the route_advice record (reference id + aggregate tool
output). Logs carry the job name and outcome code only.
"""

import logging
from dataclasses import replace

from app.modules.journeys.store import StoreUnavailable, get_store
from app.shared.schemas.case_record import CaseRecord

logger = logging.getLogger("safestep.jobs")


def run_route_advice(case_id: str) -> None:
    # Imported here: the orchestrator imports journeys tools, so a module-level
    # import would be circular, and request handlers must not load agents.
    from app.agents.orchestrator.graphs import build_route_graph
    from app.agents.route_risk.agent import RouteRiskAgent

    try:
        store = get_store()
        record = store.get_advice(case_id)
    except StoreUnavailable:
        logger.warning("route advice job skipped", extra={"job_name": "route_advice", "outcome": "store_unavailable"})
        return
    if record is None or record.status != "pending":
        return
    try:
        case = CaseRecord(id=case_id, country=record.country, region=record.region, route_tools=record.route_tools)
        result = build_route_graph(RouteRiskAgent.from_settings()).invoke({"case": case})["case"]
        approved = bool(result.integrity and result.integrity.passed and result.route_risk
                        and result.final_route_advice == result.route_risk.advice)
        # The graph's own fallback template is fixed English for any case; the
        # journey summary is the same kind of template but specific to this trip.
        advice, source = (result.final_route_advice, "route_risk_agent") if approved else (record.summary, "template")
        store.put_advice(replace(record, status="ready", advice=advice, source=source))
        logger.info("route advice job finished", extra={"job_name": "route_advice", "outcome": source})
    except Exception:  # noqa: BLE001 - a failed job marks itself unavailable; no details are logged
        try:
            store.put_advice(replace(record, status="unavailable"))
        except StoreUnavailable:
            pass
        logger.warning("route advice job failed", extra={"job_name": "route_advice", "outcome": "failed"})
