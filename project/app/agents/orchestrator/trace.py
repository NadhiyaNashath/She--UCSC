"""Owner C: validate agent boundaries and append dispatch/result trace entries."""

from datetime import datetime, timezone
from time import perf_counter

from app.agents.base import Agent
from app.shared.schemas.agent_message import AgentMessage
from app.shared.schemas.case_record import CaseRecord
from app.shared.schemas.common import AgentName
from app.shared.schemas.trace_entry import TraceEntry


def run_agent(agent: Agent, case: CaseRecord, expected_sender: AgentName) -> AgentMessage:
    """Isolate the agent's input and reject mutation, forged sections, or scope."""
    if agent.name != expected_sender:
        raise ValueError("Agent does not own the expected section")
    isolated = CaseRecord.model_validate_json(case.model_dump_json())
    before = isolated.model_dump_json()
    started = perf_counter()
    message = agent.run(isolated)
    elapsed = (perf_counter() - started) * 1000
    if isolated.model_dump_json() != before:
        raise ValueError("Agents must propose messages without mutating CaseRecord")
    validated = AgentMessage.model_validate_json(message.model_dump_json())
    if validated.sender != expected_sender:
        raise ValueError("Agent forged another sender")
    _validate_scope(case, validated)
    return AgentMessage.model_validate({**validated.model_dump(), "latency_ms": elapsed})


def _validate_scope(case: CaseRecord, message: AgentMessage) -> None:
    """Prevent results from being attached to a different case or jurisdiction."""
    if (message.case_id, message.country, message.region) != (case.id, case.country, case.region):
        raise ValueError("Agent message case or geographic scope mismatch")


def apply_message(case: CaseRecord, message: AgentMessage) -> CaseRecord:
    """Return a fresh case, changing only sender-owned output plus trace.

    The orchestrator is the sole writer. Both dispatch and result are recorded;
    trace content contains only a fixed dispatch summary and the typed output.
    Parallel branches return messages and never overwrite a shared case.
    """
    message = AgentMessage.model_validate_json(message.model_dump_json())
    _validate_scope(case, message)
    timestamp = datetime.now(timezone.utc)
    entries = [TraceEntry(
        country=case.country, region=case.region, sender="orchestrator", receiver=message.sender,
        content="STUB: dispatch identity-free CaseRecord snapshot.",
        timestamp=timestamp, latency_ms=0,
    ), TraceEntry(
        country=case.country, region=case.region, sender=message.sender, receiver=message.receiver,
        content=message.content.model_dump_json(), timestamp=timestamp, latency_ms=message.latency_ms,
    )]
    data = case.model_dump()
    data[message.sender] = message.content.model_dump()
    data["trace"] = [entry.model_dump() for entry in [*case.trace, *entries]]
    return CaseRecord.model_validate(data)
