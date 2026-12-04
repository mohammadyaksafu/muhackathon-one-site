"""Domain models (pure dataclasses, no framework)."""
from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Any, Optional


# ---- Telemetry / inputs -----------------------------------------------------

@dataclass(frozen=True)
class RequestObs:
    id: str
    timestamp: str
    route: str
    service: str
    outcome: str          # "success" | "error"
    attempt_number: int
    is_canary: bool
    mesh_rejected: bool
    latency_ms: int


@dataclass(frozen=True)
class ConfigRevision:
    id: str
    repository: str
    path: str
    object_kind: str
    object_name: str
    field: str
    previous_value: str
    current_value: str
    commit_sha: str
    author: str
    committed_at: str
    message: str
    is_emergency: bool


# ---- R1: indicator ----------------------------------------------------------

@dataclass(frozen=True)
class ExclusionResult:
    id: str
    removed: int                 # requests removed by this rule
    removed_errors: int          # of those, how many were errors


@dataclass(frozen=True)
class Indicator:
    service: str
    objective: float
    raw_total: int
    raw_errors: int
    raw_error_rate: float
    user_total: int              # after exclusions
    user_errors: int
    user_error_rate: float       # the honest, edge SLI
    burn_rate: float             # user_error_rate / (1 - objective)
    budget_consumed_fraction: float
    exclusions: list[ExclusionResult]
    # indicator recomputed WITHOUT each exclusion, so a reviewer can disagree
    without_exclusion: dict[str, float]
    page_threshold: float
    pages: bool
    window_note: str


# ---- R2: attribution --------------------------------------------------------

@dataclass(frozen=True)
class Evidence:
    kind: str                    # "metric" | "log" | "trace"
    ref: str                     # id of the series/log/span
    detail: str


@dataclass(frozen=True)
class Attribution:
    attributed: bool
    object_kind: Optional[str] = None
    object_name: Optional[str] = None
    field: Optional[str] = None
    previous_value: Optional[str] = None
    current_value: Optional[str] = None
    change_event: Optional[str] = None
    author: Optional[str] = None
    committed_at: Optional[str] = None
    mechanism: Optional[str] = None       # e.g. "upstream_cx_overflow"
    confidence: str = "unknown"            # "high" | "correlated" | "unknown"
    evidence: list[Evidence] = dc_field(default_factory=list)
    ruled_out: list[str] = dc_field(default_factory=list)
    decline_reason: Optional[str] = None
    missing_evidence: list[str] = dc_field(default_factory=list)


# ---- R3: blast radius & severity -------------------------------------------

@dataclass(frozen=True)
class BlastRadius:
    affected_services: list[str]
    affected_routes: list[str]
    user_visible_count: int
    user_visible_error_rate: float
    internal_error_rate: Optional[float]
    amplification_factor: Optional[float]
    amplification_counters: dict[str, int]
    severity: str                # SEV-1 | SEV-2 | SEV-3 | UNATTRIBUTED
    severity_reason: str


# ---- R4: remediation & safety ----------------------------------------------

@dataclass(frozen=True)
class GuardDecision:
    guard: str
    passed: bool
    reason: str


@dataclass(frozen=True)
class ProposedAction:
    action: str                  # ladder action id
    ladder_level: str
    idempotency_class: str       # idempotent | non-idempotent | irreversible
    reversible: bool
    target: Optional[str]
    rationale: str


@dataclass(frozen=True)
class Plan:
    actions: list[ProposedAction]
    requires_approval: bool
    auto_executable: bool
    guard_trail: list[GuardDecision]
    disposition: str             # "auto" | "await_approval" | "escalate" | "hold"
    disposition_reason: str
