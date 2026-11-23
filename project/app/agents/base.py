"""Owner D: agent contract, offline LLM seam, and per-worker tool registry."""

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import ClassVar, Protocol

from app.shared.schemas.agent_message import AgentMessage, AgentOutput
from app.shared.schemas.case_record import CaseRecord
from app.shared.schemas.common import AgentName


class LLMClient(Protocol):
    """Future injectable client interface; stubs never make real model calls."""

    def complete(self, prompt: str) -> str:
        """Return text for a prompt without requiring a vendor-specific SDK."""
        ...


class StubLLMClient:
    """Offline implementation; does not inspect or echo prompt content."""

    def complete(self, prompt: str) -> str:
        return 'STUB: {"stub": true, "message": "No model call performed."}'


class ToolRegistry:
    """Explicitly injected plain-code tools, instantiated per worker invocation.

    No global registry or request state. Tool implementations remain owned by
    their module services, and agents must not use tools as agent substitutes.
    """

    def __init__(self) -> None:
        self._tools: dict[str, Callable[..., object]] = {}

    def register(self, name: str, tool: Callable[..., object]) -> None:
        """Fail on duplicate names rather than silently replacing a tool."""
        if not name.strip() or not callable(tool):
            raise ValueError("A non-blank name and callable tool are required")
        if name in self._tools:
            raise ValueError(f"Tool already registered: {name}")
        self._tools[name] = tool

    def get(self, name: str) -> Callable[..., object]:
        """Resolve a registered tool; unknown names raise KeyError."""
        return self._tools[name]

    def names(self) -> tuple[str, ...]:
        """Expose an immutable inventory without leaking mutable registry state."""
        return tuple(sorted(self._tools))


def create_tool_registry() -> ToolRegistry:
    """Assemble service-layer tools for background workflows only."""
    from app.modules.hotspots.service import cluster_hotspots
    from app.modules.journeys.service import score_route_exposure
    from app.modules.reports.service import coarsen, redact

    registry = ToolRegistry()
    for name, tool in (
        ("redact", redact), ("coarsen", coarsen),
        ("cluster_hotspots", cluster_hotspots), ("score_route_exposure", score_route_exposure),
    ):
        registry.register(name, tool)
    return registry


class Agent(ABC):
    """Background-worker-only contract; agents propose messages, never mutate cases."""

    name: ClassVar[AgentName]

    @abstractmethod
    def run(self, case_record: CaseRecord) -> AgentMessage:
        """Read required fields and propose output exclusively for the owned section."""
        raise NotImplementedError

    def _message(self, case_record: CaseRecord, output: AgentOutput) -> AgentMessage:
        """Construct a validated envelope; orchestrator applies and traces it later."""
        return AgentMessage(
            case_id=case_record.id, country=case_record.country, region=case_record.region,
            sender=self.name, content=output, latency_ms=0,
        )
