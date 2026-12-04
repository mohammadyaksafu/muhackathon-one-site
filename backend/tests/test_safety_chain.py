"""R4: one test per guard of the safety chain (pure domain core, no I/O)."""
from datetime import datetime, timedelta, timezone

import pytest

from app.core.models import Attribution, ProposedAction
from app.core.remediation import run_safety_chain

NOW = datetime(2026, 12, 3, 2, 0, tzinfo=timezone(timedelta(hours=6)))
SAFE = ProposedAction("roll_back", "L2", "idempotent", True, "DestinationRule/ledger-service", "undo the change")


def attr(minutes_ago=120):
    return Attribution(attributed=True, object_kind="DestinationRule", object_name="ledger-service",
                       field="trafficPolicy.connectionPool.tcp.maxConnections", change_event="a41f9c2",
                       committed_at=(NOW - timedelta(minutes=minutes_ago)).isoformat(), confidence="high")


def chain(**kw):
    args = dict(action=SAFE, attribution=attr(), decision_time=NOW, controllers=[], cause_author="farhana@x",
                cause_path="destinationrules/ledger-service.yaml", autonomy_for_action="L3")
    args.update(kw)
    return run_safety_chain(**args)


def failed(plan):
    return [g.guard for g in plan.guard_trail if not g.passed]


def test_all_guards_pass_auto_executes():
    p = chain()
    assert p.disposition == "auto" and p.auto_executable and not failed(p)
    assert [g.guard for g in p.guard_trail] == ["kill_switch", "human_recency", "emergency", "self_heal_ownership",
                                               "idempotency", "reversibility", "autonomy_level"]


def test_kill_switch_holds_everything():
    p = chain(kill_switch=True)
    assert p.disposition == "hold" and failed(p)[0] == "kill_switch"


@pytest.mark.parametrize("minutes,held", [(29, True), (31, False)])
def test_human_recency_30_minute_hold(minutes, held):
    p = chain(attribution=attr(minutes))
    assert ("human_recency" in failed(p)) is held
    assert (p.disposition == "await_approval") is held


def test_bot_change_is_not_a_recent_human_change():
    assert "human_recency" not in failed(chain(attribution=attr(5), cause_author="ci-bot@kolapata.example"))


def test_emergency_change_needs_approval():
    p = chain(cause_message="EMERGENCY-1234 hotfix ledger pool")
    assert "emergency" in failed(p) and p.requires_approval


def test_self_heal_controller_escalates():
    ctl = [{"name": "argocd", "self_heal": True, "path": "destinationrules/", "revert_within_seconds": 180}]
    p = chain(controllers=ctl)
    assert p.disposition == "escalate" and "self_heal_ownership" in failed(p)


def test_non_idempotent_action_needs_approval():
    act = ProposedAction("restart", "L2", "non-idempotent", True, "x", "")
    assert "idempotency" in failed(chain(action=act))


def test_irreversible_action_never_auto_executes():
    act = ProposedAction("delete", "L2", "idempotent", False, "x", "")
    p = chain(action=act)
    assert "reversibility" in failed(p) and not p.auto_executable


@pytest.mark.parametrize("level", ["L0", "L1"])
def test_low_autonomy_proposes_only(level):
    p = chain(autonomy_for_action=level)
    assert "autonomy_level" in failed(p) and p.requires_approval


def test_first_refusal_decides_the_disposition():
    ctl = [{"name": "argocd", "self_heal": True, "path": "destinationrules/"}]
    p = chain(kill_switch=True, controllers=ctl)
    assert p.disposition == "hold"
