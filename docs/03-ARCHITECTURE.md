# 03 · Architecture

Source: Sections 14, 19, 20; Figures 6–11. The statement **mandates** a style and a set of patterns (Section 19), so these are requirements, not choices.

## 1. Style — Hexagonal (Ports & Adapters) [MANDATORY, Section 19]

The **domain core** holds: SLO arithmetic, exclusions, attribution, the safety chain, guardrails, the lifecycle, and the audit model. The core **imports no framework** — no HTTP server, no DB driver, no LLM SDK, no Kubernetes client. An **architecture test fails the build if the core imports an adapter.**

```
            DRIVING ADAPTERS                 DOMAIN CORE                 DRIVEN ADAPTERS
          (primary / inbound)              (pure, no deps)            (secondary / outbound)

   ┌───────────────────────┐        ┌────────────────────────┐     ┌──────────────────────────┐
   │ REST/RPC API (R17)     │──┐     │  SLO arithmetic         │  ┌──│ MetricsQuery  → Prom/fix   │
   │ Operator UI            │  │     │  Exclusion engine       │  │  │ LogQuery      → Loki/fix   │
   │ IncidentCommand port   │  ├────▶│  Attribution engine     │──┤  │ TraceQuery    → Tempo/fix  │
   └───────────────────────┘  │     │  Blast radius/severity  │  │  │ ChangeEvent   → Git/GitOps │
                               │     │  Safety chain (guard)   │  │  │                 /k8s/flags │
   ┌───────────────────────┐  │     │  Recovery ladder        │  │  │ Remediation   → Git-PR/sim │
   │ Agent loop (R15)       │──┘     │  Lifecycle state machine│  │  │ Reasoning     → LLM/rules/ │
   │ (bounded, via tools)   │        │  Audit / event model    │  │  │                 fault      │
   └───────────────────────┘        └────────────────────────┘  │  │ Notification  → UI/stdout  │
                                                                 ├──│ AuditStore    → Postgres   │
                                                                 └──│ Clock         → system/fix │
                                                                    └──────────────────────────┘
```

### Ports (Section 19)
**Driven (the core calls out):** `MetricsQuery`, `LogQuery`, `TraceQuery`, `ChangeEvent`, `Remediation`, `Reasoning`, `Notification`, `AuditStore`, `Clock`.
**Driving (the world calls in):** `IncidentCommand` (API and UI).

### Adapters required per port (Section 19)
- Each **telemetry port** (`MetricsQuery`, `LogQuery`, `TraceQuery`) ships **a fixture adapter** (replays Appendix A compact JSON) **and one live adapter** (free, local: Prometheus/Loki/Tempo via PromQL/LogQL/TraceQL).
- `ChangeEvent` ships adapters for the **four change sources**: Git, GitOps, Kubernetes audit, feature flags.
- `Reasoning` ships **three**: an **LLM adapter**, a **deterministic rules adapter**, and a **fault adapter** that replays `fixtures/agentic/llm-faults.json` (for Scenario R).
- `Remediation` ships **two**: a **simulated-cluster adapter** and a **Git pull-request adapter** (the R11 Saga).
- `Clock` ships a **system** adapter and a **fixture** adapter (deterministic replay, frozen window `2026-12-03T02:00–02:05+06:00`).

### Swap-live requirement
During judging, switch one port from its fixture adapter to its live adapter **by configuration only** and run the same incident (Section 19 "Swap live").

## 2. Mandatory design patterns (Section 19 table)

| Pattern | Used for | What it buys us / what judges check |
|---------|----------|-------------------------------------|
| **Pipes & Filters** | The eight-stage chain | Typed stage inputs/outputs; any stage can end the chain with a recorded reason |
| **Strategy + Specification** | Exclusions, budgeting method, ladder policy, autonomy level | Composable rules chosen by config, each explaining itself ("removed 4,242 requests: rollout == canary") |
| **Chain of Responsibility** | The **safety gate** (Figure 10): human-recency → emergency → self-heal ownership → sync window → idempotency → blast radius → autonomy level → approval | Each refusal names the guard; a new guard needs no change to existing ones |
| **State** | Section 9 lifecycle | Invalid transitions impossible by construction |
| **Command + Saga** | Actions & multi-step remediation (R11) | Idempotency key, precondition, execute, undo; compensations run in reverse on failure |
| **Transactional Outbox** | Action dispatch + notifications | State change + dispatch in one transaction; never lost or duplicated (supports R17 shared store) |
| **Event Sourcing + CQRS** | History, audit, agent trajectories | State + trajectories rebuilt from the event stream; dashboards are projections |
| **Anti-Corruption Layer** | Telemetry + model output | Old/new attribute names, vendor formats and raw model text translated + validated **at the boundary only** |
| **Circuit Breaker, Bulkhead, Retry Budget** | Every outbound adapter | An LLM/Collector outage opens a breaker and falls back to rules without blocking other adapters |
| **Observer / Domain Events** | Stage completion, state changes, human decisions | UI, audit store, notifier subscribe; **no stage calls the UI directly** |

## 3. The safety chain (Figure 10, Chain of Responsibility) [core of R4/R5/R16]

Every proposed action passes, in order. The **first** guard that refuses stops it and records a named refusal:

```
proposed action
   │
   ▼  human-recency guard      → target changed by a human < 30 min ago?           → HOLD (recent human change)
   ▼  emergency guard          → commit matches declared EMERGENCY- pattern?       → HOLD (emergency change)
   ▼  self-heal ownership guard→ a GitOps self-heal controller owns this object?   → HOLD (controller conflict)
   ▼  sync-window guard        → inside a sync window that will revert us?          → HOLD (sync window)
   ▼  idempotency guard        → action non-idempotent?                            → require approval
   ▼  blast-radius guard       → blast radius above auto threshold?                → require approval
   ▼  reversibility guard      → action irreversible?                             → require approval (never auto)
   ▼  autonomy-level guard     → requested level > allowed (L0–L3)?               → HOLD / require approval
   │
   ▼  execute (idempotent, reversible, allowlisted)  → VERIFY
```

The model **cannot override** this chain, and **no model output can raise the autonomy level** (R16 Policy layer).

## 4. Lifecycle state machine (Section 9) [State pattern]

```
DETECTED ─▶ ATTRIBUTING ─┬─▶ ATTRIBUTED ─▶ PLANNING ─┬─▶ EXECUTING ─▶ VERIFYING ─┬─▶ RESOLVED
                          │                           │                            │
                          └─▶ NEEDS_REVIEW            └─▶ AWAITING_APPROVAL         └─▶ (fail) PLANNING
                               │  (reviewer input)         │  approve ─▶ EXECUTING
                               └─▶ ATTRIBUTING             └─▶ reject  ─▶ NEEDS_REVIEW

   ESCALATED ◀─ (from PLANNING/EXECUTING: refuse/cannot proceed; from VERIFYING: recovery failed)
   ESCALATED ─▶ PLANNING (human resumes; escalating reason preserved)
   RESOLVED reachable ONLY from VERIFYING, ONLY with a closure record.
   Reopen: RESOLVED ─▶ ATTRIBUTING (original closure + reopen reason preserved).
```

Transition rules (Section 9): a verification that does not recover → PLANNING with a recorded reason; a closure attempt with no recorded verification is **refused and the refusal recorded**; a closure records recovery + budget consumed; prior history is never silently reset.

## 5. The bounded agent (R15, Figure 11) [separate from the core]

```
Untrusted inputs ─▶ INPUT GUARDRAIL ─▶ Observe ─▶ Plan ─▶ Act(tool call) ─▶ Reflect ─▶ (loop)
 (logs, commit,        (flag injection)                        │
  PR text, spans)                                              ▼
                                                        TOOL GUARDRAIL (allowlist, schema, dry-run, idem key)
                                                              │
                                                              ▼
                                                        OUTPUT GUARDRAIL (JSON schema, evidence IDs exist)
                                                              │
                                                              ▼
                                                        POLICY (safety chain — model cannot raise level)
                                                              │
                                                              ▼
                                                        BUDGET (steps/calls/tokens/time; loop detection)
```

- The agent emits **tool calls only**; the **core** applies tool results to the state machine. Human decisions are the only other state input.
- Every step is recorded as a **trajectory**: input digest, reasoning summary, tool, arguments, result, guardrail decisions, duration, tokens.
- Budget breach → stop + escalate **with the trajectory**.

## 6. Independent paths & fail-closed (14C, Figure 7)

- Telemetry read through **≥2 independent paths** (e.g. OTel Collector export path **and** direct backend query); preferred-path failure → automatic backup; **show the failover**, not two arrows.
- **Fail closed on actions:** remediation refused unless the core can reach its **own state store and audit trail**. A read-only degraded mode is available for analysis and **clearly labelled**.
- The platform's **own** telemetry polling is **bounded** and does not itself become load on the monitored service.

## 7. Self-observability (R13, 14B)

The platform instruments itself with OpenTelemetry: a span per stage, per tool call, per LLM call; its own metrics (request rate, latency, queue depth/age, action success/failure, worker health); its own SLO; and a **dead-man's switch**. The **three 14B alerts** (indicator page threshold; worker stall / queue age; self-heal controller reverting a platform action) each fire **and clear** with evidence.

## 8. The five mandatory ADRs (Section 19 "Document it")

Write as `docs/adr/0001-*.md … 0005-*.md`. At minimum, two are prescribed:
1. **ADR-0001 — Hexagonal core with no framework imports** (and the architecture test that enforces it).
2. **ADR-0002 — Remediation via Git-PR Saga** → *how remediation avoids fighting the GitOps controller* (safety chain + sync-window awareness + compensations).
3. **ADR-0003 — Guardrails enforced outside the model** → *how guardrails are code, not prompt* (Input/Tool/Output/Policy/Budget layers; model cannot raise autonomy).
4. **ADR-0004 — Event sourcing + outbox for durability and replay** (restart loses nothing; trajectories & dashboards are projections).
5. **ADR-0005 — LLM + deterministic-rules + fault adapters behind one Reasoning port** (fail-closed to rules; Scenario R fault replay).

Also deliver a **C4 context + container diagram** (Section 19).

## 9. Module layout (reference)

```
cha-bagan-ops-ai/
├─ core/                         # pure domain — NO framework imports (arch test enforces)
│  ├─ slo/                       # indicator, exclusions (Strategy+Spec), burn-rate ladder
│  ├─ attribution/               # object/field/change, 503/429 classifier, decline logic
│  ├─ blast/                     # blast radius, amplification, severity
│  ├─ remediation/               # ladder, Command+Saga, safety chain (Chain of Responsibility)
│  ├─ lifecycle/                 # State machine, transition rules
│  ├─ guardrails/                # Input/Tool/Output/Policy/Budget specs
│  ├─ agent/                     # bounded loop contract, autonomy levels, trajectory model
│  ├─ events/                    # domain events, event-sourced aggregates, projections
│  └─ ports/                     # port interfaces (abstract)
├─ adapters/
│  ├─ telemetry/{fixture,prom,loki,tempo}/
│  ├─ change/{git,gitops,k8s_audit,flags}/
│  ├─ reasoning/{llm,rules,fault}/
│  ├─ remediation/{sim_cluster,git_pr}/
│  ├─ store/{postgres,outbox}/
│  └─ notify/
├─ api/                          # driving: REST + health/readiness (R17), 2 instances
├─ worker/                       # driving: separate analysis/execution worker (R17/14A)
├─ ui/                           # operator interface, live dashboard, history
├─ agent/                        # agent runtime wiring (tools → core)
├─ fixtures/                     # Appendix A + advanced + agentic (WE GENERATE — see doc 08)
│  ├─ make_fixtures.py
│  ├─ index.json, scenario-A.compact.json … H
│  ├─ advanced/ variants/ corrected/
│  └─ agentic/llm-faults.json
├─ deploy/                       # docker-compose, otel-collector-config.yaml, lb config
├─ docs/adr/                     # the 5 ADRs + C4 diagrams
└─ tests/                        # arch test, contract tests per port, replay tests, chaos test
```

---

Next: [`04-DATA-FIXTURES-API.md`](04-DATA-FIXTURES-API.md).
