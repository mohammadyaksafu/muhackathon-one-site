# 04 · Data, Fixtures and API

Source: Sections 8, 10, 11, 12; Appendix A. **Field names are examples, not a mandated schema — preserve their meaning.**

## 1. Record shapes (Section 10)

| Record | Fields |
|--------|--------|
| Request observation | `id, timestamp, route, service, outcome, attempt_number, is_canary, mesh_rejected, latency_ms` |
| Metric series | `id, name, labels, window_start, window_end, value` |
| Log line | `id, timestamp, service, level, message, trace_id` |
| Trace span | `id, trace_id, span_id, parent_span_id, service, span_kind, status_code, attributes` |
| Config revision | `id, repository, path, object_kind, object_name, field, previous_value, current_value, commit_sha, author, committed_at, message, is_emergency` |
| SLO | `id, service, objective, window_days, exclusions, page_burn_rate, page_windows` |
| Incident | `id, summary, severity, severity_reason, status, attributed_cause, blast_radius, error_budget_consumed, error_budget_remaining` |
| Remediation plan | `id, incident_id, actions, ladder_level, idempotency_class, reversibility, blast_radius, requires_approval, approval_state` |
| History event | `id, entity_id, event_type, actor, timestamp, note` |

### Worked example — the config revision that started it (Section 10)
```json
{
  "id": "CFG-014",
  "repository": "infra/mesh",
  "path": "destinationrules/ledger-service.yaml",
  "object_kind": "DestinationRule",
  "object_name": "ledger-service",
  "field": "trafficPolicy.connectionPool.tcp.maxConnections",
  "previous_value": "200",
  "current_value": "20",
  "commit_sha": "a41f9c2",
  "author": "farhana.akter@kolapata.example",
  "committed_at": "2026-12-03T02:01:00+06:00",
  "message": "hotfix: cap ledger upstream connections during freeze",
  "is_emergency": false
}
```
> `is_emergency` is **false** because the declared emergency pattern is `EMERGENCY-` prefixed commit messages; the word "hotfix" is a **hint about intent, not a verified fact** — the platform treats it as evidence and says which reading it took (this is exactly the Decision 3 ambiguity). **[ERRATA #3]** the same commit also lowered `http1MaxPendingRequests`, which is why 503s (not just queueing) appear.

## 2. Fixture format (Appendix A)

Fixtures live in a `fixtures/` directory. Every scenario covers the same 5-minute window **2026-12-03T02:00:00+06:00 → 02:05:00+06:00** at a steady **100 requests/second** (so the Appendix C arithmetic holds). All timestamps are BST.

**Shipped (compact) form** — columns declared once, each observation an array:
```json
{
  "columns": ["timestamp", "route", "service", "outcome",
              "attempt_number", "is_canary", "mesh_rejected", "latency_ms"],
  "rows": [[0, "/v1/payments/charge", "payments-api", "success", 1, false, false, 52]]
}
```
Two conventions declared in the file under `notes`:
- **`id` is derived, not stored** — `REQ-` + the row's 1-based position, zero-padded to 5 (row 1 = `REQ-00001`).
- **`timestamp` is an offset** — integer seconds after `window.start`, not an absolute time (row 0 = window start).

Reconstruct the named-field form (~10 lines):
```python
import json
with open("fixtures/scenario-A.compact.json", encoding="utf-8") as fh:
    data = json.load(fh)
columns = data["request_observations"]["columns"]
observations = [
    dict(zip(columns, row), id=f"REQ-{n:05d}")
    for n, row in enumerate(data["request_observations"]["rows"], start=1)
]
```
> Only **request observations** are columnar (they number in the tens of thousands). Metric series, log lines, trace spans and config revisions are stored as named-field objects.

### Fixture package contents (A.1, A.3)
- `fixtures/index.json` — scenario list: id, title, file name, which requirements/decisions each exercises, record counts.
- `fixtures/scenario-A.compact.json … scenario-H.compact.json` — one per baseline scenario.
- `fixtures/advanced/`, `fixtures/advanced/variants/` — advanced scenarios I–R.
- `fixtures/agentic/llm-faults.json` — malformed model outputs for Scenario R.
- `fixtures/corrected/` — the errata-corrected readings (Part II checks use these).
- `make_fixtures.py` — ships alongside; writes verbose `scenario-A.json…H.json` and regenerates the compact files (the script to run to change a window, rate or scenario).

**Record counts (A.3):** A 30,000 req / 8 metric / 3 log / 5 span / 2 cfg · B 30,000/8/1/2/1 · C 30,000/5/1/1/1 · D **32,400**/5/1/2/1 · E 30,000/6/1/1/0 · F 30,000/3/1/2/2 · G 30,000/4/2/2/1 · H 30,000/5/2/2/1.

> ⚠️ **These fixtures are NOT in our folder — only the PDF is.** We must author `make_fixtures.py` and generate every fixture to the above spec. See [`08-GAPS-RISKS-DECISIONS.md`](08-GAPS-RISKS-DECISIONS.md) §1.

## 3. The numbers to reproduce (Appendices A.4, C; Errata)

- Scenario A: `http_requests_total = 30,000`, `http_requests_errors_total = 4,260` → **14.2%** from the metric path **and** the request path. Burn rate `0.142 / 0.001 = 142×`.
- **[ERRATA #1]** edge/user-visible rate once canary+stable combined is **0.7%** → **edge burn 0.7×** (below the 14.4× page threshold).
- Scenario B: `4,080` of 30,000 carry `is_canary: true` and all failed. Edge indicator (canary excluded) = **0.7%** (≈7× burn, does not page); raw count reads 14.2% and would page.
- Scenario C: `9,000` carry `mesh_rejected: true` (limiter), status `429`, `envoy_http_local_rate_limited` — separate from application failures.
- Scenario D: failed attempts carry `attempt_number` 2 and 3; user-visible rate **4%**, internal attempt rate **12%**, amplification factor **3**. **[ERRATA #4]** failed attempts **3,600/32,400 = 11.1%**; load amplification total ÷ (total−retry) ≈ **1.08×**.
- Appendix C: 30-day budget ≈ 259,200 failed of 259.2M; 5-min window ≈ 30,000 requests; 14.2% ≈ 4,260 failed = **1.64%** of the 30-day budget consumed in 5 minutes = **~142×** the correct burn. `burn = observed / (1−objective) = 0.142/0.001 = 142`.

## 4. Mesh & GitOps signals to recognise (Appendix B)

| Signal | Meaning |
|--------|---------|
| `upstream_cx_overflow` | Upstream refused a connection — configured connection-pool limit reached |
| `upstream_rq_pending_overflow` | Request rejected — pending-request limit reached. **[ERRATA #2]** often the **first** signal of a `maxConnections` collapse; a **leading indicator of the same root cause**, not a separate failure |
| `upstream_rq_retry_overflow` | A retry refused — retry limit reached |
| `upstream_cx_pool_overflow` | Circuit breaker tripped — a **downstream symptom** of pool exhaustion, not its cause |
| `upstream_rq_retry / upstream_rq_total` | Retried attempts over total — their ratio is the **amplification factor** |
| `x-envoy-ratelimited` | Mesh's local limiter shed this request — **not** an application failure |
| `outlier_detection.ejections_active` | Hosts ejected by the mesh's outlier detection |
| `PeerAuthentication mode PERMISSIVE` | Traffic may travel without mTLS; not used by any baseline scenario (recognise if you add one) |
| GitOps self-heal enabled | The controller reverts any out-of-band change to that object |

## 5. API reference (Section 11) — proposed; equivalent internal functions acceptable

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/services` | Service directory, owning team, edge-path membership |
| GET | `/slo` | Each service's objective, window, exclusion rules, page threshold |
| GET | `/observations` | Request observations, metric series, log lines, spans for a window |
| GET | `/incidents` | List incidents; filters: severity, status, service |
| GET | `/incidents/{id}` | Indicator, attribution, evidence, blast radius, plan, history |
| POST | `/incidents/{id}/attribution` | Confirm an attributed cause, or decline + request review |
| PATCH | `/incidents/{id}` | Change severity with a reason, or move an incident back to review |
| POST | `/incidents/{id}/plans` | Create a remediation plan from the recovery ladder |
| POST | `/incidents/{id}/approvals` | Approve, reject or escalate a plan or single action |
| POST | `/incidents/{id}/actions` | Execute an approved action; **idempotent on replay** |
| POST | `/incidents/{id}/verification` | Record a verified recovery, or return the incident to planning |
| POST | `/incidents/{id}/closure` | Close; state recovery + budget consumed; **refuses if no verification recorded** |
| GET | `/revisions` | Config revisions for a repository path, with author + message |
| GET | `/history/{entity_id}` | Decision history for an incident, plan or action |
| GET | `/healthz`, `/readyz` | (R17) liveness + readiness reflecting **dependency** state |

> Exact HTTP codes/routes are **not scored**; the observable workflow and handling of invalid actions are. AI may run sync or async; if async, keep the stored observation visible and let the client poll (WebSockets/SSE optional).

### Worked bodies (Section 12)
Attribution that **succeeds** — names object/field/old/new/commit, actor, and `ruled_out` alternatives:
```json
POST /incidents/INC-004/attribution
{ "object_kind":"DestinationRule", "object_name":"ledger-service",
  "field":"trafficPolicy.connectionPool.tcp.maxConnections",
  "previous_value":"200", "current_value":"20", "change_event":"a41f9c2",
  "actor":"sre-demo",
  "ruled_out":[ "ledger-service pod failure: all 8 replicas Ready, no restarts in window",
                "client-side timeout: p99 latency 380ms, no deadline breach in traces" ] }
```
Action that **fails** — requires approval **and** targets a recent human change:
```json
POST /incidents/INC-004/actions
{ "plan_id":"PLAN-009", "action_id":"ACT-003", "action":"roll_back",
  "target":"DestinationRule/ledger-service", "actor":"auto-agent",
  "idempotency_key":"revert-ledger-maxconn" }
```

## 6. Error contract (Section 12)

| Situation | Example status | Response must |
|-----------|----------------|---------------|
| Empty/invalid input | 400 / 422 | Explain which field needs correction |
| Unknown service/object/revision/incident | 404 | State the record was not found; **do not substitute a valid id** |
| Caller not permitted | 403 | State the permission required and who holds it |
| Approval missing | 409 | Explain approval missing, name the approver role, retain prior state |
| Invalid transition from current status | 409 | Explain the conflict, name current status, retain prior state |
| Target changed by a human too recently | 409 | Name the human, time of change, state the incident is left in; offer review |
| Closure attempted with no verification | 409 | State a verification must be recorded first |
| Replay of an already-applied idempotent action | 200 | Return the original outcome + record the replay; **do not apply the side effect twice** |
| AI/telemetry source unavailable | 503 | Preserve input, show manual-review options |

**The three 409s are different failures with different remedies** — a caller must be told **which** (missing approval / wrong current status / recent human change). Error body: `{ "error":"<CODE>", "message":"<human readable>", "detail":"<what the caller can act on>" }`.

**Validation order (Section 12):** field presence+type → identifier resolution → **idempotency** → authorisation+approval → state preconditions. Idempotency is checked **before** the state precondition, so a replay of an already-applied action returns the original outcome even if the incident has since moved to VERIFYING/RESOLVED.

---

Next: [`05-TECH-STACK.md`](05-TECH-STACK.md).
