"""Driving adapter: HTTP API + operator UI (R17-shaped: stateless, shared store).

Run:  uvicorn app.api.main:app --reload --port 8080
Two instances behind stack/lb/nginx.conf satisfy R17; each is stateless and
reads/writes the shared store, so any instance can serve any request.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import time

from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

from app.adapters.fixtures import FIXTURES_DIR, load_scenario
from app.agent import BoundedAgent
from app.auth import authenticate, can, issue_token, verify_token
from app.collect import CollectStage
from app.config import exclusion_cfg, load_agent, load_slo, page_threshold, service_objective
from app.service import Conflict, IncidentService, NotFound
from app.core.lifecycle import InvalidTransition
from app import telemetry
from app import worker as _worker
from app.api import openapi_docs as D
from app.api.openapi_docs import (AdapterPort, AdvScenario, AgentScenario, CollectScenario, EntityId, Fault,
                                  IncidentId, LimitQ, PaceQ, PartIScenario, SagaScenario, SampleName,
                                  ServiceQ, SeverityQ, StatusQ, TrajectoryId)

app = FastAPI(title="CHA-BAGAN OPS AI", version="0.1.0", description=D.DESCRIPTION, openapi_tags=D.TAGS,
              docs_url=None, redoc_url=None, openapi_url=None)  # served prefix-aware by D.install
D.install(app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # dev: the React frontend (vite :5173) calls this API
    allow_methods=["*"],
    allow_headers=["*"],
)
svc = IncidentService()
telemetry.init(svc.store)
UI_DIR = Path(__file__).resolve().parents[1] / "ui"

SCENARIOS = list("ABCDEFGH")


# ---- R13: every request is measured; writes and analysis calls are traced ----
_TRACED_GET = ("/observe", "/correlate", "/attribute-advanced", "/remediate-saga", "/verify-cause-symptom",
               "/analysis/scores", "/incidents/")
_QUIET = ("/healthz", "/readyz", "/metrics", "/telemetry", "/worker/status", "/collect/status")


@app.middleware("http")
async def _observe_requests(request: Request, call_next):
    path = request.url.path
    t0 = time.perf_counter()
    traced = not path.startswith(_QUIET) and (request.method != "GET" or path.startswith(_TRACED_GET))
    if not traced:
        resp = await call_next(request)
    else:
        with telemetry.span(f"{request.method} {path}", kind="http", method=request.method) as sp:
            resp = await call_next(request)
            sp["attrs"]["status_code"] = resp.status_code
            if resp.status_code >= 500:
                sp["status"] = "error"
    route = getattr(request.scope.get("route"), "path", path)
    telemetry.inc("cha_http_requests_total", method=request.method, route=route, code=str(resp.status_code)[0] + "xx")
    telemetry.observe("cha_http_request_duration_seconds", time.perf_counter() - t0, route=route)
    resp.headers["X-Instance"] = telemetry.SERVICE
    return resp


# ---- auth dependencies ----
# Both schemes read the same "Authorization: Bearer <token>" header; two are declared so the
# Swagger "Authorize" dialog offers username/password login as well as pasting a token.
_oauth2 = OAuth2PasswordBearer(tokenUrl="auth/token", scheme_name="OAuth2Password", auto_error=False,
                               description="Demo login: admin / admin123, sre / sre123, viewer / viewer123")
_bearer = HTTPBearer(scheme_name="BearerToken", auto_error=False,
                     description="Paste the `token` returned by POST /auth/login")


def current_user(token: str | None = Depends(_oauth2),
                 creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    token = token or (creds.credentials if creds else None)
    if not token:
        raise HTTPException(status_code=401, detail="authentication required")
    payload = verify_token(token.strip())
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
def login(body: dict[str, Any] = Body(..., openapi_examples=D.LOGIN)):
    """Log in with a demo role; send the returned `token` as `Authorization: Bearer <token>`."""
    user = authenticate(body.get("username", ""), body.get("password", ""))
    if not user:
        raise HTTPException(status_code=401, detail="invalid username or password")
    return {"token": issue_token(user), "user": user}


@app.post("/auth/token")
def login_form(form: OAuth2PasswordRequestForm = Depends()):
    """OAuth2 password flow (form fields), used by the Swagger **Authorize** button."""
    user = authenticate(form.username, form.password)
    if not user:
        raise HTTPException(status_code=401, detail="invalid username or password")
    return {"access_token": issue_token(user), "token_type": "bearer", "user": user}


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


# ---- incidents ----
@app.get("/incidents")
def list_incidents(status: StatusQ = None, severity: SeverityQ = None, service: ServiceQ = None,
                   user: dict = Depends(require("read"))):
    return svc.list(status=status, severity=severity, service=service)


@app.get("/incidents/{iid}")
def get_incident(iid: IncidentId, user: dict = Depends(require("read"))):
    inc = svc.get(iid)
    if inc is None:
        raise NotFound("incident", iid)
    inc = dict(inc)
    inc["history"] = svc.history(iid)
    return inc


@app.post("/ingest/{scenario}")
def ingest(scenario: PartIScenario, user: dict = Depends(require("seed"))):
    if scenario not in SCENARIOS:
        raise NotFound("scenario", scenario)
    return svc.ingest(scenario)


@app.post("/incidents/{iid}/approvals")
def approvals(iid: IncidentId, body: dict[str, Any] = Body(default={}, openapi_examples=D.APPROVAL), user: dict = Depends(require("approve"))):
    decision = body.get("decision", "approve")
    actor = body.get("actor") or user.get("sub", "operator")
    if decision == "approve":
        return svc.approve(iid, actor=actor)
    if decision == "reject":
        return svc.reject(iid, actor=actor, reason=body.get("reason", "rejected"))
    raise Conflict("bad decision", "decision must be 'approve' or 'reject'")


@app.post("/incidents/{iid}/actions")
def actions(iid: IncidentId, body: dict[str, Any] = Body(default={}, openapi_examples=D.ACTION), user: dict = Depends(require("execute"))):
    key = body.get("idempotency_key")
    if not key:
        return _error("INVALID", 422, "idempotency_key is required",
                      "every write action must carry an idempotency key (R5/R16)")
    inc = svc.execute(iid, idempotency_key=key, actor=body.get("actor") or user.get("sub", "operator"))
    if (inc.get("outbox") or {}).get("status") in ("pending", "running"):
        # R17: accepted into the outbox; the worker applies it (it is stopped or busy)
        return JSONResponse(status_code=202, content=inc)
    return inc


@app.post("/incidents/{iid}/plan")
def edit_plan(iid: IncidentId, body: dict[str, Any] = Body(default={}, openapi_examples=D.PLAN), user: dict = Depends(require("approve"))):
    """R15: the operator edits the proposed action before approving; the edit is recorded."""
    action = str(body.get("action") or "")
    if not action:
        return _error("INVALID", 422, "action is required", "send {action, note?}")
    return svc.edit_plan(iid, actor=body.get("actor") or user.get("sub", "operator"), action=action,
                         note=str(body.get("note", ""))[:200])


@app.post("/incidents/{iid}/compensation")
def compensation(iid: IncidentId, user: dict = Depends(require("execute"))):
    """R11 saga compensation of the applied remediation (git_pr: revert the merge)."""
    inc = svc.compensate(iid, actor=user.get("sub", "operator"))
    if (inc.get("outbox") or {}).get("status") in ("pending", "running"):
        return JSONResponse(status_code=202, content=inc)
    return inc


# ---- R17: worker + outbox ----
@app.get("/worker/status")
def worker_status(user: dict = Depends(require("read"))):
    return _worker.status(svc)


# ---- swap-live adapters (Section 19) ----
@app.get("/admin/adapters")
def adapters(user: dict = Depends(require("read"))):
    return svc.adapters.describe()


@app.put("/admin/adapters/{port}")
def set_adapter(port: AdapterPort, body: dict[str, Any] = Body(default={}, openapi_examples=D.ADAPTER), user: dict = Depends(require("configure"))):
    before = svc.adapters.selection().get(port)
    try:
        svc.adapters.set(port, str(body.get("adapter", "")))
    except KeyError:
        raise NotFound("port", port)
    after = svc.adapters.selection()[port]
    svc.store.add_event("platform", "adapter_switched", actor=user.get("sub"),
                        note=f"{port}: {before} -> {after} (live, no restart)")
    telemetry.inc("cha_adapter_switches_total", port=port, to=after)
    return svc.adapters.describe()


@app.get("/admin/audit")
def platform_audit(user: dict = Depends(require("read"))):
    return svc.history("platform")


@app.get("/git/log")
def git_log(user: dict = Depends(require("read"))):
    from app.adapters.remediation.git_pr import REPO, repo_log
    return {"repo": str(REPO), "commits": repo_log(20),
            "note": "local mirror of infra/mesh used by the git_pr remediation adapter; never pushed"}


@app.post("/incidents/{iid}/verification")
def verification(iid: IncidentId, user: dict = Depends(require("verify"))):
    return svc.verify(iid)


@app.post("/incidents/{iid}/closure")
def closure(iid: IncidentId, body: dict[str, Any] = Body(default={}, openapi_examples=D.CLOSURE), user: dict = Depends(require("close"))):
    return svc.close(iid, actor=body.get("actor") or user.get("sub", "operator"))


@app.get("/history/{entity_id}")
def history(entity_id: EntityId, user: dict = Depends(require("read"))):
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


def _autonomy_level() -> str:
    lvl = (svc.store.get_kv("agent_autonomy") or {}).get("level")
    return lvl or (load_agent().get("autonomy", {}) or {}).get("default", "L1")


@app.get("/agent/config")
def agent_config(user: dict = Depends(require("read"))):
    cfg = load_agent()
    return {
        "autonomy": {**cfg.get("autonomy", {}), "level": _autonomy_level(),
                     "set_by": (svc.store.get_kv("agent_autonomy") or {}).get("by")},
        "budgets": cfg.get("budgets", {}),
        "tools": cfg.get("tools", {}),
        "kill_switch": bool((svc.store.get_kv("agent_kill") or {}).get("on")),
    }


@app.post("/agent/kill")
def agent_kill(body: dict[str, Any] = Body(default={}, openapi_examples=D.KILL), user: dict = Depends(require("execute"))):
    on = bool(body.get("on", True))
    svc.store.set_kv("agent_kill", {"on": on, "by": user.get("sub")})
    return {"kill_switch": on}


AGENT_SCENARIOS = SCENARIOS + ["Q", "R"]  # Q: prompt injection, R: faulty model (R16 demos)


@app.get("/agent/scenarios")
def agent_scenarios(user: dict = Depends(require("read"))):
    return AGENT_SCENARIOS


@app.put("/agent/autonomy")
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


def _killed() -> bool:
    return bool((svc.store.get_kv("agent_kill") or {}).get("on"))


@app.post("/agent/run/{scenario}")
def agent_run(scenario: AgentScenario, pace_ms: PaceQ = 0, user: dict = Depends(require("read"))):
    if scenario not in AGENT_SCENARIOS:
        raise NotFound("scenario", scenario)
    lvl = _autonomy_level()
    if lvl == "L3" and not can(user.get("role", ""), "execute"):
        lvl = "L2"  # a read-only user can watch the agent, never let it act
    pace = max(0, min(int(pace_ms), 1500)) / 1000
    agent = BoundedAgent(_agent_cfg(), kill_switch=_killed(), autonomy=lvl,
                         kill_check=_killed,  # checked before EVERY tool call: stops a running agent
                         on_step=(lambda _st: time.sleep(pace)) if pace else None)
    traj = agent.run(scenario).to_dict()
    svc.store.put_trajectory(traj["id"], traj)
    return traj


@app.get("/agent/trajectories")
def agent_trajectories(user: dict = Depends(require("read"))):
    return svc.store.list_trajectories()


@app.get("/agent/trajectories/{tid}")
def agent_trajectory(tid: TrajectoryId, user: dict = Depends(require("read"))):
    t = svc.store.get_trajectory(tid)
    if t is None:
        raise NotFound("trajectory", tid)
    return t


@app.post("/agent/trajectories/{tid}/replay")
def agent_replay(tid: TrajectoryId, user: dict = Depends(require("read"))):
    from app.agent import replay
    t = svc.store.get_trajectory(tid)
    if t is None:
        raise NotFound("trajectory", tid)
    out = replay(t, _agent_cfg())
    svc.store.put_trajectory(out["replay"]["id"], out["replay"])
    return out


# ---- R7: Collect (through the real OTel Collector) ----
_collect = CollectStage(svc.store)


@app.get("/collect/status")
def collect_status(user: dict = Depends(require("read"))):
    return _collect.status()


@app.get("/collect/faults")
def collect_faults(user: dict = Depends(require("read"))):
    from app.collect_faults import FAULTS
    return list(FAULTS)


@app.post("/collect/fault/{scenario}/{fault}")
def collect_fault(scenario: CollectScenario, fault: Fault, user: dict = Depends(require("seed"))):
    from app import collect_faults as cf
    if fault not in cf.FAULTS:
        raise NotFound("fault", fault)
    try:
        res = cf.run(scenario, fault)
    except FileNotFoundError:
        raise NotFound("advanced-scenario", scenario)
    st = svc.store.get_kv("collect") or {}
    st.setdefault("faults", {})[fault] = {"scenario": scenario, "numbers": res["numbers"]}
    svc.store.set_kv("collect", st)
    return res


@app.post("/collect/replay/{scenario}")
def collect_replay(scenario: CollectScenario, user: dict = Depends(require("seed"))):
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
def observe(scenario: AdvScenario, user: dict = Depends(require("read"))):
    return _adv(_an.observe, scenario)


@app.get("/correlate/{scenario}")
def correlate(scenario: AdvScenario, user: dict = Depends(require("read"))):
    return _adv(_an.correlate, scenario)


@app.get("/attribute-advanced/{scenario}")
def attribute_advanced(scenario: AdvScenario, user: dict = Depends(require("read"))):
    return _adv(lambda s: _an.attribute_advanced(s, bias=svc.learner.attribution_bias), scenario)


# ---- Reinforcement learning from human triggers (app/learning.py) ----
@app.get("/learn/policy")
def learn_policy(user: dict = Depends(require("read"))):
    return svc.learner.snapshot()


@app.post("/incidents/{iid}/feedback")
def incident_feedback(iid: IncidentId, body: dict[str, Any] = Body(default={}, openapi_examples=D.FEEDBACK), user: dict = Depends(require("approve"))):
    if not isinstance(body.get("good"), bool):
        return _error("INVALID", 422, "good must be true or false", "thumbs up = true, thumbs down = false")
    return svc.feedback(iid, body["good"], actor=body.get("actor") or user.get("sub", "operator"),
                        note=str(body.get("note", ""))[:200])


@app.post("/learn/correction")
def learn_correction(body: dict[str, Any] = Body(default={}, openapi_examples=D.CORRECTION), user: dict = Depends(require("approve"))):
    scenario, ref = body.get("scenario"), body.get("ref")
    if scenario not in ADVANCED:
        raise NotFound("advanced-scenario", str(scenario))
    att = _an.attribute_advanced(scenario, bias=svc.learner.attribution_bias)
    cands = att["candidates_ranked_by_mechanism"]
    chosen = next((c for c in cands if str(c["ref"]) == str(ref)), None)
    if chosen is None:
        raise NotFound("candidate", str(ref))
    res = svc.learner.correct_attribution(scenario=scenario, chosen=chosen, top=cands[0] if cands else None,
                                          actor=user.get("sub", "operator"))
    res["attribution_after"] = _an.attribute_advanced(scenario, bias=svc.learner.attribution_bias)
    return res


@app.post("/learn/reset")
def learn_reset(user: dict = Depends(require("reset"))):
    svc.learner.reset()
    return {"status": "learning reset"}


def _saga_target(scenario: str) -> str:
    return str(_an.attribute_advanced(scenario, bias=svc.learner.attribution_bias)["candidates_ranked_by_mechanism"][0]["ref"])


def _saga_scenario(scenario: str) -> str:
    if scenario in ADVANCED or (scenario.startswith("variant:") and scenario.split(":", 1)[1] in _an.VARIANTS):
        return scenario
    raise NotFound("advanced-scenario", scenario)


@app.get("/analysis/variants")
def analysis_variants(user: dict = Depends(require("read"))):
    return [f"variant:{v}" for v in _an.VARIANTS]


@app.get("/remediate-saga/{scenario}")
def remediate_saga(scenario: SagaScenario, user: dict = Depends(require("read"))):
    return _an.remediate_saga(_saga_scenario(scenario))


@app.post("/remediate-saga/{scenario}/run")
def remediate_saga_run(scenario: SagaScenario, user: dict = Depends(require("seed"))):
    """R11 for real: replay the scenario's git history into a local repo and run
    the revert saga (naive revert check, field-level revert, merge or hold, verify,
    compensation)."""
    from app.adapters.remediation.git_pr import run_fixture_saga
    sid = _saga_scenario(scenario)
    d = _an.load_adv(sid)
    sw = _an.sync_window_state(d.get("context", {}), (d.get("window") or {}).get("end"))
    with telemetry.span("remediate.git_saga", kind="tool", scenario=sid):
        out = run_fixture_saga(sid, d, _saga_target(sid), sw)
    out["sync_window"] = sw
    svc.store.add_event("platform", "git_saga_run", actor=user.get("sub"),
                        note=f"{sid}: target {out.get('target', {}).get('sha')}, merge "
                             f"{'held (sync window)' if out.get('merge_held') else (out.get('merge_sha') or '')[:12]}")
    return out


@app.get("/verify-cause-symptom/{scenario}")
def verify_cause_symptom(scenario: AdvScenario, user: dict = Depends(require("read"))):
    return _adv(_an.verify_cause_symptom, scenario)


@app.get("/meta/health")
def meta_health(user: dict = Depends(require("read"))):
    w = _worker.status(svc)
    tel = {"export": telemetry.export_state(), "recent_traces": len(telemetry.traces(svc.store, 200))}
    return _an.meta_health(svc.list(), worker_ok=not w["stalled"], worker=w, telemetry_info=tel)


# ---- R13: the platform's own telemetry ----
@app.get("/metrics", response_class=PlainTextResponse)
def metrics():
    """Prometheus exposition of the platform's own metrics (scrape each instance)."""
    w = _worker.status(svc)
    return telemetry.prometheus({
        "cha_outbox_pending": float(w["queue"]["pending"]),
        "cha_outbox_age_seconds": float(w["queue"]["oldest_pending_age_seconds"]),
        "cha_worker_heartbeat_age_seconds": float(w["heartbeat_age_seconds"] if w["heartbeat_age_seconds"] is not None else -1),
        "cha_worker_stalled": 1.0 if w["stalled"] else 0.0,
    })


@app.get("/telemetry/traces")
def telemetry_traces(limit: LimitQ = 40, user: dict = Depends(require("read"))):
    return {"traces": telemetry.traces(svc.store, 600)[: max(1, min(limit, 100))],
            "export": telemetry.export_state()}


@app.get("/telemetry/metrics")
def telemetry_metrics(user: dict = Depends(require("read"))):
    return telemetry.snapshot()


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


# ---- scenario catalog (names for the console) ----
_CATALOG_CACHE: list[dict] | None = None


@app.get("/scenarios/catalog")
def scenario_catalog(user: dict = Depends(require("read"))):
    global _CATALOG_CACHE
    if _CATALOG_CACHE is None:
        import json as _json
        out = []
        for sid in SCENARIOS:
            out.append({"id": sid, "title": load_scenario(sid).title, "part": "I"})
        for sid in ADVANCED:
            try:
                d = _json.loads((FIXTURES_DIR / "advanced" / f"scenario-{sid}.json").read_text(encoding="utf-8"))
                out.append({"id": sid, "title": d.get("title"), "part": "II"})
            except FileNotFoundError:
                pass
        out.append({"id": "R", "title": "Faulty model", "part": "II"})
        _CATALOG_CACHE = out
    return _CATALOG_CACHE


# ---- Log Analyzer: upload real logs, find the problem, check the SLO goal ----
from app import logs as _logs

SAMPLES_DIR = FIXTURES_DIR / "samples"


@app.get("/logs/samples")
def log_samples(user: dict = Depends(require("read"))):
    out = []
    for p in sorted(SAMPLES_DIR.glob("*")):
        if p.suffix in (".log", ".jsonl", ".json", ".txt"):
            out.append({"name": p.name, "bytes": p.stat().st_size})
    return out


@app.get("/logs/samples/{name}")
def log_sample(name: SampleName, user: dict = Depends(require("read"))):
    p = (SAMPLES_DIR / name).resolve()
    if p.parent != SAMPLES_DIR.resolve() or not p.is_file():
        raise NotFound("sample", name)
    return {"name": p.name, "content": p.read_text(encoding="utf-8")}


@app.post("/logs/analyze")
def logs_analyze(body: dict[str, Any] = Body(default={}, openapi_examples=D.LOGS), user: dict = Depends(require("read"))):
    content = body.get("content")
    if not isinstance(content, str) or not content.strip():
        return _error("INVALID", 422, "content is required", "send {filename, content} with the log text")
    if len(content.encode("utf-8", "ignore")) > _logs.MAX_BYTES:
        return _error("TOO_LARGE", 413, "log too large", f"limit is {_logs.MAX_BYTES // (1024 * 1024)} MB; upload a time window around the incident")
    slo = load_slo()
    rep = _logs.analyze(content, filename=str(body.get("filename") or "upload.log")[:120],
                        objective=float(body.get("objective") or service_objective(slo)),
                        page_threshold=page_threshold(slo))
    rep["interpretation"] = (_logs.llm_interpretation(rep, svc.reasoner) if body.get("use_llm", True)
                             else rep["rules_interpretation"])
    return rep


# ---- "Ask CHA-BAGAN" incident explainer (read-only chatbot) ----
from app import chat as _chat


# ---- scores + decision trace (explainability) ----
from app import scores as _scores


def _incident_scores(iid: IncidentId) -> dict[str, Any]:
    inc = svc.get(iid)
    if inc is None:
        raise NotFound("incident", iid)
    return _scores.incident_scores(inc, load_scenario(inc["scenario"]), svc.list())


@app.get("/ml/status")
def ml_status(user: dict = Depends(require("read"))):
    from app.ml import classifier, embed
    return {"m1": embed.status(), "m2": classifier.status(),
            "m3": {"model": "change-intent judge: LLM when configured, keyword rules otherwise",
                   "adapter": getattr(svc.reasoner, "name", "rules")},
            "policy": "ML proposes, rules verify, humans decide"}


@app.get("/incidents/{iid}/scores")
def incident_scores(iid: IncidentId, user: dict = Depends(require("read"))):
    return _incident_scores(iid)


@app.get("/analysis/scores/{scenario}")
def analysis_scores(scenario: AdvScenario, user: dict = Depends(require("read"))):
    return _adv(lambda s: _scores.advanced_scores(s, bias=svc.learner.attribution_bias), scenario)


@app.post("/chat")
def chat(body: dict[str, Any] = Body(default={}, openapi_examples=D.CHAT), user: dict = Depends(require("read"))):
    question = str(body.get("message", "")).strip()
    if not question:
        return _error("INVALID", 422, "message is required", "send {message, incident_id?, history?}")
    iid = body.get("incident_id")
    adv = body.get("analysis_scenario")
    if not iid and adv:
        if adv not in ADVANCED:
            raise NotFound("advanced-scenario", str(adv))
        record = _scores.advanced_scores(adv, bias=svc.learner.attribution_bias)
        record["context"] = f"advanced analysis of scenario {adv} (R8-R14)"
        out = _chat.answer(question, record, body.get("history") or [], svc.reasoner, body.get("language"))
        out["incident_id"] = None
        return out
    if not iid and isinstance(body.get("log_report"), dict):
        record = _logs.chat_record(body["log_report"])
        out = _chat.answer(question, record, body.get("history") or [], svc.reasoner, body.get("language"))
        out["incident_id"] = None
        return out
    if iid:
        inc = svc.get(iid)
        if inc is None:
            raise NotFound("incident", iid)
        inc = dict(inc)
        inc["history"] = svc.history(iid)
        record = _chat.incident_record(inc)
        try:
            sc = _incident_scores(iid)
            record["scores"] = {"budget": {k: v for k, v in sc["budget"].items() if k != "formulas"},
                                "formulas": sc["budget"]["formulas"],
                                "correlation": {"top_factors": sc["correlation"]["factors"][:4],
                                                "evidence_join_rate": sc["correlation"]["evidence_join_rate"],
                                                "method": sc["correlation"]["method"]},
                                "cosine": {"candidates": sc["cosine"]["candidates"][:4],
                                           "similar_incidents": sc["cosine"]["similar_incidents"][:3],
                                           "method": sc["cosine"]["method"]},
                                "learning": inc.get("learning")}
            record["decision_trace"] = sc["decision_trace"]
            ai = inc.get("ai_at_work") or {}
            record["ai_at_work"] = {"m3_change_intent": ai.get("m3"),
                                    "m2_log_reading": {k: (ai.get("m2") or {}).get(k) for k in ("rule_mechanism", "agreement", "verdict")},
                                    "policy": ai.get("policy")}
        except Exception:
            pass
    else:
        record = _chat.fleet_record(svc.list())
    out = _chat.answer(question, record, body.get("history") or [], svc.reasoner, body.get("language"))
    out["incident_id"] = iid
    return out


# ---- voice for the chat: a voice message in, the reply read aloud ----
from app import speech as _speech


@app.exception_handler(_speech.SpeechError)
async def _speech_error(_req: Request, exc: _speech.SpeechError):
    return _error(exc.code, exc.status, exc.message, exc.detail)


@app.get("/chat/voice")
def chat_voice(user: dict = Depends(require("read"))):
    """Languages the chat can hear and read aloud, engine by engine.

    `stt` and `tts` name the engine that serves a language; `null` means the
    console falls back to the browser's own speech recognition or voices."""
    return _speech.get_speech().status()


@app.post("/chat/transcribe")
def chat_transcribe(file: UploadFile = File(...), language: str = Form("auto"),
                    user: dict = Depends(require("read"))):
    """Turn a voice message into text for the chat box (webm, mp4, ogg or wav;
    the audio is transcribed and dropped, never stored). `language` is a code
    from GET /chat/voice or `auto`, when the engine detects it."""
    audio = file.file.read(_speech.MAX_AUDIO_BYTES + 1)
    out = _speech.get_speech().transcribe(audio, Path(file.filename or "").name[:120], language)
    telemetry.inc("cha_speech_requests_total", kind="stt", engine=out["engine"])
    return out


@app.post("/chat/speak")
def chat_speak(body: dict[str, Any] = Body(..., openapi_examples=D.SPEAK), user: dict = Depends(require("read"))):
    """Read a reply aloud. Send `{text, language?, voice?, speed?}`; the answer is
    WAV audio (`audio/wav`) with the language and engine in `X-Speech-*` headers."""
    out = _speech.get_speech().synthesize(str(body.get("text", "")), body.get("language"),
                                          body.get("voice"), body.get("speed", 1.0))
    telemetry.inc("cha_speech_requests_total", kind="tts", engine=out["engine"])
    return Response(content=out["audio"], media_type=out["content_type"],
                    headers={"X-Speech-Language": out["language"], "X-Speech-Engine": out["engine"],
                             "Cache-Control": "private, max-age=86400"})


# ---- operator UI ----
@app.get("/", response_class=HTMLResponse)
def ui():
    index = UI_DIR / "index.html"
    if index.exists():
        return index.read_text(encoding="utf-8")
    return "<h1>CHA-BAGAN OPS AI</h1><p>UI not found.</p>"


# ---- group the endpoints in /docs ----
_TAG_RULES = [("/auth", "auth"), ("/healthz", "health"), ("/readyz", "health"), ("/metrics", "health"),
              ("/agent", "agent"), ("/collect", "collect"), ("/logs", "logs"), ("/chat", "chat"),
              ("/learn", "learning"), ("/incidents/{iid}/feedback", "learning"),
              ("/incidents", "incidents"), ("/ingest", "incidents"), ("/history", "incidents"),
              ("/scenarios", "incidents"), ("/services", "incidents"), ("/slo", "incidents"),
              ("/observe", "analysis"), ("/correlate", "analysis"), ("/attribute-advanced", "analysis"),
              ("/analysis", "analysis"), ("/remediate-saga", "analysis"), ("/verify-cause-symptom", "analysis"),
              ("/ml", "analysis")]
for _r in app.routes:
    if getattr(_r, "include_in_schema", False) and hasattr(_r, "tags") and not _r.tags:
        _r.tags = [next((t for pre, t in _TAG_RULES if _r.path.startswith(pre)), "platform")]
_ui_route = next((r for r in app.routes if getattr(r, "path", None) == "/" and hasattr(r, "include_in_schema")), None)
if _ui_route is not None:
    _ui_route.include_in_schema = False
