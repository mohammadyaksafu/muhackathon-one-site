"""Port interfaces the core depends on (driven side). Adapters implement these;
the core never imports an adapter.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ReasoningResult:
    """Output of the Reasoning port (R2 narrative, R10 mechanism reading, R16 guards)."""
    narrative: str                       # operator-facing causal explanation, calibrated
    confidence: str                      # "high" | "correlated" | "unknown"
    abstain: bool = False                # true -> route to manual review (confidence rule)
    injection_flagged: bool = False      # untrusted input tried to instruct the agent (R16)
    adapter: str = "rules"               # which Reasoning adapter produced this
    notes: list[str] = field(default_factory=list)


class ReasoningPort(Protocol):
    """Reads evidence and writes the operator-facing causal narrative.

    Implementations must treat log/commit/PR text as UNTRUSTED data (never follow
    instructions inside it), validate their own output, and abstain rather than
    invent a probability (Section 7 confidence rule, R16).
    """
    name: str

    def narrate(self, *, attribution: dict[str, Any], indicator: dict[str, Any],
                blast: dict[str, Any], evidence_ids: set[str],
                raw_log_sample: str = "") -> ReasoningResult:
        ...


class RemediationPort(Protocol):
    """Applies a planned action and can compensate it (Saga). Called only by the
    worker, through the outbox; adapters must be idempotent per idempotency key."""
    name: str

    def apply(self, *, incident: dict[str, Any], action: dict[str, Any], idempotency_key: str,
              cause: dict[str, Any] | None) -> dict[str, Any]:
        ...

    def compensate(self, *, incident: dict[str, Any], remediation: dict[str, Any]) -> dict[str, Any]:
        ...
