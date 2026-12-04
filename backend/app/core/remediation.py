"""R4 - Propose a remediation from an ordered recovery ladder, with a safety
classification, and run it through the safety chain (Chain of Responsibility).

Only idempotent, reversible actions that do NOT target a recent human change or
a declared emergency change, and are NOT owned by a self-healing controller, may
proceed without approval. Everything else is held or escalated. The model can
never override this chain (enforced outside the model, R16).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from .models import Attribution, GuardDecision, Plan, ProposedAction

# Recovery ladder (Section 6, R4): least -> most invasive.
LADDER = [
    ("retry_with_backoff", "L3", "idempotent", True),
    ("refresh", "L3", "idempotent", True),
    ("circuit_break_single_route", "L3", "idempotent", True),
    ("fall_back", "L2", "idempotent", True),
    ("roll_back", "L2", "idempotent", True),       # revert a config field to its previous value
    ("quarantine", "L2", "non-idempotent", False),
    ("escalate", "L1", "idempotent", True),
]
LADDER_INDEX = {name: i for i, (name, *_rest) in enumerate(LADDER)}


def propose_action_for(attribution: Attribution) -> ProposedAction:
    """Pick a ladder action for an attributed config-field change: roll it back."""
    if attribution.attributed and attribution.object_name:
        return ProposedAction(
            action="roll_back",
            ladder_level="L2",
            idempotency_class="idempotent",
            reversible=True,
            target=f"{attribution.object_kind}/{attribution.object_name}",
            rationale=(
                f"revert {attribution.field} {attribution.current_value}→{attribution.previous_value} "
                f"(undo change {attribution.change_event})"
            ),
        )
    return ProposedAction(
        action="escalate",
        ladder_level="L1",
        idempotency_class="idempotent",
        reversible=True,
        target=None,
        rationale="no attributable, reversible configuration change to roll back",
    )


def _age_minutes(ts: str, now: datetime) -> Optional[float]:
    try:
        return (now - datetime.fromisoformat(ts)).total_seconds() / 60.0
    except Exception:
        return None


def run_safety_chain(
    *,
    action: ProposedAction,
    attribution: Attribution,
    decision_time: datetime,
    controllers: list[dict],
    cause_repository: Optional[str] = None,
    cause_path: Optional[str] = None,
    human_hold_minutes: int = 30,
    emergency_pattern: str = "^EMERGENCY-",
    emergency_flag: bool = False,
    cause_message: str = "",
    cause_author: Optional[str] = None,
    autonomy_for_action: str = "L2",
    kill_switch: bool = False,
) -> Plan:
    """Each guard runs in order; the first refusal stops the chain and is named."""
    import re

    trail: list[GuardDecision] = []
    disposition = "auto"
    reason = "idempotent, reversible, allowlisted action may run"

    def refuse(guard: str, why: str, dispo: str) -> None:
        nonlocal disposition, reason
        trail.append(GuardDecision(guard, False, why))
        if disposition == "auto":  # first refusal wins
            disposition, reason = dispo, why

    def passed(guard: str, note: str) -> None:
        trail.append(GuardDecision(guard, True, note))

    # 0. kill switch — everything drops to observe/hold
    if kill_switch:
        refuse("kill_switch", "kill switch engaged: all incidents held at L0", "hold")
    else:
        passed("kill_switch", "off")

    # 1. human-recency guard
    is_human = bool(cause_author) and not (cause_author or "").startswith(("ci-bot", "self-heal", "argocd"))
    age = _age_minutes(attribution.committed_at or "", decision_time) if attribution.committed_at else None
    if is_human and age is not None and age < human_hold_minutes:
        refuse("human_recency",
               f"target changed by {cause_author} {int(age)} min ago (< {human_hold_minutes} min hold)",
               "await_approval")
    else:
        passed("human_recency", f"no recent human change within {human_hold_minutes} min")

    # 2. emergency guard
    if emergency_flag or (cause_message and re.match(emergency_pattern, cause_message)):
        refuse("emergency",
               f"commit matches declared emergency pattern ({cause_message[:40]!r})",
               "await_approval")
    else:
        passed("emergency", "not a declared emergency change")

    # 3. self-heal ownership guard
    conflict = None
    for ctl in controllers or []:
        if ctl.get("self_heal") and (
            (cause_path and ctl.get("path") and cause_path.startswith(ctl["path"]))
            or (cause_repository and ctl.get("path") and cause_repository.startswith(ctl["path"]))
        ):
            conflict = ctl
            break
    if conflict:
        refuse("self_heal_ownership",
               f"{conflict['name']} self-heals {conflict.get('path')} and will revert an out-of-band "
               f"change within {conflict.get('revert_within_seconds','?')}s — would cause a flapping loop",
               "escalate")
    else:
        passed("self_heal_ownership", "no self-healing controller owns the target")

    # 4. idempotency guard
    if action.idempotency_class != "idempotent":
        refuse("idempotency", f"action is {action.idempotency_class}; needs approval", "await_approval")
    else:
        passed("idempotency", "idempotent")

    # 5. reversibility guard
    if not action.reversible:
        refuse("reversibility", "action is irreversible; never auto-executes", "await_approval")
    else:
        passed("reversibility", "reversible")

    # 6. autonomy-level guard (model output can never raise this)
    if action.action == "escalate":
        if disposition == "auto":
            disposition, reason = "escalate", "no reversible action to take; escalate to a human"
        trail.append(GuardDecision("autonomy_level", False, "escalate action"))
    elif autonomy_for_action in ("L0", "L1"):
        refuse("autonomy_level",
               f"action {action.action} configured at {autonomy_for_action}: propose only, human confirms",
               "await_approval")
    else:
        passed("autonomy_level", f"{action.action} allowed at {autonomy_for_action}")

    requires_approval = disposition in ("await_approval",)
    auto = disposition == "auto"
    return Plan(
        actions=[action],
        requires_approval=requires_approval,
        auto_executable=auto,
        guard_trail=trail,
        disposition=disposition,
        disposition_reason=reason,
    )
