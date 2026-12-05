from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol
import uuid


@dataclass(frozen=True)
class AgentMetadata:
    """Framework-neutral identity/configuration for the system under test."""

    agent_id: str
    name: str
    framework: str
    model: str
    version: str
    available_tools: tuple[str, ...] = ()
    configuration: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]
    result: Any = None
    success: bool = True
    status: str = "succeeded"
    error: str | None = None
    started_at: str | None = None
    duration_ms: float | None = None
    step_id: str = field(default_factory=lambda: str(uuid.uuid4()))


@dataclass
class AgentResult:
    answer: str
    final_state: dict[str, Any]
    tool_calls: list[ToolCall] = field(default_factory=list)
    token_usage: int | None = None
    # None means "every expected state key is observable by this adapter", which is the
    # contract of the deterministic fixture. A real adapter narrows it to what it can
    # actually read, so unobserved keys are reported instead of scored as failures.
    observable_state_keys: set[str] | None = None
    # False means tool names are attributable but arguments are not (node-level traces).
    arguments_observable: bool | None = None
    execution_status: str = "completed"
    error: str | None = None
    latency_ms: float | None = None
    trace_id: str | None = None
    execution_steps: list[dict[str, Any]] = field(default_factory=list)
    token_usage_detail: dict[str, int] | None = None
    metadata: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        # A failed tool is still a completed Agent run unless the adapter reports otherwise.
        if self.execution_status == "completed" and self.error:
            self.execution_status = "failed"


@dataclass(frozen=True)
class AgentContext:
    """Safe, framework-neutral run context; domain payloads stay opaque to the platform."""

    run_id: str
    case_id: str
    task_family: str
    data: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class GeneralAgentAdapter(Protocol):
    """New adapter boundary. Framework-specific states must be normalized by adapters."""

    metadata: AgentMetadata

    def run(self, task: str, context: dict[str, Any]) -> AgentResult: ...


class AgentAdapter(Protocol):
    """Legacy adapter protocol retained for existing Enterprise Support integrations."""
    name: str
    version: str

    def run(self, turns: list[str], case: Any) -> AgentResult: ...
