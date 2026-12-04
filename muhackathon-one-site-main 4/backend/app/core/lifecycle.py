"""Section 9 - Incident lifecycle (State pattern).

Forward path is linear; the three return paths decide whether the platform can
retry a failed fix, ask a human, or hand over. RESOLVED is reachable only from
VERIFYING and only with a closure record. Invalid transitions are refused.
"""
from __future__ import annotations

# status -> allowed next statuses
TRANSITIONS: dict[str, set[str]] = {
    "DETECTED": {"ATTRIBUTING"},
    "ATTRIBUTING": {"ATTRIBUTED", "NEEDS_REVIEW"},
    "NEEDS_REVIEW": {"ATTRIBUTING", "ATTRIBUTED", "ESCALATED"},
    "ATTRIBUTED": {"PLANNING"},
    "PLANNING": {"AWAITING_APPROVAL", "EXECUTING", "ESCALATED"},
    "AWAITING_APPROVAL": {"EXECUTING", "NEEDS_REVIEW", "ESCALATED"},
    "EXECUTING": {"VERIFYING", "ESCALATED"},
    "VERIFYING": {"RESOLVED", "PLANNING", "ESCALATED"},
    "ESCALATED": {"PLANNING"},
    "RESOLVED": {"ATTRIBUTING"},  # reopen
}

TERMINAL = {"RESOLVED"}


class InvalidTransition(Exception):
    def __init__(self, current: str, target: str):
        super().__init__(f"invalid transition {current} -> {target}")
        self.current = current
        self.target = target


def can_transition(current: str, target: str) -> bool:
    return target in TRANSITIONS.get(current, set())


def check_transition(current: str, target: str) -> None:
    if not can_transition(current, target):
        raise InvalidTransition(current, target)


def check_closure(current: str, has_verification: bool) -> None:
    """RESOLVED requires a recorded verification (R5/R6, Section 9)."""
    if current != "VERIFYING":
        raise InvalidTransition(current, "RESOLVED")
    if not has_verification:
        raise ValueError("closure refused: a verification must be recorded first")
