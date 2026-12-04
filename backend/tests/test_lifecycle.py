"""Section 9: the incident state machine refuses invalid transitions."""
import pytest

from app.core.lifecycle import TRANSITIONS, InvalidTransition, can_transition, check_closure, check_transition


def test_happy_path_is_allowed():
    path = ["DETECTED", "ATTRIBUTING", "ATTRIBUTED", "PLANNING", "AWAITING_APPROVAL", "EXECUTING", "VERIFYING", "RESOLVED"]
    for a, b in zip(path, path[1:]):
        assert can_transition(a, b), (a, b)


@pytest.mark.parametrize("a,b", [("DETECTED", "RESOLVED"), ("AWAITING_APPROVAL", "RESOLVED"), ("EXECUTING", "RESOLVED"),
                                 ("RESOLVED", "EXECUTING"), ("ESCALATED", "EXECUTING")])
def test_invalid_transitions_are_refused(a, b):
    with pytest.raises(InvalidTransition):
        check_transition(a, b)


def test_resolved_only_from_verifying_with_verification():
    with pytest.raises(ValueError):
        check_closure("VERIFYING", has_verification=False)
    with pytest.raises(InvalidTransition):
        check_closure("EXECUTING", has_verification=True)
    check_closure("VERIFYING", has_verification=True)


def test_reopen_and_resume_paths_exist():
    assert "ATTRIBUTING" in TRANSITIONS["RESOLVED"]      # R15 reopen
    assert "PLANNING" in TRANSITIONS["ESCALATED"]        # R15 resume
    assert "PLANNING" in TRANSITIONS["VERIFYING"]        # R6 failed recovery re-plans
