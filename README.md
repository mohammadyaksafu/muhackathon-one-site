# CHA-BAGAN OPS AI

**Agentic AI Incident Commander for a Service Mesh** · AI Builders Hackathon 2026 (MU CSE Fest, Metropolitan University, Sylhet) · Powered by Phitron.

> Fictional domain. "Kolapata Pay", every service, person, config and record in this project is hypothetical and exists only to give the challenge a concrete shape.

This repository contains the **full build plan** for CHA-BAGAN OPS AI. The source code is built against this plan during the 24-hour event. All planning lives in [`docs/`](docs/); this README is the entry point and, at build time, becomes the submission README required by Section 15 of the problem statement.

---

## 1. What we are building (one sentence)

A platform that watches a set of mesh services and, when something breaks, works out **whether anything user-visible actually broke, what caused it, what could be done about it, whether it is safe to act on its own, and whether the fix worked** — then proves the whole chain under injected failure and closes an incident only after a human confirms a verified recovery.

The eight-stage workflow (Part II):

```
Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn
```

## 2. The three distinctions that make this real

1. **A dashboard error rate is not the user-visible error rate.** (14.2% reported vs. 0.7% real, once the canary and mesh-rejected traffic are excluded.)
2. **A failing service is usually not the broken thing.** (`payments-api` returns the 503s; the broken thing is a `DestinationRule` field on `ledger-service`.)
3. **A fix that fights another controller is worse than no fix.** (A GitOps self-heal controller will revert our change and produce a flapping loop.)

## 3. Scope — the required build is R1–R17 and scenarios A–R

The statement has two parts and **both are required**. Part I describes R1–R6 as the whole build, but **Part II takes precedence**: the required build is **R1–R17** and scenarios **A–H plus I–R**. See [`docs/02-REQUIREMENTS-MATRIX.md`](docs/02-REQUIREMENTS-MATRIX.md) for the complete, traceable list — this is our guarantee that nothing is missed.

| Band | Requirements | Meaning |
|------|--------------|---------|
| Part I core | R1–R6 | Measure honestly, attribute with evidence, measure impact, decide safely, execute, prove & close |
| Part II advanced (required) | R7–R14, R17 | Real OTel Collect, 72h Observe, query-based Correlate, mechanism Attribute, Git-Saga Remediate, cause+symptom Verify, self-observability, load-balanced Serve, calibration Learn |
| Agent & guardrails (required) | R15, R16 | Bounded human-in-the-loop agent; guardrails as code outside the model |

## 4. The documents

| Doc | What it covers |
|-----|----------------|
| [`docs/01-PROBLEM-AND-DECISIONS.md`](docs/01-PROBLEM-AND-DECISIONS.md) | The problem in plain language, the three decisions, vocabulary, domain entities |
| [`docs/02-REQUIREMENTS-MATRIX.md`](docs/02-REQUIREMENTS-MATRIX.md) | **Every** requirement R1–R17, each with inputs, outputs, acceptance checks and "do not" rules |
| [`docs/03-ARCHITECTURE.md`](docs/03-ARCHITECTURE.md) | Hexagonal architecture, ports & adapters, the 11 design patterns, 5 ADRs, lifecycle state machine |
| [`docs/04-DATA-FIXTURES-API.md`](docs/04-DATA-FIXTURES-API.md) | Record shapes, the fixture format and how we **generate** the missing fixtures, API & error contract |
| [`docs/05-TECH-STACK.md`](docs/05-TECH-STACK.md) | Concrete stack, docker-compose topology, OTel Collector pipeline, LLM + fallback |
| [`docs/06-BUILD-PLAN.md`](docs/06-BUILD-PLAN.md) | 24-hour phased plan, team roles, milestones, task checklist |
| [`docs/07-TESTING-AND-EVIDENCE.md`](docs/07-TESTING-AND-EVIDENCE.md) | Test strategy, Section 14D rules of evidence, final readiness checklist |
| [`docs/08-GAPS-RISKS-DECISIONS.md`](docs/08-GAPS-RISKS-DECISIONS.md) | **Missing pieces to supply ourselves (fixtures!)**, risks, and decisions we must make |

## 5. Deliverables (Section 15)

1. Runnable application implementing R1–R17 with persistent demo data and the baseline scenarios available.
2. This dedicated GitHub repository, with source, dependency information and meaningful commits made during the competition.
3. This README: setup, configuration, startup commands, demo roles, data reset/seed steps, AI approach, external dependencies, attribution and known limitations.
4. On-site demonstration of the core workflow and a technical explanation at the scheduled reviews.

## 6. Status

Planning complete. Implementation follows [`docs/06-BUILD-PLAN.md`](docs/06-BUILD-PLAN.md). Setup, run and reset commands will be filled into Section 7 below as the stack lands.

## 7. Setup and run (working today)

**Prereqs:** Python 3.10+.

```bash
#  the repo is split into two folders:
#    backend/   — Python domain core, adapters, API, agent, analysis, fixtures, Dockerfile
#    frontend/  — React + TypeScript + Tailwind operator console (Vite)

# --- backend (API on :8080) ---
cd backend
python -m pip install -r requirements.txt
cp .env.example .env               # optional: set ANTHROPIC_API_KEY for the LLM Reasoning adapter
python -m uvicorn app.api.main:app --port 8080     # (rules adapter runs with no key)
python -I scripts/verify_r1.py     # R1: all 8 scenarios match cases-part1.json
python -I scripts/verify_chain.py  # R2/R3/R4 behaviour

# --- frontend (console on :5173, proxies /api -> :8080) ---
cd frontend
npm install
npm run dev                        # open http://localhost:5173
```

### Run the whole thing in Docker (R17 topology: 2 API instances behind a load balancer)

```bash
# requires Docker Desktop running — from the repo root
docker compose up --build -d         # one command: frontend + api-1 + api-2 + nginx LB
# open http://localhost:4000           operator console (React, served by nginx; /api -> LB)
#      http://localhost:8080           backend API through the load balancer
docker compose logs -f               # follow logs of all services

# the real OpenTelemetry Collector stack (R7) — collector, Prometheus, Loki, Tempo, Grafana:
docker compose -f backend/stack/docker-compose.yml up -d

# demonstrate R17 failover — the UI keeps working while an instance is down:
docker compose stop api-1            # nginx routes to api-2; a replayed action still applies once
docker compose start api-1           # instance rejoins

docker compose down                  # stop everything   (add -v to wipe the shared data volume)
```

The two API services are stateless and share one SQLite volume, so any instance serves any request;
nginx (`backend/deploy/nginx.conf`) skips an instance that fails its passive health check and adds an
`X-Served-By` header so the failover is visible. Swap the store for Postgres (add a `db:` service) for
production load.

**What works now (R1–R17):** honest indicator + exclusions + burn (R1), attribution with evidence /
decline (R2), blast radius + severity (R3), recovery ladder + safety chain (R4), idempotent execution +
audit (R5), lifecycle + close-when-closed (R6), real OTel Collect (R7), 72h observe (R8), query
correlate (R9), mechanism attribute (R10), Git-Saga remediate (R11), cause+symptom verify (R12),
self-observability (R13), calibration learn (R14), bounded agent + guardrails (R15/R16), load-balanced
serve (R17) — plus token auth with roles and an LLM Reasoning adapter. See
[`docs/BUILD-STATUS.md`](docs/BUILD-STATUS.md) for the full matrix.

> **Your API key:** never paste it in chat or commit it. Put it in `.env` (git-ignored). It is used by
> the LLM Reasoning adapter — the next build step. Until then the rules adapter runs with no key.

---

## 8. Demo roles, demo data & reset (Section 15)

**Demo accounts** (seeded, per the statement's FAQ: "role switching or seeded demo accounts are sufficient"):

| Login | Password | Role | May do |
|-------|----------|------|--------|
| `sre` | `sre123` | SRE On-Call | approve · execute · verify · close · seed/replay |
| `admin` | `admin123` | Platform Engineer | everything, incl. reset |
| `viewer` | `viewer123` | Service Owner / Manager | read only |

**Demo data (pre-seeded, persistent):** on first API startup the store is seeded with the whole
baseline board in realistic states — you sign in and land on live incidents, not an empty screen:

- `INC-A` fully worked end-to-end by the demo SRE: detected → attributed → approved → executed
  (idempotent) → verified recovery → **closed** (see its audit trail)
- `INC-B` auto-executed rollback (safe by default) → **closed**
- `INC-C`, `INC-F` awaiting approval (a guardrail stopped auto-execution — a human owns the outcome)
- `INC-D/E/G/H` escalated: attribution declined or remediation refused — routed to review

**Reset / re-seed:**

```bash
curl -X POST http://localhost:8080/reset-demo -H "Authorization: Bearer <admin token>"
# or in the console: "Reset demo" button (admin) — wipes the store and re-seeds the demo board
```

**Replay any scenario** (fresh telemetry through the full chain) from the console's
"Replay a scenario" catalog — every scenario lists what it demonstrates and which requirements
(R1–R17) it exercises; or via API: `POST /ingest/{A..H}`. What each scenario shows is also in
[`CHANGES.md`](CHANGES.md).


---

All dates and times in this project use **Bangladesh Standard Time, UTC+6**. Timestamps are stored normalised to UTC and displayed in BST.
