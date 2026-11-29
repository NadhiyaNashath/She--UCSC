"""Owner A: background job running the route graph.

Integrity assesses corridor evidence -> Route Risk drafts -> Integrity audits -> one
revision -> fixed template. Scheduled after the /journeys/routes response is
sent; never inside a request. Reads and writes only the route_advice record
(reference id, aggregate tool output, journey situation), and stores the
graph's trace and the final case record with the result, so the journey can be
replayed through a single agent (see replay.py). Logs carry the job name and outcome code only.
"""

import json
import logging
import time
from dataclasses import replace
from datetime import UTC, datetime

from app.modules.journeys.reasoning import audit_route_pick
from app.modules.journeys.store import AdviceRecord, StoreUnavailable, get_store
from app.shared.schemas.case_record import CaseRecord
from app.shared.schemas.trace_entry import TraceEntry

logger = logging.getLogger("safestep.jobs")

# Approved AI advice is kept this long, in this process only.
REUSE_SECONDS = 3600.0
REUSE_LIMIT = 200
_recent: dict[str, tuple[float, AdviceRecord]] = {}


def reset() -> None:
    """Forget remembered advice (tests)."""
    _recent.clear()


def _facts_key(record: AdviceRecord) -> str:
    """What the advice is about, rounded so a few metres of GPS drift do not matter."""
    rounded = [{name: round(value) if name in ("time_minutes", "extra_minutes") else
                round(value, 1) if isinstance(value, float) else value for name, value in row.items()}
               for row in record.route_tools]
    return json.dumps([record.country, record.region, record.context, record.corridor, rounded], sort_keys=True)


def _remembered(record: AdviceRecord) -> AdviceRecord | None:
    """Earlier advice for the same facts, if it still passes the rules against today's figures."""
    found = _recent.get(_facts_key(record))
    if found is None or time.monotonic() - found[0] > REUSE_SECONDS:
        return None
    earlier = found[1]
    pick = (earlier.case_record.get("route_risk") or {}).get("recommended_route_id")
    language = record.context.get("language", "en")
    if not audit_route_pick(earlier.advice or "", record.route_tools, pick, language)[0]:
        return None
    # No agent ran for this case, and its trace says exactly that.
    trace = [TraceEntry(country=record.country, region=record.region, sender="orchestrator",
                        receiver="orchestrator", content=f"advice_reused source_case={earlier.case_id}",
                        timestamp=datetime.now(UTC), latency_ms=0).model_dump(mode="json")]
    return replace(record, status="ready", advice=earlier.advice, source=earlier.source,
                   evidence_quality=earlier.evidence_quality, trace=trace,
                   case_record={**earlier.case_record, "id": record.case_id, "route_tools": record.route_tools,
                                "trace": trace})


def _remember(record: AdviceRecord) -> None:
    if len(_recent) >= REUSE_LIMIT:
        del _recent[next(iter(_recent))]  # oldest first
    _recent[_facts_key(record)] = (time.monotonic(), record)


def run_route_advice(case_id: str) -> None:
    # Imported here: the orchestrator imports journeys tools, so a module-level
    # import would be circular, and request handlers must not load agents.
    from app.agents.integrity.agent import IntegrityAgent
    from app.agents.orchestrator.graphs import build_route_graph
    from app.agents.route_risk.agent import RouteRiskAgent
    from app.shared.schemas.case_record import CorridorArea, RouteContext

    try:
        store = get_store()
        record = store.get_advice(case_id)
    except StoreUnavailable:
        logger.warning("route advice job skipped", extra={"job_name": "route_advice", "outcome": "store_unavailable"})
        return
    if record is None or record.status != "pending":
        return
    try:
        earlier = _remembered(record)
        if earlier is not None:
            store.put_advice(earlier)
            logger.info("route advice job finished", extra={"job_name": "route_advice", "outcome": "reused"})
            return
        context = RouteContext.model_validate(record.context) if record.context else None
        case = CaseRecord(id=case_id, country=record.country, region=record.region, route_tools=record.route_tools,
                          route_context=context,
                          route_corridor=[CorridorArea.model_validate(a) for a in record.corridor])
        result = build_route_graph(RouteRiskAgent.from_settings(), IntegrityAgent.from_settings()).invoke(
            {"case": case})["case"]
        approved = bool(result.integrity and result.integrity.passed and result.route_risk
                        and result.final_route_advice == result.route_risk.advice
                        # Only advice the model wrote is shown (see below).
                        and result.route_risk.by_model)
        # When the AI draft fails, the reasoning built straight from tool output
        # is shown instead, labelled as such (proposal 6.2).
        language = context.language if context else "en"
        # With nothing reported on any route, the draft itself says what that does not mean.
        reported = any(row.get("exposure_count") for row in record.route_tools)
        fallback = record.summary if language == "en" and record.summary and reported else result.final_route_advice
        advice, source = (result.final_route_advice, "route_risk_agent") if approved else (fallback, "template")
        quality = result.evidence_quality if result.evidence_quality in ("insufficient", "limited", "sufficient") \
            else None
        status = "ready" if advice else "unavailable"
        finished = replace(record, status=status, advice=advice, source=source, evidence_quality=quality,
                           trace=[entry.model_dump(mode="json") for entry in result.trace],
                           case_record=result.model_dump(mode="json"))
        store.put_advice(finished)
        if approved:
            _remember(finished)
        logger.info("route advice job finished", extra={"job_name": "route_advice", "outcome": source})
    except Exception:
        try:
            store.put_advice(replace(record, status="unavailable"))
        except StoreUnavailable:
            pass
        logger.warning("route advice job failed", extra={"job_name": "route_advice", "outcome": "failed"})
