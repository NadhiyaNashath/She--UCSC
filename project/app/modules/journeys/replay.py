"""Owner A: replay a recorded journey through one agent (proposal 5.2).

The route job stores the whole case record beside the advice. Replaying takes
that record, rewinds it to the point where the chosen agent ran, and runs only
that agent through the orchestrator's own boundary checks (``run_agent``).
Nothing is written back: a replay is for testing and evaluation.

    python -m app.modules.journeys.replay <case_id> route_risk
    python -m app.modules.journeys.replay <case_id> integrity_corridor
    python -m app.modules.journeys.replay <case_id> integrity_audit
"""

import argparse
import json
import sys
from typing import Literal

from app.agents.base import Agent
from app.agents.orchestrator.trace import run_agent
from app.modules.journeys.store import get_store
from app.shared.schemas.agent_message import AgentMessage
from app.shared.schemas.case_record import CaseRecord

Step = Literal["integrity_corridor", "route_risk", "integrity_audit"]
STEPS: tuple[Step, ...] = ("integrity_corridor", "route_risk", "integrity_audit")


class NotRecorded(LookupError):
    """No stored case record for this id (unknown, expired, or still pending)."""


def recorded_case(case_id: str) -> CaseRecord:
    record = get_store().get_advice(case_id)
    if record is None or not record.case_record:
        raise NotRecorded(case_id)
    return CaseRecord.model_validate(record.case_record)


def rewind(case: CaseRecord, step: Step) -> CaseRecord:
    """The case as that agent first saw it.

    Corridor assessment and the first draft both start before any agent output.
    Route Risk reads the corridor result from ``evidence_quality``, which the
    record keeps. The audit sees the final draft, with the trace cleared.
    """
    if step == "integrity_audit":
        if case.route_risk is None:
            raise NotRecorded(case.id)
        return case.model_copy(update={"integrity": None, "trace": []})
    update: dict[str, object] = {"integrity": None, "route_risk": None, "final_route_advice": None, "trace": []}
    if step == "integrity_corridor":
        update["evidence_quality"] = CaseRecord.model_fields["evidence_quality"].default
    return case.model_copy(update=update)


def replay(case: CaseRecord, step: Step, agent: Agent | None = None) -> AgentMessage:
    from app.agents.integrity.agent import IntegrityAgent
    from app.agents.route_risk.agent import RouteRiskAgent

    if agent is None:
        agent = RouteRiskAgent.from_settings() if step == "route_risk" else IntegrityAgent.from_settings()
    return run_agent(agent, rewind(case, step), "route_risk" if step == "route_risk" else "integrity")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay a recorded journey through one agent.")
    parser.add_argument("case_id")
    parser.add_argument("step", choices=STEPS)
    args = parser.parse_args(argv)
    try:
        message = replay(recorded_case(args.case_id), args.step)
    except NotRecorded:
        print("No recorded case for that id (unknown, expired or still pending).", file=sys.stderr)
        return 1
    print(json.dumps(message.model_dump(mode="json"), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
