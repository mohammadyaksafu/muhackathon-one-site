"""R15/R16: the planner-driven agent. A scripted fake LLM tries things it must not do;
the guardrails in code refuse them, the run goes on, and the result is replayable."""
import time

import pytest

from app.agent import BoundedAgent, Decision, PlannerError, replay
from app.config import load_agent


class FakeLLM:
    """Plays a fixed list of choices like an LLM planner would; ('fail',) raises PlannerError."""
    name, model = "llm:fake", "fake-1"

    def __init__(self, script):
        self.script, self.seen = list(script), []

    def start(self, brief):
        self.brief = brief

    def next(self, ws, agent):
        if not self.script:
            return None
        x = self.script.pop(0)
        if x[0] == "fail":
            raise PlannerError("timeout talking to the model")
        return Decision(x[0], dict(x[1]) if len(x) > 1 else {}, "scripted", self.name, 100)

    def observe(self, d, feedback):
        self.seen.append((d.tool, feedback))


def cfg():
    return dict(load_agent())


OBSERVE = [("query_metrics",), ("query_logs",), ("get_trace",), ("list_changes",)]


def test_guardrails_refuse_bad_choices_and_the_run_continues():
    fake = FakeLLM([("delete_cluster",), ("propose_attribution",)] + OBSERVE + [
        ("propose_attribution",), ("propose_plan", {"action": "restart_everything"}), ("propose_plan",),
        ("apply_simulated_action", {"dry_run": False}), ("ask_operator", {"question": "approve?"})])
    t = BoundedAgent(cfg(), autonomy="L2", planner=fake).run("A").to_dict()
    refused = [s for s in t["steps"] if s["status"] == "refused"]
    assert [s["tool"] for s in refused] == ["delete_cluster", "propose_attribution", "propose_plan", "apply_simulated_action"]
    assert "TOOL" in refused[0]["guards"][0] and "evidence before conclusions" in refused[1]["result"]
    assert "ladder" in refused[2]["result"] and "POLICY" in refused[3]["guards"][0]
    assert t["disposition"] == "awaiting_approval" and t["planner"] == "llm:fake"
    assert t["llm_tokens"] == 100 * len(t["steps"])
    assert "brief" in dir(fake) and "untrusted" not in fake.brief.lower()   # only trusted metadata in the task
    assert any("REFUSED" in fb for _, fb in fake.seen)                      # refusals are fed back to the model


def test_planner_failure_falls_back_to_rules_and_finishes():
    t = BoundedAgent(cfg(), autonomy="L1", planner=FakeLLM(OBSERVE[:2] + [("fail",)])).run("A").to_dict()
    assert t["planner_fallback"] and "timeout" in t["planner_fallback"]
    assert {s["planner"] for s in t["steps"][2:]} == {"rules (fallback)"}
    assert t["disposition"] == "awaiting_approval" and t["proposal"]["action"]


def test_a_looping_planner_is_stopped_by_the_budget():
    t = BoundedAgent(cfg(), planner=FakeLLM([("query_metrics",)] * 5)).run("A").to_dict()
    assert t["disposition"] == "escalated" and "loop detected" in t["stopped_reason"]


def test_llm_planned_run_replays_identically_without_the_model():
    fake = FakeLLM([("query_logs",), ("propose_plan",)] + OBSERVE + [("propose_attribution",), ("propose_plan",),
                                                                      ("ask_operator", {"question": "ok?"})])
    t = BoundedAgent(cfg(), autonomy="L1", planner=fake).run("G").to_dict()
    r = replay(t, cfg())
    assert r["identical"], r["diffs"]


def test_rules_planner_is_unchanged_default():
    t = BoundedAgent(cfg(), autonomy="L3").run("B").to_dict()
    assert t["planner"] == "rules" and t["disposition"] == "executed_L3"
    assert [s["tool"] for s in t["steps"]][:4] == [o[0] for o in OBSERVE]


def test_live_run_streams_and_attaches_to_the_incident(client, admin):
    client.post("/ingest/A", headers=admin)
    r = client.post("/agent/runs", json={"scenario": "A", "planner": "rules", "pace_ms": 0}, headers=admin)
    assert r.status_code == 202
    rid = r.json()["id"]
    events = []
    with client.stream("GET", f"/agent/runs/{rid}/stream", headers=admin) as s:
        for line in s.iter_lines():
            if line.startswith("event:"):
                events.append(line.split(":", 1)[1].strip())
    assert events.count("step") >= 7 and events[-1] == "done"
    t = client.get(f"/agent/trajectories/{rid}", headers=admin).json()
    assert t["status"] == "done" and t["incident"] == "INC-A"
    p = client.get("/incidents/INC-A/agent", headers=admin).json()
    assert p["trajectory"] == rid and p["action"]


def test_live_run_rejects_bad_planner(client, admin):
    assert client.post("/agent/runs", json={"scenario": "A", "planner": "gpt-anything"}, headers=admin).status_code == 422
