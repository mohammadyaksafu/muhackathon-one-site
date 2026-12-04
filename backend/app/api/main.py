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
    return _adv(lambda s: _an.attribute_advanced(s, bias=svc.learner.attribution_bias), scenario)


# ---- Reinforcement learning from human triggers (app/learning.py) ----
@app.get("/learn/policy")
def learn_policy(user: dict = Depends(require("read"))):
    return svc.learner.snapshot()


@app.post("/incidents/{iid}/feedback")
def incident_feedback(iid: str, body: dict[str, Any] = Body(default={}), user: dict = Depends(require("approve"))):
    if not isinstance(body.get("good"), bool):
        return _error("INVALID", 422, "good must be true or false", "thumbs up = true, thumbs down = false")
    return svc.feedback(iid, body["good"], actor=body.get("actor") or user.get("sub", "operator"),
                        note=str(body.get("note", ""))[:200])


@app.post("/learn/correction")
def learn_correction(body: dict[str, Any] = Body(default={}), user: dict = Depends(require("approve"))):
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
def log_sample(name: str, user: dict = Depends(require("read"))):
    p = (SAMPLES_DIR / name).resolve()
    if p.parent != SAMPLES_DIR.resolve() or not p.is_file():
        raise NotFound("sample", name)
    return {"name": p.name, "content": p.read_text(encoding="utf-8")}


@app.post("/logs/analyze")
def logs_analyze(body: dict[str, Any] = Body(default={}), user: dict = Depends(require("read"))):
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


def _incident_scores(iid: str) -> dict[str, Any]:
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
def incident_scores(iid: str, user: dict = Depends(require("read"))):
    return _incident_scores(iid)


@app.get("/analysis/scores/{scenario}")
def analysis_scores(scenario: str, user: dict = Depends(require("read"))):
    return _adv(lambda s: _scores.advanced_scores(s, bias=svc.learner.attribution_bias), scenario)


@app.post("/chat")
def chat(body: dict[str, Any] = Body(default={}), user: dict = Depends(require("read"))):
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
        out = _chat.answer(question, record, body.get("history") or [], svc.reasoner)
        out["incident_id"] = None
        return out
    if not iid and isinstance(body.get("log_report"), dict):
        record = _logs.chat_record(body["log_report"])
        out = _chat.answer(question, record, body.get("history") or [], svc.reasoner)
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
    out = _chat.answer(question, record, body.get("history") or [], svc.reasoner)
    out["incident_id"] = iid
    return out


# ---- operator UI ----
@app.get("/", response_class=HTMLResponse)
def ui():
    index = UI_DIR / "index.html"
    if index.exists():
        return index.read_text(encoding="utf-8")
    return "<h1>CHA-BAGAN OPS AI</h1><p>UI not found.</p>"
