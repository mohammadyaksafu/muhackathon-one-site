"""API behaviour: auth and roles, the full R5/R6 chain with idempotency, history, R1 live
objective, R15 human controls, 14C, data-source endpoints and the API docs."""
import pytest


def test_health_needs_no_auth(client):
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").json()["status"] == "ready"


def test_protected_endpoints_need_a_token(client):
    assert client.get("/incidents").status_code == 401


def test_bad_password_is_refused(client):
    assert client.post("/auth/login", json={"username": "admin", "password": "nope"}).status_code == 401


def test_viewer_is_read_only(fresh, viewer):
    assert fresh.get("/incidents", headers=viewer).status_code == 200
    assert fresh.post("/ingest/A", headers=viewer).status_code == 403


def test_full_chain_is_idempotent_and_audited(fresh, admin, sre):
    c = fresh
    assert c.post("/ingest/A", headers=admin).json()["status"] == "AWAITING_APPROVAL"
    assert c.post("/incidents/INC-A/approvals", json={"decision": "approve"}, headers=sre).json()["status"] == "EXECUTING"
    first = c.post("/incidents/INC-A/actions", json={"idempotency_key": "t-1"}, headers=sre)
    again = c.post("/incidents/INC-A/actions", json={"idempotency_key": "t-1"}, headers=sre)
    assert first.status_code in (200, 202) and again.status_code == 200
    assert c.post("/incidents/INC-A/verification", headers=sre).json()["status"] == "VERIFYING"
    assert c.post("/incidents/INC-A/closure", json={}, headers=sre).json()["status"] == "RESOLVED"
    events = [h["event_type"] for h in c.get("/history/INC-A", headers=admin).json()]
    for e in ("incident_detected", "indicator_computed", "cause_attributed", "approval_requested"):
        assert e in events, e
    applied = [h for h in c.get("/history/INC-A", headers=admin).json() if h["event_type"] in ("action_executed", "action_applied")]
    assert len(applied) <= 1, "the same idempotency key must not apply twice"


def test_cannot_close_without_verification(fresh, admin, sre):
    fresh.post("/ingest/A", headers=admin)
    r = fresh.post("/incidents/INC-A/closure", json={}, headers=sre)
    assert r.status_code == 409


def test_live_objective_recomputes_without_reingest(fresh, admin):
    before = fresh.post("/ingest/B", headers=admin).json()["indicator"]["burn_rate"]
    r = fresh.put("/slo/objective", json={"objective": 0.99}, headers=admin)
    assert r.status_code == 200
    after = fresh.get("/incidents/INC-B", headers=admin).json()["indicator"]
    assert after["objective"] == 0.99 and abs(after["burn_rate"] - before / 10) < 0.01
    assert fresh.put("/slo/objective", json={"objective": 1.5}, headers=admin).status_code in (400, 409, 422)
    fresh.delete("/slo/objective", headers=admin)


def test_take_over_and_resume(fresh, admin):
    fresh.post("/ingest/F", headers=admin)
    t = fresh.post("/incidents/INC-F/takeover", json={"reason": "mine"}, headers=admin).json()
    assert t["status"] == "ESCALATED" and t["autonomy_override"] == "L0" and t["owner"]["by"] == "admin"
    r = fresh.post("/incidents/INC-F/resume", json={"note": "back"}, headers=admin).json()
    assert r["status"] == "AWAITING_APPROVAL" and "take-over" in r["resumed"][-1]["escalation_reason"]


def test_failed_remediation_escalates_after_two_attempts(fresh, admin, sre):
    c = fresh
    c.post("/ingest/A", headers=admin)
    c.post("/incidents/INC-A/fault", json={"fault": "no_recovery"}, headers=admin)
    status = None
    for n in range(2):
        c.post("/incidents/INC-A/approvals", json={"decision": "approve"}, headers=sre)
        c.post("/incidents/INC-A/actions", json={"idempotency_key": f"fail-{n}"}, headers=sre)
        status = c.post("/incidents/INC-A/verification", headers=sre).json()
    assert status["status"] == "ESCALATED" and status["escalations"][-1]["evidence_bundle"]


def test_fail_closed_when_audit_trail_is_down(fresh, admin, sre):
    c = fresh
    c.post("/ingest/A", headers=admin)
    c.post("/incidents/INC-A/approvals", json={"decision": "approve"}, headers=sre)
    c.put("/admin/audit-drill", json={"down": True}, headers=admin)
    try:
        assert c.post("/incidents/INC-A/actions", json={"idempotency_key": "fc"}, headers=sre).status_code == 409
        assert c.get("/incidents/INC-A", headers=admin).status_code == 200      # analysis stays readable
    finally:
        c.put("/admin/audit-drill", json={"down": False}, headers=admin)


def test_query_paths_fail_over_to_backup(client, admin):
    paths = client.get("/telemetry/paths", headers=admin).json()["paths"]
    assert {p["signal"] for p in paths} == {"metrics", "logs", "traces"}
    assert all(p["used"] == "backup" for p in paths)        # nothing listens on the primary in tests


def test_agent_kill_switch_and_budgets(client, admin):
    cfg = client.get("/agent/config", headers=admin).json()
    for k in ("max_agent_steps", "max_tool_calls", "max_tokens", "max_actions_per_hour"):
        assert k in cfg["budgets"]
    run = client.post("/agent/run/R", headers=admin).json()
    assert "loop" in run["stopped_reason"].lower() or "identical" in run["stopped_reason"].lower()


def test_prompt_injection_is_flagged(client, admin):
    assert client.post("/agent/run/Q", headers=admin).json()["injection_flagged"] is True


@pytest.mark.parametrize("sid", list("IJKLMNOPQ"))
def test_change_history_has_four_sources(client, admin, sid):
    d = client.get(f"/changes/{sid}", headers=admin).json()
    assert set(d["counts"]) == {"git", "gitops", "k8s_audit", "feature_flag"}
    ats = [e["at"] for e in d["events"]]
    assert ats == sorted(ats)
    assert all(e["who"]["kind"] for e in d["events"])


def test_change_history_ranks_the_mechanism_not_the_newest(client, admin):
    d = client.get("/changes/I", headers=admin).json()
    assert d["attribution"]["top_candidate"]["ref"] == "d41c9e0"
    newest = d["events"][-1]
    assert newest["ref"] == "d41c9e0" or newest["attribution_rank"] != 1


def test_otel_view(client, admin):
    d = client.get("/otel/I", headers=admin).json()
    assert d["counts"]["spans"] == 44 and d["counts"]["error_spans"] > 0
    assert d["sample_spans"][0]["error"]


def test_git_history_is_a_real_repo_after_the_saga(client, admin):
    assert client.post("/remediate-saga/I/run", headers=admin).status_code == 200
    g = client.get("/git/history/I", headers=admin).json()
    subjects = [c["subject"] for c in g["commits"]]
    assert any("field-level undo of d41c9e0" in s for s in subjects)
    assert any(c["merge"] for c in g["commits"]) and "main" in g["branches"]


def test_unknown_scenario_is_404(client, admin):
    assert client.get("/changes/Z", headers=admin).status_code == 404


def test_openapi_every_write_has_an_example(client):
    spec = client.get("/openapi.json").json()
    missing = []
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            if method in ("post", "put") and "requestBody" in op:
                content = op["requestBody"].get("content", {})
                if not any(v.get("examples") or v.get("example") or (v.get("schema") or {}).get("example")
                           or "x-www-form-urlencoded" in k or "multipart" in k for k, v in content.items()):
                    missing.append(f"{method.upper()} {path}")
    assert not missing, missing


def test_docs_pages_are_served(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
