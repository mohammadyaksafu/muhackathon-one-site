# 05 · Technology Stack & Deployment

Concrete, free, local-first choices that satisfy the mandatory constraints (hexagonal core, real OTel Collector R7, load balancer R17, separate worker, DB persistence, LLM + fallback). **The statement scores behaviour, not tools** — these are recommendations, swappable, but chosen for a 24-hour, 3–4 person build.

## 1. Stack at a glance

| Layer | Choice | Why |
|-------|--------|-----|
| Core language | **Python 3.11** | Fastest path for OTel SDK, LLM, data handling; pure core needs no framework. (Alt: TypeScript/Node — pick one and commit.) |
| Domain core | Pure Python, **stdlib + dataclasses only**, `dataclasses`/`typing` | Enforce "no framework imports" with an architecture test |
| API | **FastAPI** + Uvicorn | Health/readiness, async, OpenAPI; adapter layer only |
| Worker | Separate Python process | R17/14A: analysis + execution run off the request path |
| DB / store | **PostgreSQL 16** | Event store, outbox, projections; survives refresh/restart |
| Queue | **DB-backed outbox + poller** | No message broker required (Section 14 "No message broker"); outbox in shared store |
| Load balancer | **Traefik** (or nginx) | R17: 2 API instances, health-check-driven routing, free, container-native |
| Telemetry pipeline | **OpenTelemetry Collector** (contrib) | R7: otlp+prometheus receivers; memory_limiter, batch, resource, transform, tail_sampling |
| Metrics backend | **Prometheus** | R7 one-backend-per-signal; PromQL for R9 |
| Logs backend | **Loki** | LogQL for R9 |
| Traces backend | **Tempo** (or Jaeger) | TraceQL for R9 |
| LLM (Reasoning) | **Claude API** (`claude-haiku-5-5` default; `claude-sonnet-5-5` for hard narratives) | Hosted, allowed; load-bearing in the 4 AI jobs |
| LLM fallback | **Deterministic rules adapter** + **local model optional** | Fail-closed when the API is down (R16 Budget/Policy, 14C) |
| UI | **React + Vite** | Live dashboard, operator review, history, trajectory replay |
| Orchestration | **Docker Compose** | One `up` brings the whole topology; local execution accepted |
| Tests | **pytest** + an import-linter arch test | Contract tests per port, replay tests, chaos test |

> **No mandatory infrastructure** (Section 14): no organizer service, no container orchestration beyond Compose, no message broker, no blockchain, no vector DB, no real mesh/GitOps/K8s. Everything above is free and local.

## 2. docker-compose topology

```
                         ┌────────────┐
   browser ─────────────▶│  Traefik   │  (load balancer, R17)
                         └─────┬──────┘
                  ┌────────────┼────────────┐
                  ▼            ▼             (health-check routing)
            ┌──────────┐ ┌──────────┐
            │  api-1   │ │  api-2   │  FastAPI (driving: IncidentCommand) — stateless
            └────┬─────┘ └────┬─────┘
                 └─────┬───────┘
                       ▼
                 ┌──────────┐      ┌──────────┐
                 │ postgres │◀────▶│  worker  │  (analysis + execution + agent loop)
                 └──────────┘      └────┬─────┘
                       ▲ outbox         │ tool calls → core → adapters
                       │                ▼
            ┌──────────┴───────────────────────────────┐
            │ OTel Collector ─▶ Prometheus / Loki / Tempo│  (R7 pipeline + backends)
            └───────────────────────────────────────────┘
                 ▲ api, worker, agent, llm all export OTLP (R13 self-observability)
```

Services: `traefik`, `api-1`, `api-2`, `worker`, `postgres`, `otel-collector`, `prometheus`, `loki`, `tempo`, `ui`. Compose profiles: `fixtures` (replay only) and `live` (Prometheus/Loki/Tempo adapters active) to demonstrate the **swap-live** requirement by config.

## 3. OTel Collector pipeline (R7) — `deploy/otel-collector-config.yaml` outline

```yaml
receivers:
  otlp: { protocols: { grpc: {}, http: {} } }
  prometheus: { config: { scrape_configs: [ { job_name: platform, static_configs: [ { targets: [api-1:9464, api-2:9464, worker:9464] } ] } ] } }
processors:
  memory_limiter: { check_interval: 1s, limit_mib: 512 }
  batch: {}
  resource: { attributes: [ { key: service.namespace, value: cha-bagan, action: upsert } ] }
  transform:                 # semconv normalisation: old/new attribute names → canonical
    trace_statements: [ { context: span, statements: [ 'set(attributes["http.response.status_code"], attributes["http.status_code"]) where attributes["http.status_code"] != nil' ] }]
  tail_sampling:             # keep error traces
    policies: [ { name: errors, type: status_code, status_code: { status_codes: [ERROR] } },
                { name: sample, type: probabilistic, probabilistic: { sampling_percentage: 1 } } ]
exporters:
  prometheusremotewrite: { endpoint: http://prometheus:9090/api/v1/write }
  loki: { endpoint: http://loki:3100/loki/api/v1/push }
  otlp/tempo: { endpoint: tempo:4317, tls: { insecure: true } }
service:
  pipelines:
    traces:  { receivers: [otlp], processors: [memory_limiter, resource, transform, tail_sampling, batch], exporters: [otlp/tempo] }
    metrics: { receivers: [otlp, prometheus], processors: [memory_limiter, resource, batch], exporters: [prometheusremotewrite] }
    logs:    { receivers: [otlp], processors: [memory_limiter, resource, batch], exporters: [loki] }
```
R7 fault handling: a **90-second Collector outage** → the ingest adapter detects the gap, enters a **labelled degraded mode**, buffers via the backend's own retry, and **does not double-count** on recovery (dedupe by observation id).

## 4. LLM / Reasoning port (R15, R16)

- **Three adapters behind one port:** `llm` (Claude API), `rules` (deterministic), `fault` (replays `fixtures/agentic/llm-faults.json`).
- Every LLM call: structured prompt → **JSON-schema-validated** output → **every cited evidence id checked against the store** (Section 8) → unknown ids rejected. **No invented probability.**
- **Input guardrail:** logs/commit messages/PR text/span attributes wrapped as **untrusted data**; instructions inside them never followed; prompt-injection flagged + recorded (Scenario Q).
- **Budget guardrail:** per-incident max steps/tool-calls/tokens/wall-clock; per-hour max executed actions; identical action/plan repetition = loop → stop + escalate (Scenario R).
- **Circuit breaker:** LLM/Collector outage opens a breaker → fall back to `rules` adapter, labelled degraded, other adapters unaffected.
- Config: `ANTHROPIC_API_KEY` in env (never committed); if absent or the key fails during judging, the platform shows the processing failure, routes to manual review, and runs on rules (Section 7, FAQ "What if the AI service fails during judging").

## 5. Configuration (externalised, Section 14D / R1)

All of these live in config files with **placeholder values** (no secrets committed):
- `config/slo.yaml` — per-service objective, window_days, exclusion rules, page burn threshold, ladder window pairs.
- `config/exclusions.yaml` — canary-route matchers, mesh-rejection matchers, retry rules (Strategy+Specification).
- `config/guardrails.yaml` — autonomy defaults, human-recency window (30 min), emergency pattern (`EMERGENCY-`), budget limits.
- `config/agent.yaml` — tool allowlist, per-tool schema, dry-run defaults.
- `.env.example` — `ANTHROPIC_API_KEY=`, DB URL, backend URLs.

A reviewer edits `config/slo.yaml` (99.9%→99%) and the indicator/budget/burn/tier recompute from stored data — **no code change, no re-ingest** (R1 acceptance check).

## 6. Make targets (fill into README §7 during build)

```
make up            # docker compose up --build (full topology)
make down          # tear down
make seed SCENARIO=A   # load a fixture into the store (replay)
make reset         # wipe incidents/history, keep fixtures
make fixtures      # run fixtures/make_fixtures.py (regenerate all scenarios)
make test          # pytest: arch test, contract tests, replay tests, chaos test
make swap-live PORT=metrics   # flip one port to its live adapter by config
make demo SCENARIO=A   # run the full chain for a scenario end to end
```

## 7. Repository & dependency hygiene (Section 15)

- Meaningful commits during the competition (this repo is already private on GitHub — see root README).
- Pin dependency versions (reproducible; 14D).
- A lint/format check and at least one meaningful automated test that exercises a state transition and asserts on resulting history (14D).
- **Do not commit secrets**; `.env` is git-ignored; ship `.env.example` with placeholders.

---

Next: [`06-BUILD-PLAN.md`](06-BUILD-PLAN.md).
