"""R15/R16 bounded agent endpoints and the live mesh lab status."""
from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Body, Depends

from app.agent import BoundedAgent
from app.auth import can
from app.config import exclusion_cfg, load_agent, page_threshold, service_objective
from app.service import NotFound
from app.api import openapi_docs as D
from app.api.openapi_docs import AgentScenario, IncidentId, PaceQ, PlannerQ, TrajectoryId
from app.api.deps import SCENARIOS, _error, require, svc

router = APIRouter()


# ---- R15/R16: bounded agent ----
def _agent_cfg() -> dict:
    cfg = dict(load_agent())
    slo = svc.slo
    cfg["_slo"] = {
        "objective": service_objective(slo),
        "exclusions": exclusion_cfg(slo),
        "page_threshold": page_threshold(slo),
        "human_change_hold_minutes": slo.get("safety", {}).get("human_change_hold_minutes", 30),
    }
    return cfg


def _autonomy_level() -> str:
    lvl = (svc.store.get_kv("agent_autonomy") or {}).get("level")
    return lvl or (load_agent().get("autonomy", {}) or {}).get("default", "L1")


@router.get("/agent/config")
def agent_config(user: dict = Depends(require("read"))):
    cfg = load_agent()
    return {
        "autonomy": {**cfg.get("autonomy", {}), "level": _autonomy_level(),
                     "set_by": (svc.store.get_kv("agent_autonomy") or {}).get("by")},
        "budgets": cfg.get("budgets", {}),
        "tools": cfg.get("tools", {}),
        "kill_switch": bool((svc.store.get_kv("agent_kill") or {}).get("on")),
    }


@router.post("/agent/kill")
def agent_kill(body: dict[str, Any] = Body(default={}, openapi_examples=D.KILL), user: dict = Depends(require("execute"))):
    on = bool(body.get("on", True))
    svc.store.set_kv("agent_kill", {"on": on, "by": user.get("sub")})
    return {"kill_switch": on}


AGENT_SCENARIOS = SCENARIOS + ["Q", "R"]  # Q: prompt injection, R: faulty model (R16 demos)


@router.get("/agent/scenarios")
def agent_scenarios(user: dict = Depends(require("read"))):
    return AGENT_SCENARIOS


@router.put("/agent/autonomy")
def agent_autonomy(body: dict[str, Any] = Body(default={}, openapi_examples=D.AUTONOMY), user: dict = Depends(require("approve"))):
    """The operator changes the agent's autonomy level (the model never can)."""
    from app.agent import LEVELS
    lvl = str(body.get("level", ""))
    if lvl not in LEVELS:
        return _error("INVALID", 422, "level must be L0-L3", f"got {lvl!r}")
    before = _autonomy_level()
    svc.store.set_kv("agent_autonomy", {"level": lvl, "by": user.get("sub")})
    svc.store.add_event("platform", "autonomy_changed", actor=user.get("sub"), note=f"agent autonomy {before} -> {lvl}")
    return {"level": lvl, "before": before}


def _agent_scenario_ok(scenario: str) -> bool:
    """A-H, Q, R, or a live-lab scenario LAB-n that the detector built from real data."""
    if scenario in AGENT_SCENARIOS:
        return True
    from app.adapters.fixtures import LAB_DIR
    return scenario.startswith("LAB-") and scenario[4:].isdigit() and (LAB_DIR / f"scenario-{scenario}.compact.json").exists()


# ---- live mesh lab (docker-compose.lab.yml) ----
@router.get("/lab/status")
def lab_status(user: dict = Depends(require("read"))):
    """The live lab: Envoy 5xx rate and traffic (last 15 min), GitOps sync state, the config repo,
    and the open lab incident. `running: false` when the lab containers are not up."""
    from app import lab
    return lab.status(svc)


@router.post("/lab/pool")
def lab_pool(body: dict[str, Any] = Body(default={}, openapi_examples={
    "human": {"summary": "break it as you (20): waits for your approval", "value": {"value": 20, "bot": False}},
    "bot": {"summary": "break it as ci-bot-chaos (10): at L3 the agent fixes it alone", "value": {"value": 10, "bot": True}},
    "restore": {"summary": "restore 200 by hand", "value": {"value": 200, "bot": False}}}),
             user: dict = Depends(require("execute"))):
    """Change `maxConnections` in the lab repo from the console (a real commit to main, as
    scripts/break.sh does). `bot: true` commits as ci-bot-chaos. Values: 10, 20, 30, 50, 100, 200."""
    from app import lab
    from app.adapters.remediation.github_lab import GitHubError
    try:
        value = int(body.get("value"))
    except (TypeError, ValueError):
        return _error("INVALID", 422, "value is required", f"one of {lab.POOL_VALUES}")
    try:
        r = lab.change_pool(value, bool(body.get("bot")), user.get("sub", "operator"))
    except ValueError as e:
        return _error("INVALID", 422, str(e), "")
    except GitHubError as e:
        return _error("GITHUB", 502, "the lab repo could not be changed", str(e))
    svc._event("platform", "lab_pool_changed", actor=user.get("sub", "operator"),
               note=f"maxConnections -> {value} ({'bot' if body.get('bot') else 'human'}) {str(r.get('sha') or '')[:7]}")
    return r


def _agent_actions_last_hour() -> int:
    """R16 BUDGET: executed agent actions in the last hour, platform-wide (shared store)."""
    cutoff = time.time() - 3600
    return sum(1 for t in (svc.store.get_kv("agent_actions") or {}).get("at", []) if t >= cutoff)


def _record_agent_action(key: str) -> None:
    cutoff = time.time() - 3600
    st = svc.store.get_kv("agent_actions") or {}
    svc.store.set_kv("agent_actions", {"at": [t for t in st.get("at", []) if t >= cutoff] + [time.time()]})
    svc.store.add_event("platform", "agent_action_executed", actor="agent", note=f"L3 action {key}")


def _killed() -> bool:
    return bool((svc.store.get_kv("agent_kill") or {}).get("on"))


def _new_agent(scenario: str, user: dict, planner: Any = None, pace: float = 0.0, on_progress=None) -> BoundedAgent:
    lvl = _autonomy_level()
    if lvl == "L3" and not can(user.get("role", ""), "execute"):
        lvl = "L2"  # a read-only user can watch the agent, never let it act
    owned = (svc.get(f"INC-{scenario}") or {}).get("autonomy_override") == "L0"   # a human took this incident over
    return BoundedAgent(_agent_cfg(), kill_switch=_killed() or owned, autonomy=lvl,
                        kill_check=_killed,  # checked before EVERY tool call: stops a running agent
                        on_step=(lambda _st: time.sleep(pace)) if pace else None,
                        actions_last_hour=_agent_actions_last_hour, on_action=_record_agent_action,
                        planner=planner, on_progress=on_progress)


def _attach_to_incident(traj: dict[str, Any]) -> None:
    """The agent never writes incident state: its finished proposal is recorded next to the
    incident (history event + note) and a human acts on it through the normal approval path."""
    iid = f"INC-{traj.get('scenario')}"
    inc = svc.get(iid)
    if not inc or traj.get("status") != "done":
        return
    p = traj.get("proposal") or {}
    note = {"trajectory": traj.get("id"), "planner": traj.get("planner"), "model": traj.get("model"),
            "disposition": traj.get("disposition"), "action": p.get("action"), "severity": p.get("severity"),
            "reason": traj.get("stopped_reason"), "steps": len(traj.get("steps") or []),
            "refused": sum(1 for s in traj.get("steps") or [] if s.get("status") == "refused"),
            "incident_status": inc.get("status"), "at": traj.get("finished_at")}
    svc.store.set_kv(f"agent_proposal:{iid}", note)
    svc.store.add_event(iid, "agent_proposal", actor="agent",
                        note=f"{traj.get('id')} ({traj.get('planner')}): {p.get('action') or 'no action'} -> {traj.get('disposition')}")
    traj["incident"] = iid


@router.post("/agent/run/{scenario}")
def agent_run(scenario: AgentScenario, pace_ms: PaceQ = 0, planner: PlannerQ = "rules",
              user: dict = Depends(require("read"))):
    """Run the agent and wait for the whole trajectory. `planner=llm` lets the model choose the tools."""
    if not _agent_scenario_ok(scenario):
        raise NotFound("scenario", scenario)
    from app.adapters.planner import make_planner
    pl, note = make_planner(planner)
    agent = _new_agent(scenario, user, pl, max(0, min(int(pace_ms), 1500)) / 1000)
    traj = agent.run(scenario).to_dict()
    if note and not traj.get("planner_fallback") and planner != "rules":
        traj["planner_fallback"] = note
    _attach_to_incident(traj)
    svc.store.put_trajectory(traj["id"], traj)
    return traj


@router.post("/agent/runs", status_code=202)
def agent_run_live(body: dict[str, Any] = Body(default={}, openapi_examples=D.LIVE_RUN),
                   user: dict = Depends(require("read"))):
    """Start a LIVE run in the background and return its id at once. Follow it step by step with
    GET /agent/runs/{id}/stream (Server-Sent Events) or by polling GET /agent/trajectories/{id}.
    Every step is written to the shared store as it happens, so either API instance can stream it."""
    import secrets
    import threading
    scenario = str(body.get("scenario", "A")).upper()
    if not _agent_scenario_ok(scenario):
        raise NotFound("scenario", scenario)
    choice = str(body.get("planner", "auto")).lower()
    if choice not in ("auto", "llm", "rules"):
        return _error("INVALID", 422, "planner must be auto, llm or rules", f"got {choice!r}")
    pace = max(0, min(int(body.get("pace_ms", 600) or 0), 2500)) / 1000
    from app.adapters.planner import make_planner
    pl, note = make_planner(choice)
    tid = f"TRJ-{scenario}-{secrets.token_hex(4)}"

    def save(t) -> None:
        d = t.to_dict()
        d["updated"] = time.time()
        if note and not d.get("planner_fallback"):
            d["planner_fallback"] = note
        d["started_by"] = user.get("sub")
        if d.get("status") == "done":
            _attach_to_incident(d)
        svc.store.put_trajectory(tid, d)

    agent = _new_agent(scenario, user, pl, pace, on_progress=save)

    def work() -> None:
        try:
            agent.run(scenario, tid=tid)
        except Exception as e:   # never leave a run "running" forever
            t = svc.store.get_trajectory(tid) or {"id": tid, "scenario": scenario, "steps": []}
            t.update(status="done", disposition="escalated", stopped_reason=f"agent crashed: {e}")
            svc.store.put_trajectory(tid, t)

    threading.Thread(target=work, name=f"agent-{tid}", daemon=True).start()
    return {"id": tid, "status": "running", "scenario": scenario,
            "planner": getattr(pl, "name", "rules"), "model": getattr(pl, "model", None), "note": note,
            "stream": f"/agent/runs/{tid}/stream"}


def _live(t: dict[str, Any] | None) -> dict[str, Any] | None:
    """A run whose worker died (instance restart) is shown as interrupted, not running forever."""
    if t and t.get("status") == "running" and time.time() - float(t.get("updated") or 0) > 120:
        t = {**t, "status": "done", "disposition": "interrupted",
             "stopped_reason": "the API instance running this agent stopped; nothing was executed after the last step"}
    return t


@router.get("/agent/runs/{tid}/stream")
def agent_run_stream(tid: TrajectoryId, user: dict = Depends(require("read"))):
    """Server-Sent Events: `step` for every new step, `state` for counters, `done` with the final
    trajectory. Reads the shared store, so it works whichever API instance the LB picks."""
    import json as _json
    from fastapi.responses import StreamingResponse
    tid = _tid(tid)
    if svc.store.get_trajectory(tid) is None:
        raise NotFound("trajectory", tid)

    def events():
        sent, t0, last_ping = 0, time.time(), time.time()
        while time.time() - t0 < 420:
            t = _live(svc.store.get_trajectory(tid)) or {}
            steps = t.get("steps") or []
            for st in steps[sent:]:
                yield f"event: step\ndata: {_json.dumps(st, default=str)}\n\n"
            if len(steps) > sent:
                sent = len(steps)
                yield ("event: state\ndata: " + _json.dumps({k: t.get(k) for k in (
                    "tool_calls", "tokens", "llm_tokens", "planner", "planner_fallback", "disposition", "status",
                    "injection_flagged", "autonomy")}, default=str) + "\n\n")
            if t.get("status") == "done":
                yield f"event: done\ndata: {_json.dumps(t, default=str)}\n\n"
                return
            if time.time() - last_ping > 10:
                last_ping = time.time()
                yield ": ping\n\n"
            time.sleep(0.25)
        yield "event: timeout\ndata: {}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/incidents/{iid}/agent")
def incident_agent(iid: IncidentId, user: dict = Depends(require("read"))):
    """The agent's latest proposal for this incident (if it has run on it)."""
    if svc.get(iid) is None:
        raise NotFound("incident", iid)
    return svc.store.get_kv(f"agent_proposal:{iid}") or {}


@router.get("/agent/trajectories")
def agent_trajectories(user: dict = Depends(require("read"))):
    return svc.store.list_trajectories()


def _tid(tid: str) -> str:
    """`latest` resolves to the most recent trajectory, so the docs example always works."""
    if tid == "latest":
        rows = svc.store.list_trajectories(1)
        return rows[0]["id"] if rows else tid
    return tid


@router.get("/agent/trajectories/{tid}")
def agent_trajectory(tid: TrajectoryId, user: dict = Depends(require("read"))):
    t = _live(svc.store.get_trajectory(_tid(tid)))
    if t is None:
        raise NotFound("trajectory", tid)
    return t


@router.post("/agent/trajectories/{tid}/replay")
def agent_replay(tid: TrajectoryId, user: dict = Depends(require("read"))):
    from app.agent import replay
    t = svc.store.get_trajectory(_tid(tid))
    if t is None:
        raise NotFound("trajectory", tid)
    out = replay(t, _agent_cfg())
    svc.store.put_trajectory(out["replay"]["id"], out["replay"])
    return out


