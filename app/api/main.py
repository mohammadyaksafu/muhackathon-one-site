"""Driving adapter: HTTP API + operator UI (R17-shaped: stateless, shared store).

Run:  uvicorn app.api.main:app --reload --port 8080
Two instances behind stack/lb/nginx.conf satisfy R17; each is stateless and
reads/writes the shared store, so any instance can serve any request.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

from app.adapters.fixtures import FIXTURES_DIR, load_scenario
from app.config import load_slo
from app.service import Conflict, IncidentService, NotFound
from app.core.lifecycle import InvalidTransition

app = FastAPI(title="CHA-BAGAN OPS AI", version="0.1.0")
svc = IncidentService()
UI_DIR = Path(__file__).resolve().parents[1] / "ui"

SCENARIOS = list("ABCDEFGH")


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
def list_incidents(status: str | None = None, severity: str | None = None, service: str | None = None):
    return svc.list(status=status, severity=severity, service=service)


@app.get("/incidents/{iid}")
def get_incident(iid: str):
    inc = svc.get(iid)
    if inc is None:
        raise NotFound("incident", iid)
    inc = dict(inc)
    inc["history"] = svc.history(iid)
    return inc


@app.post("/ingest/{scenario}")
def ingest(scenario: str):
    if scenario not in SCENARIOS:
        raise NotFound("scenario", scenario)
    return svc.ingest(scenario)


@app.post("/incidents/{iid}/approvals")
def approvals(iid: str, body: dict[str, Any] = Body(default={})):
    decision = body.get("decision", "approve")
    actor = body.get("actor", "operator")
    if decision == "approve":
        return svc.approve(iid, actor=actor)
    if decision == "reject":
        return svc.reject(iid, actor=actor, reason=body.get("reason", "rejected"))
    raise Conflict("bad decision", "decision must be 'approve' or 'reject'")


@app.post("/incidents/{iid}/actions")
def actions(iid: str, body: dict[str, Any] = Body(default={})):
    key = body.get("idempotency_key")
    if not key:
        return _error("INVALID", 422, "idempotency_key is required",
                      "every write action must carry an idempotency key (R5/R16)")
    return svc.execute(iid, idempotency_key=key, actor=body.get("actor", "operator"))


@app.post("/incidents/{iid}/verification")
def verification(iid: str):
    return svc.verify(iid)


@app.post("/incidents/{iid}/closure")
def closure(iid: str, body: dict[str, Any] = Body(default={})):
    return svc.close(iid, actor=body.get("actor", "operator"))


@app.get("/history/{entity_id}")
def history(entity_id: str):
    return svc.history(entity_id)


@app.post("/reset")
def reset():
    svc.store.reset()
    return {"status": "reset"}


# ---- operator UI ----
@app.get("/", response_class=HTMLResponse)
def ui():
    index = UI_DIR / "index.html"
    if index.exists():
        return index.read_text(encoding="utf-8")
    return "<h1>CHA-BAGAN OPS AI</h1><p>UI not found.</p>"
