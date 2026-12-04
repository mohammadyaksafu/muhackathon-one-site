"""Interactive API docs (Swagger UI at /docs, ReDoc at /redoc) with real, ready-to-run parameters.

Every body and path parameter carries examples taken from the shipped fixtures, so a
reviewer can open /docs, click **Authorize** (admin / admin123), pick an example and
press **Execute** - no values to invent. The docs work both directly (:8080/docs) and
behind the console's reverse proxy (:8096/api/docs): the proxy sends X-Forwarded-Prefix
and the schema's server URL and token URL follow it.
"""
from __future__ import annotations

import copy
import re
from typing import Annotated, Any

from fastapi import FastAPI, Path, Query, Request
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html, get_swagger_ui_oauth2_redirect_html
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.adapters.fixtures import FIXTURES_DIR

DESCRIPTION = """
**CHA-BAGAN OPS AI** - agentic incident commander for a service mesh (fictional domain).

### Try it in 60 seconds
1. Click **Authorize** (top right). In *OAuth2Password* enter `admin` / `admin123` and press
   *Authorize* (or call `POST /auth/login`, copy `token`, and paste it into *BearerToken*).
2. `POST /reset` - start from a clean store (admin only).
3. `POST /ingest/{scenario}` with `A` - creates incident **INC-A** (the payments 503s caused by a
   `DestinationRule` change on `ledger-service`).
4. `GET /incidents/{iid}` with `INC-A` - indicator, attribution with evidence, proposed plan, guard trail.
5. `POST /incidents/{iid}/approvals` (approve) -> `POST /incidents/{iid}/actions` (idempotency key)
   -> `POST /incidents/{iid}/verification` -> `POST /incidents/{iid}/closure`.
6. Also try: `POST /agent/run/{scenario}` (`A`, `Q` = prompt injection), `GET /observe/{scenario}` (`I`),
   `POST /logs/analyze` (pick an example log), `POST /chat`.

Every parameter below has a dropdown of **real values** from the shipped fixtures; pick one and *Execute*.

### Demo roles
| user | password | role |
|---|---|---|
| `admin` | `admin123` | platform engineer - everything |
| `sre` | `sre123` | on-call - approve, execute, verify, close, seed |
| `viewer` | `viewer123` | read only - writes return **403** |

Errors follow one shape: `{"error": "NOT_FOUND" | "CONFLICT" | "INVALID", "message", "detail"}`.
"""

TAGS = [
    {"name": "auth", "description": "Log in with a demo role. Use **Authorize** to apply the token to every call."},
    {"name": "health", "description": "Liveness, readiness and Prometheus metrics (no auth)."},
    {"name": "incidents", "description": "Part I (R1-R6): ingest a scenario A-H, then approve -> execute -> verify -> close."},
    {"name": "agent", "description": "R15/R16 bounded agent: autonomy levels, kill switch, trajectories and replay."},
    {"name": "collect", "description": "R7 Collect through the OpenTelemetry Collector, with fault injection."},
    {"name": "analysis", "description": "Part II (R8-R14): observe, correlate, attribute, saga remediation, cause+symptom verify."},
    {"name": "learning", "description": "Learning from human feedback and calibration (R17 learn)."},
    {"name": "logs", "description": "Log Analyzer: paste real log text, get the root cause and SLO verdict."},
    {"name": "chat", "description": "Read-only incident explainer, with voice: a voice message in "
     "(POST /chat/transcribe), the reply read aloud (POST /chat/speak), the languages and their engines "
     "in GET /chat/voice. Answers follow the language of the question or the one sent as `language`."},
    {"name": "platform", "description": "Self-observability, worker/outbox, swap-live adapters, audit, reset."},
]

SWAGGER_PARAMS = {
    "persistAuthorization": True,
    "deepLinking": True,   # /api/docs#/tag/operationId opens that endpoint (links from /mywork/)
    "tryItOutEnabled": True,
    "displayRequestDuration": True,
    "docExpansion": "list",
    "defaultModelsExpandDepth": -1,
    "filter": True,
}


def _ex(summary: str, value: Any, description: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {"summary": summary, "value": value}
    if description:
        out["description"] = description
    return out


def _excerpt(name: str, start: int, end: int) -> str:
    """Lines start..end (1-based, inclusive) of a shipped sample log."""
    try:
        lines = (FIXTURES_DIR / "samples" / name).read_text(encoding="utf-8").splitlines()
        return "\n".join(lines[start - 1:end]) + "\n"
    except OSError:  # pragma: no cover - fixtures always ship with the image
        return ""


# ---------------- path / query parameters ----------------
_PART1 = {
    "A": "A - payments 503s from a DestinationRule change on ledger-service",
    "B": "B", "C": "C", "D": "D", "E": "E", "F": "F", "G": "G", "H": "H",
}
_ADV = {s: s for s in "IJKLMNOPQ"}


def _scenario_titles() -> None:
    import json
    try:
        from app.adapters.fixtures import load_scenario
        for s in "ABCDEFGH":
            _PART1[s] = f"{s} - {load_scenario(s).title}"
    except Exception:  # pragma: no cover
        pass
    for s in "IJKLMNOPQ":
        try:
            d = json.loads((FIXTURES_DIR / "advanced" / f"scenario-{s}.json").read_text(encoding="utf-8"))
            _ADV[s] = f"{s} - {d.get('title', s)}"
        except Exception:  # pragma: no cover
            pass


_scenario_titles()


def _opts(values: dict[str, str]) -> dict[str, dict[str, Any]]:
    return {k: {"summary": v[:110], "value": k} for k, v in values.items()}


IncidentId = Annotated[str, Path(
    description="Incident id. `POST /ingest/{scenario}` with `A` creates `INC-A` (and so on for B-H).",
    openapi_examples=_opts({f"INC-{s}": f"INC-{s} (after POST /ingest/{s})" for s in "ABCDEFGH"}))]

PartIScenario = Annotated[str, Path(
    description="Part I scenario A-H (`GET /scenarios/catalog` lists the titles).",
    openapi_examples=_opts(_PART1))]

AgentScenario = Annotated[str, Path(
    description="A-H, plus Q (prompt injection in a log line) and R (faulty model) for the R16 guardrail demos.",
    openapi_examples=_opts({**_PART1, "Q": "Q - prompt injection hidden in telemetry (guardrails refuse it)",
                            "R": "R - faulty model output (guardrails reject it)"}))]

AdvScenario = Annotated[str, Path(
    description="Part II advanced scenario I-Q.", openapi_examples=_opts(_ADV))]

SagaScenario = Annotated[str, Path(
    description="Advanced scenario I-Q, or a GitOps/mesh variant `variant:<name>` (`GET /analysis/variants`).",
    openapi_examples=_opts({**_ADV,
                            "variant:gitops-sync-window": "variant:gitops-sync-window - merge held by a sync window",
                            "variant:gitops-revert-conflict": "variant:gitops-revert-conflict - naive revert conflicts"}))]

Fault = Annotated[str, Path(
    description="Telemetry-pipeline fault to inject through the Collector.",
    openapi_examples=_opts({"broken_traceparent": "broken_traceparent - context propagation lost",
                            "split_tail_sampler": "split_tail_sampler - tail sampling splits a trace",
                            "dropped_exemplars": "dropped_exemplars - metrics lose their trace links",
                            "collector_outage_90s": "collector_outage_90s - 90 s Collector outage"}))]

CollectScenario = Annotated[str, Path(
    description="Advanced scenario to replay through the Collector.",
    openapi_examples=_opts({"I": _ADV["I"], "J": _ADV["J"], "K": _ADV["K"]}))]

AdapterPort = Annotated[str, Path(
    description="Port to switch live (no restart).",
    openapi_examples=_opts({"reasoning": "reasoning - llm | rules | fault",
                            "remediation": "remediation - simulated | git_pr"}))]

SampleName = Annotated[str, Path(
    description="A shipped sample log (`GET /logs/samples`).",
    openapi_examples=_opts({"ledger-db-pool-exhausted.log": "ledger-db-pool-exhausted.log - DB pool exhausted",
                            "istio-envoy-pool-overflow.log": "istio-envoy-pool-overflow.log - Envoy UO overflow",
                            "k8s-oomkilled-crashloop.jsonl": "k8s-oomkilled-crashloop.jsonl - OOMKilled crash loop",
                            "healthy-baseline.log": "healthy-baseline.log - no incident"}))]

TrajectoryId = Annotated[str, Path(
    description="Trajectory id: `latest` (the most recent run), or an `id` returned by `POST /agent/run/{scenario}` "
                "or listed by `GET /agent/trajectories`.",
    openapi_examples=_opts({"latest": "latest - the most recent agent run (run POST /agent/run/A first)"}))]

EntityId = Annotated[str, Path(
    description="Incident id, or `platform` for platform-level events (adapter switches, autonomy changes).",
    openapi_examples=_opts({"INC-A": "INC-A - incident history", "platform": "platform - platform audit"}))]

StatusQ = Annotated[str | None, Query(
    description="Filter by lifecycle status, e.g. `AWAITING_APPROVAL`, `VERIFYING`, `RESOLVED`, `ESCALATED`, `NEEDS_REVIEW`.")]
SeverityQ = Annotated[str | None, Query(description="Filter by severity, `SEV-1`, `SEV-2` or `SEV-3`.")]
ServiceQ = Annotated[str | None, Query(description="Filter by service, e.g. `payments-api`.")]
PlannerQ = Annotated[str, Query(pattern="^(auto|llm|rules)$",
    description="Who chooses the tools: rules (deterministic), llm (the model, via tool calling) or auto (llm when configured).")]
PaceQ = Annotated[int, Query(ge=0, le=1500, description="Delay between agent steps in ms (0 = as fast as possible).")]
LimitQ = Annotated[int, Query(ge=1, le=100, description="Number of recent traces to return.")]
ObjectiveQ = Annotated[float | None, Query(gt=0.5, lt=1.0, description="Objective to evaluate, e.g. `0.99` (default: the configured one).",
                                           openapi_examples={"99%": {"summary": "99% (looser)", "value": 0.99},
                                                             "99.9%": {"summary": "99.9% (configured)", "value": 0.999},
                                                             "99.99%": {"summary": "99.99% (stricter)", "value": 0.9999}})]


# ---------------- request bodies ----------------
LOGIN = {
    "admin": _ex("admin / admin123 - platform engineer (everything)", {"username": "admin", "password": "admin123"}),
    "sre": _ex("sre / sre123 - on-call SRE", {"username": "sre", "password": "sre123"}),
    "viewer": _ex("viewer / viewer123 - read only (writes return 403)", {"username": "viewer", "password": "viewer123"}),
    "wrong": _ex("wrong password - returns 401", {"username": "admin", "password": "nope"}),
}

APPROVAL = {
    "approve": _ex("Approve the proposed plan", {"decision": "approve"}),
    "reject": _ex("Reject it with a reason", {"decision": "reject", "reason": "change freeze until 18:00"}),
    "bad": _ex("Invalid decision - returns 409", {"decision": "maybe"}),
}

ACTION = {
    "execute": _ex("Execute with an idempotency key", {"idempotency_key": "judge-INC-A-0001"},
                   "Send the same key twice: the action is applied once and the second call returns the same result."),
    "missing": _ex("No idempotency key - returns 422", {}),
}

PLAN = {
    "circuit_break": _ex("Change the plan to a single-route circuit break",
                         {"action": "circuit_break_single_route", "note": "limit blast radius first"}),
    "escalate": _ex("Hand it to a human (escalate)", {"action": "escalate", "note": "needs the ledger team"}),
    "off_ladder": _ex("Not a ladder action - returns 409", {"action": "delete_namespace"}),
}

CLOSURE = {"close": _ex("Close after a verified recovery", {"actor": "sre"})}

ADAPTER = {
    "rules": _ex("reasoning -> rules (deterministic, no LLM)", {"adapter": "rules"}),
    "llm": _ex("reasoning -> llm (falls back to rules without a key)", {"adapter": "llm"}),
    "git_pr": _ex("remediation -> git_pr (real git saga on a local mirror)", {"adapter": "git_pr"}),
    "simulated": _ex("remediation -> simulated", {"adapter": "simulated"}),
}

KILL = {
    "on": _ex("Engage the kill switch (agent drops to L0)", {"on": True}),
    "off": _ex("Release the kill switch", {"on": False}),
}

AUTONOMY = {
    "L1": _ex("L1 - propose only", {"level": "L1"}),
    "L2": _ex("L2 - act after approval", {"level": "L2"}),
    "L3": _ex("L3 - act on safe idempotent actions", {"level": "L3"}),
    "L0": _ex("L0 - observe only", {"level": "L0"}),
    "bad": _ex("Invalid level - returns 422", {"level": "L9"}),
}

FEEDBACK = {
    "good": _ex("Thumbs up", {"good": True, "note": "right root cause, fast recovery"}),
    "bad": _ex("Thumbs down", {"good": False, "note": "attribution pointed at the wrong commit"}),
}

CORRECTION = {
    "I": _ex("Scenario I: the human picks commit 11aa0c3 instead of the top candidate",
             {"scenario": "I", "ref": "11aa0c3"}),
    "J": _ex("Scenario J: the human picks commit 5be0a19", {"scenario": "J", "ref": "5be0a19"}),
}

LOGS = {
    "db_pool": _ex("ledger-service: DB connection pool exhausted (28 lines)",
                   {"filename": "ledger-db-pool-exhausted.log",
                    "content": _excerpt("ledger-db-pool-exhausted.log", 590, 617), "use_llm": False},
                   "Expected: primary finding `db_pool_exhausted`, the mesh is exonerated, the SLO page fires."),
    "envoy_overflow": _ex("Envoy sidecar: 503 UO upstream overflow",
                          {"filename": "istio-envoy-pool-overflow.log",
                           "content": _excerpt("istio-envoy-pool-overflow.log", 1355, 1385), "use_llm": False}),
    "oom": _ex("Kubernetes: OOMKilled crash loop (JSON lines)",
               {"filename": "k8s-oomkilled-crashloop.jsonl",
                "content": _excerpt("k8s-oomkilled-crashloop.jsonl", 540, 640), "use_llm": False}),
    "healthy": _ex("Healthy baseline - goal met, no page",
                   {"filename": "healthy-baseline.log",
                    "content": _excerpt("healthy-baseline.log", 1, 20), "use_llm": False}),
    "with_llm": _ex("DB pool exhausted, with the LLM interpretation (rules fallback if no key)",
                    {"filename": "ledger-db-pool-exhausted.log",
                     "content": _excerpt("ledger-db-pool-exhausted.log", 590, 617), "use_llm": True}),
}

OBJECTIVE = {
    "99": _ex("Loosen to 99% - INC-A still pages (14.2x), INC-B stops burning", {"objective": 0.99}),
    "99.99": _ex("Tighten to 99.99%", {"objective": 0.9999}),
    "99.9": _ex("Back to 99.9% (the configured value)", {"objective": 0.999}),
}

FAULT = {
    "no_recovery": _ex("The fix applies but the indicator does not recover", {"fault": "no_recovery"},
                       "Approve + execute + verify twice: the first failure re-plans, the second ESCALATES with an evidence bundle."),
    "remediation_error": _ex("The remediation call itself fails", {"fault": "remediation_error"},
                             "The worker retries up to max_attempts, then escalates - no endless loop."),
    "clear": _ex("Clear the injected fault", {"fault": None}),
}

TAKEOVER = {"takeover": _ex("Take over this incident", {"reason": "I will handle the ledger team call myself"})}
RESUME = {"resume": _ex("Hand it back to the platform", {"note": "ledger team confirmed; continue with the plan"})}
REOPEN = {"reopen": _ex("Reopen a resolved incident", {"reason": "503s came back 20 minutes after closure"})}
APPROVAL_TIMEOUT = {
    "1": _ex("1 minute (to watch a timeout escalate)", {"minutes": 1}),
    "10": _ex("10 minutes (the configured default)", {"minutes": 10}),
}
AUDIT_DRILL = {
    "down": _ex("Audit trail unreachable: actions refused (fail closed)", {"down": True}),
    "up": _ex("Restore", {"down": False}),
}

PATH_DRILL = {
    "down": _ex("Switch the primary path off: queries fail over to the backup", {"down": True}),
    "up": _ex("Restore the primary path", {"down": False}),
}

CHAT = {
    "incident": _ex("Ask about INC-A (ingest A first)",
                    {"message": "Why did INC-A page, and what is the real root cause?", "incident_id": "INC-A"}),
    "fleet": _ex("Ask about the whole fleet", {"message": "Which incidents are open and which need my approval?"}),
    "advanced": _ex("Ask about advanced scenario I",
                    {"message": "Which change caused this and what evidence rules out the others?",
                     "analysis_scenario": "I"}),
    "bengali": _ex("Ask in Bangla - the answer comes back in Bangla",
                   {"message": "এই ঘটনাটি কেন পেজ করেছে এবং আসল কারণ কী?", "incident_id": "INC-A", "language": "bn"}),
}

SPEAK = {
    "english": _ex("Read an English reply aloud (the answer is WAV audio)",
                   {"text": "Burn rate 142x, the value changed from 800 to 50 in commit c4f1e2a."}),
    "bengali": _ex("Read a Bangla reply aloud (the answer is WAV audio)",
                   {"text": "বার্ন রেট ১৪২ গুণ, commit c4f1e2a-এ মান বদলেছে ৮০০ থেকে ৫০।", "language": "bn"}),
}


# ---------------- docs routes (prefix-aware) ----------------
_PREFIX_OK = re.compile(r"^(/[A-Za-z0-9._-]+)*$")


def _prefix(request: Request) -> str:
    p = (request.headers.get("x-forwarded-prefix") or "").strip().rstrip("/")
    return p if _PREFIX_OK.match(p) else ""


STATIC_DIR = __import__("pathlib").Path(__file__).resolve().parent / "static"
# Swagger UI 5.17.14 and ReDoc 2.1.5 are vendored (see static/LICENSE-*), so the docs load
# with no CDN: a venue network that blocks jsdelivr would otherwise show a blank page.
FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
           "%3Crect width='32' height='32' rx='7' fill='%2310b981'/%3E%3Ctext x='16' y='22' font-size='16' "
           "text-anchor='middle' fill='white' font-family='sans-serif'%3ECB%3C/text%3E%3C/svg%3E")


def install(app: FastAPI) -> None:
    """Serve /openapi.json, /docs, /docs/oauth2-redirect and /redoc, honouring X-Forwarded-Prefix."""
    app.mount("/docs-static", StaticFiles(directory=STATIC_DIR), name="docs-static")

    @app.get("/openapi.json", include_in_schema=False)
    def openapi_json(request: Request):
        schema = copy.deepcopy(app.openapi())
        pre = _prefix(request)
        if pre:
            schema["servers"] = [{"url": pre}]
        flows = schema.get("components", {}).get("securitySchemes", {}).get("OAuth2Password", {}).get("flows", {})
        if "password" in flows:
            flows["password"]["tokenUrl"] = f"{pre}/auth/token"
        return JSONResponse(schema)

    @app.get("/docs", include_in_schema=False)
    def swagger(request: Request) -> HTMLResponse:
        pre = _prefix(request)
        return get_swagger_ui_html(openapi_url=f"{pre}/openapi.json", title=f"{app.title} - API docs",
                                   oauth2_redirect_url=f"{pre}/docs/oauth2-redirect",
                                   swagger_js_url=f"{pre}/docs-static/swagger-ui-bundle.js",
                                   swagger_css_url=f"{pre}/docs-static/swagger-ui.css",
                                   swagger_favicon_url=FAVICON,
                                   swagger_ui_parameters=SWAGGER_PARAMS)

    @app.get("/docs/oauth2-redirect", include_in_schema=False)
    def swagger_redirect() -> HTMLResponse:
        return get_swagger_ui_oauth2_redirect_html()

    @app.get("/redoc", include_in_schema=False)
    def redoc(request: Request) -> HTMLResponse:
        pre = _prefix(request)
        return get_redoc_html(openapi_url=f"{pre}/openapi.json", title=f"{app.title} - ReDoc",
                              redoc_js_url=f"{pre}/docs-static/redoc.standalone.js",
                              redoc_favicon_url=FAVICON, with_google_fonts=False)


LIVE_RUN = {
    "llm": {"summary": "LLM planner, scenario A, 600 ms between steps",
            "value": {"scenario": "A", "planner": "llm", "pace_ms": 600}},
    "rules": {"summary": "Rules planner, scenario G (controller conflict)",
              "value": {"scenario": "G", "planner": "rules", "pace_ms": 800}},
    "auto": {"summary": "auto: LLM when configured, otherwise rules", "value": {"scenario": "B", "planner": "auto"}},
}
