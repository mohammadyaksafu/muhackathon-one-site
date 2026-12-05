"""Driving adapter: HTTP API + operator UI (R17-shaped: stateless, shared store).

Run:  uvicorn app.api.main:app --reload --port 8080
Two instances behind stack/lb/nginx.conf satisfy R17; each is stateless and
reads/writes the shared store, so any instance can serve any request.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Body, Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from app.adapters.fixtures import FIXTURES_DIR, load_scenario
from app.agent import BoundedAgent
from app.auth import authenticate, can, issue_token, verify_token
from app.collect import CollectStage
from app.config import exclusion_cfg, load_agent, load_slo, page_threshold, service_objective
from app.demo_data import seed_demo
from app.scenarios import ADVANCED, SCENARIOS, catalog
from app.service import Conflict, IncidentService, NotFound
from app.core.lifecycle import InvalidTransition

app = FastAPI(title="CHA-BAGAN OPS AI", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # dev: the React frontend (vite :5173) calls this API
    allow_methods=["*"],
    allow_headers=["*"],
)
svc = IncidentService()
UI_DIR = Path(__file__).resolve().parents[1] / "ui"


@app.on_event("startup")
def _seed_demo_data() -> None:
    """Section 15: persistent demo data available on first start.

    Idempotent: a kv marker prevents re-seeding; /reset clears everything
    (and the marker) so a judge can start a clean run at any time.
    """
    try:
        seed_demo(svc)
    except Exception as e:  # noqa: BLE001 — demo seeding must never block boot
        print(f"[demo] seed skipped: {e}")

SCENARIOS = list("ABCDEFGH")


# ---- auth dependencies ----
def current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="authentication required")
    payload = verify_token(authorization.split(" ", 1)[1].strip())
    if not payload:
        raise HTTPException(status_code=401, detail="invalid or expired token")
    return payload


def require(permission: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if not can(user.get("role", ""), permission):
            raise HTTPException(status_code=403,
                                detail=f"role '{user.get('role')}' lacks permission '{permission}'")
        return user
    return dep


# ---- error mapping (Section 12) ----
def _error(code: str, status: int, message: str, detail: str = "") -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": code, "message": message, "detail": detail})


@app.exception_handler(NotFound)
async def _nf(_req, exc: NotFound):
    return _error("NOT_FOUND", 404, str(exc), "the referenced record was not found; no substitution is made")


@app.exception_handler(Conflict)
async def _cf(_req, exc: Conflict):
    return _error("CONFLICT", 409, exc.code, exc.detail)


@app.exception_handler(InvalidTransition)
async def _it(_req, exc: InvalidTransition):
    return _error("CONFLICT", 409, "invalid transition",
                  f"incident is {exc.current}; cannot move to {exc.target}")


@app.exception_handler(ValueError)
async def _ve(_req, exc: ValueError):
    return _error("CONFLICT", 409, "precondition failed", str(exc))


# ---- auth ----
@app.post("/auth/login")
def login(body: dict[str, Any] = Body(...)):
    user = authenticate(body.get("username", ""), body.get("password", ""))
    if not user:
        raise HTTPException(status_code=401, detail="invalid username or password")
    return {"token": issue_token(user), "user": user}


@app.get("/auth/me")
def me(user: dict = Depends(current_user)):
    return {"username": user.get("sub"), "role": user.get("role"), "name": user.get("name")}


# ---- health / readiness (R17) ----
@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    # readiness reflects dependency state: the store must be reachable
    try:
        svc.store.list_incidents()
        return {"status": "ready", "store": "ok"}
    except Exception as e:  # pragma: no cover
        raise HTTPException(status_code=503, detail=f"store unavailable: {e}")


# ---- directory / config ----
@app.get("/services")
def services():
    sc = load_scenario("A")
    return sc.context.get("services", [])


@app.get("/slo")
def slo():
    return load_slo()


@app.get("/scenarios")
def scenarios():
    return SCENARIOS


@app.get("/scenario-catalog")
def scenario_catalog():
    """Human-facing metadata (title, blurb, what-to-watch, requirement band)
    for every demo scenario — the console uses this instead of bare letters."""
    return catalog()


# ---- incidents ----
@app.get("/incidents")
def list_incidents(status: str | None = None, severity: str | None = None, service: str | None = None,
                   user: dict = Depends(require("read"))):
    return svc.list(status=status, severity=severity, service=service)


@app.get("/incidents/{iid}")
def get_incident(iid: str, user: dict = Depends(require("read"))):
    inc = svc.get(iid)
    if inc is None:
        raise NotFound("incident", iid)
    inc = dict(inc)
    inc["history"] = svc.history(iid)
    return inc


@app.post("/ingest/{scenario}")
def ingest(scenario: str, user: dict = Depends(require("seed"))):
    if scenario not in SCENARIOS:
        raise NotFound("scenario", scenario)
    # each ingest run gets a unique incident id (INC-{scenario}-{run}) so the
    # board grows with every replay; the demo board seeds the stable INC-A..H
    return svc.ingest(scenario)


@app.post("/incidents/{iid}/approvals")
def approvals(iid: str, body: dict[str, Any] = Body(default={}), user: dict = Depends(require("approve"))):
    decision = body.get("decision", "approve")
    actor = body.get("actor") or user.get("sub", "operator")
    if decision == "approve":
        return svc.approve(iid, actor=actor)
    if decision == "reject":
        return svc.reject(iid, actor=actor, reason=body.get("reason", "rejected"))
    raise Conflict("bad decision", "decision must be 'approve' or 'reject'")


@app.post("/incidents/{iid}/actions")
def actions(iid: str, body: dict[str, Any] = Body(default={}), user: dict = Depends(require("execute"))):
    key = body.get("idempotency_key")
    if not key:
        return _error("INVALID", 422, "idempotency_key is required",
                      "every write action must carry an idempotency key (R5/R16)")
    return svc.execute(iid, idempotency_key=key, actor=body.get("actor") or user.get("sub", "operator"))


@app.post("/incidents/{iid}/verification")
def verification(iid: str, user: dict = Depends(require("verify"))):
    return svc.verify(iid)


@app.post("/incidents/{iid}/closure")
def closure(iid: str, body: dict[str, Any] = Body(default={}), user: dict = Depends(require("close"))):
    return svc.close(iid, actor=body.get("actor") or user.get("sub", "operator"))


@app.get("/history/{entity_id}")
def history(entity_id: str, user: dict = Depends(require("read"))):
    return svc.history(entity_id)


# ---- R15/R16: bounded agent ----
def _agent_cfg() -> dict:
    cfg = dict(load_agent())
    slo = load_slo()
    cfg["_slo"] = {
        "objective": service_objective(slo),
        "exclusions": exclusion_cfg(slo),
        "page_threshold": page_threshold(slo),
        "human_change_hold_minutes": slo.get("safety", {}).get("human_change_hold_minutes", 30),
    }
    return cfg


@app.get("/agent/config")
def agent_config(user: dict = Depends(require("read"))):
    cfg = load_agent()
    return {
        "autonomy": cfg.get("autonomy", {}),
        "budgets": cfg.get("budgets", {}),
        "tools": cfg.get("tools", {}),
        "kill_switch": bool((svc.store.get_kv("agent_kill") or {}).get("on")),
    }


@app.post("/agent/kill")
def agent_kill(body: dict[str, Any] = Body(default={}), user: dict = Depends(require("execute"))):
    on = bool(body.get("on", True))
    svc.store.set_kv("agent_kill", {"on": on, "by": user.get("sub")})
    return {"kill_switch": on}


AGENT_SCENARIOS = SCENARIOS + ["Q", "R"]  # Q: prompt injection, R: faulty model (R16 demos)


@app.get("/agent/scenarios")
def agent_scenarios(user: dict = Depends(require("read"))):
    return AGENT_SCENARIOS


@app.post("/agent/run/{scenario}")
def agent_run(scenario: str, user: dict = Depends(require("read"))):
    if scenario not in AGENT_SCENARIOS:
        raise NotFound("scenario", scenario)
    kill = bool((svc.store.get_kv("agent_kill") or {}).get("on"))
    agent = BoundedAgent(_agent_cfg(), kill_switch=kill)
    traj = agent.run(scenario)
    return traj.to_dict()


# ---- R7: Collect (through the real OTel Collector) ----
_collect = CollectStage(svc.store)


@app.get("/collect/status")
def collect_status(user: dict = Depends(require("read"))):
    return _collect.status()


@app.post("/collect/replay/{scenario}")
def collect_replay(scenario: str, user: dict = Depends(require("seed"))):
    try:
        return _collect.replay(scenario)
    except FileNotFoundError as e:
        raise NotFound("advanced-scenario", scenario)


# ---- R8-R14 analysis ----
from app import analysis as _an
from app.adapters.fixtures import load_scenario as _load
from app.core.attribution import attribute as _attr

ADVANCED = list("IJKLMNOP") + ["Q"]


@app.get("/analysis/scenarios")
def analysis_scenarios(user: dict = Depends(require("read"))):
    return ADVANCED


def _adv(fn, scenario: str):
    if scenario not in ADVANCED:
        raise NotFound("advanced-scenario", scenario)
    try:
        return fn(scenario)
    except FileNotFoundError:
        raise NotFound("advanced-scenario", scenario)


@app.get("/observe/{scenario}")
def observe(scenario: str, user: dict = Depends(require("read"))):
    return _adv(_an.observe, scenario)


@app.get("/correlate/{scenario}")
def correlate(scenario: str, user: dict = Depends(require("read"))):
    return _adv(_an.correlate, scenario)


@app.get("/attribute-advanced/{scenario}")
def attribute_advanced(scenario: str, user: dict = Depends(require("read"))):
    return _adv(_an.attribute_advanced, scenario)


@app.get("/remediate-saga/{scenario}")
def remediate_saga(scenario: str, user: dict = Depends(require("read"))):
    return _adv(_an.remediate_saga, scenario)


@app.get("/verify-cause-symptom/{scenario}")
def verify_cause_symptom(scenario: str, user: dict = Depends(require("read"))):
    return _adv(_an.verify_cause_symptom, scenario)


@app.get("/meta/health")
def meta_health(user: dict = Depends(require("read"))):
    return _an.meta_health(svc.list())


@app.get("/learn/calibration")
def learn_calibration(user: dict = Depends(require("read"))):
    def run_attr(sid: str):
        sc = _load(sid)
        at = _attr(indicator_pages=True, metric_series=sc.metric_series, log_lines=sc.log_lines,
                   trace_spans=sc.trace_spans, config_revisions=[c.__dict__ for c in sc.config_revisions],
                   window=sc.window)
        return {"attributed": at.attributed, "object_name": at.object_name,
                "evidence_ok": len(at.evidence) >= 2}
    return _an.calibration(run_attr)


@app.post("/reset")
def reset(user: dict = Depends(require("reset"))):
    svc.store.reset()
    return {"status": "reset"}


@app.post("/reset-demo")
def reset_demo(user: dict = Depends(require("reset"))):
    """Wipe the store and re-seed the demo board (judge-facing reset/seed step)."""
    r = seed_demo(svc, fresh=True)
    return {"status": "re-seeded", **r}


# ---- operator UI ----
@app.get("/", response_class=HTMLResponse)
def ui():
    index = UI_DIR / "index.html"
    if index.exists():
        return index.read_text(encoding="utf-8")
    return "<h1>CHA-BAGAN OPS AI</h1><p>UI not found.</p>"
