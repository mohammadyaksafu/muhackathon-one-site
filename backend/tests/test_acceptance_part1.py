"""Part I acceptance (R1-R3) against the organiser's expected answers in tests_ref/acceptance."""
import json

import pytest

from tests.conftest import FIXTURES

CASES = json.loads((FIXTURES / "cases-part1.json").read_text(encoding="utf-8"))["cases"]


@pytest.fixture(scope="module")
def incidents(client, admin):
    client.delete("/slo/objective", headers=admin)
    client.post("/reset", headers=admin)
    return {c["id"]: client.post(f"/ingest/{c['id']}", headers=admin).json() for c in CASES}


@pytest.mark.parametrize("case", [c for c in CASES if c.get("user_visible")], ids=lambda c: c["id"])
def test_user_visible_indicator(incidents, case):
    ind, exp = incidents[case["id"]]["indicator"], case["user_visible"]
    assert ind["user_total"] == exp["total"]
    assert abs(ind["user_errors"] - exp["errors"]) <= 1
    assert round(ind["user_error_rate"], 3) == round(exp["error_rate"], 3)
    assert abs(ind["burn_rate"] - exp["burn_rate"]) <= max(0.05 * exp["burn_rate"], 0.05)


@pytest.mark.parametrize("case", [c for c in CASES if c.get("excluded")], ids=lambda c: c["id"])
def test_every_exclusion_reports_what_it_removed(incidents, case):
    removed = {e["id"]: e["removed"] for e in incidents[case["id"]]["indicator"]["exclusions"]}
    for rule, n in case["excluded"].items():
        assert removed.get(rule) == n, (rule, removed)


@pytest.mark.parametrize("case", [c for c in CASES if c.get("attribution")], ids=lambda c: c["id"])
def test_attribution_names_object_field_values_and_change(incidents, case):
    a, exp = incidents[case["id"]]["attribution"], case["attribution"]
    assert a["attributed"]
    assert f"{a['object_kind']}/{a['object_name']}" == exp["object"]
    assert a["field"] == exp["field"]
    assert (a["previous_value"], a["current_value"]) == (exp["previous_value"], exp["current_value"])
    assert a["change_event"] == exp["change_event"]


def test_every_cause_claim_links_concrete_evidence(incidents):
    for iid, inc in incidents.items():
        a = inc["attribution"]
        if a.get("attributed"):
            kinds = {e["kind"] for e in a["evidence"]}
            assert len(kinds) >= 2 and all(e["ref"] for e in a["evidence"]), (iid, kinds)


def test_f_recent_human_change_is_proposed_not_executed(incidents):
    f = incidents["F"]
    assert f["status"] == "AWAITING_APPROVAL"
    assert any(g["guard"] in ("human_recency", "emergency") and not g["passed"] for g in f["plan"]["guard_trail"])


def test_g_self_heal_controller_escalates(incidents):
    g = incidents["G"]
    assert g["status"] == "ESCALATED"
    assert any(x["guard"] == "self_heal_ownership" and not x["passed"] for x in g["plan"]["guard_trail"])


@pytest.mark.parametrize("sid", ["D", "E", "H"])
def test_declines_instead_of_guessing(incidents, sid):
    assert not incidents[sid]["attribution"]["attributed"]


def test_severity(incidents):
    assert incidents["A"]["severity"] == "SEV-1"
    assert incidents["E"]["severity"] == "SEV-2"
