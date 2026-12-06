<div align="center">

# CHA-BAGAN OPS AI

### Agentic AI Incident Commander for a Service Mesh

**A Team Quad Cortex project** · 🏆 **Champion, AI Builders Hackathon 2026**

MU CSE Fest · Metropolitan University, Sylhet · Powered by Phitron

[![Champion](https://img.shields.io/badge/AI%20Builders%20Hackathon%202026-Champion-F5B700?style=for-the-badge&logo=trophy&logoColor=white)](#team-quad-cortex)
[![Team](https://img.shields.io/badge/Team-Quad%20Cortex-10B981?style=for-the-badge)](#team-quad-cortex)
[![CI/CD](https://github.com/mohammadyaksafu/muhackathon-one-site/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/mohammadyaksafu/muhackathon-one-site/actions/workflows/ci-cd.yml)

[Live console](http://165.99.219.251:8096/) · [API docs](http://165.99.219.251:8096/api/docs) · [Judges' evidence](http://165.99.219.251:8096/mywork/) · [Team](#team-quad-cortex)

</div>

---

## Team Quad Cortex

We are **Team Quad Cortex**, champions of the **AI Builders Hackathon 2026** (MU CSE Fest, Metropolitan University, Sylhet; powered by Phitron). CHA-BAGAN OPS AI is our winning build.

| Member | GitHub |
|---|---|
| Mohammad Yak Safu | [@mohammadyaksafu](https://github.com/mohammadyaksafu) |
| Ayman Chowdhury | [@ado1d](https://github.com/ado1d) |
| Junayed | [@Junayed-SUST](https://github.com/Junayed-SUST) |

---

> Fictional domain. "Kolapata Pay", every service, person, config and record in this project is hypothetical and exists only to give the challenge a concrete shape.

| | |
|---|---|
| **Live console** | http://165.99.219.251:8096/ — sign in as `admin` / `admin123` (more roles in [Demo roles](#9-demo-roles)) |
| **Live API docs** | http://165.99.219.251:8096/api/docs (Swagger, every endpoint pre-filled) · [ReDoc](http://165.99.219.251:8096/api/redoc) |
| **Judges' evidence page** | http://165.99.219.251:8096/mywork/ — R1–R17 with live checks |
| **Observability** | [Grafana](http://165.99.219.251:8096/grafana/) · [Prometheus](http://165.99.219.251:8096/prometheus/) |

![Dashboard](docs/screenshots/02-dashboard.png)

---

## Contents

0. [Team Quad Cortex](#team-quad-cortex)
1. [What it does](#1-what-it-does)
2. [How it works: the workflow, step by step](#2-how-it-works-the-workflow-step-by-step)
3. [The bounded AI agent](#3-the-bounded-ai-agent)
4. [Live Lab: a real Git commit breaks a real mesh, the agent fixes it](#4-live-lab-a-real-git-commit-breaks-a-real-mesh-the-agent-fixes-it)
5. [Part II: advanced analysis, platform and observability](#5-part-ii-advanced-analysis-platform-and-observability)
6. [Architecture](#6-architecture)
7. [AI approach](#7-ai-approach)
8. [Setup and run](#8-setup-and-run)
9. [Demo roles](#9-demo-roles) · [Data: seed and reset](#10-data-seed-and-reset)
10. [Testing and CI/CD](#11-testing-and-cicd)
11. [Project management](#12-project-management)
12. [Documents](#13-documents) · [Dependencies](#14-external-dependencies) · [Attribution](#15-attribution)

---

## 1. What it does

When something breaks in the mesh, CHA-BAGAN answers five questions, in order, and proves each answer:

1. **Did anything user-visible actually break?** — an honest SLI with the exclusions shown (R1).
2. **What caused it?** — the exact object, field and change, with evidence, or an honest "not enough evidence" (R2).
3. **How bad is it?** — internal amplification separated from user impact; severity from user impact (R3).
4. **What is safe to do?** — a recovery ladder and a safety chain written in code (R4).
5. **Did the fix work?** — execute once, idempotently, verify, and close only after a verified recovery (R5–R6).

Three distinctions make it real:

- **A dashboard error rate is not the user-visible error rate** (14.2% reported vs 0.7% real, once canary and mesh-rejected traffic are excluded).
- **A failing service is usually not the broken thing** (`payments-api` returns the 503s; the broken thing is a `DestinationRule` field on `ledger-service`).
- **A fix that fights another controller is worse than no fix** (a GitOps self-heal controller would revert it and cause a flapping loop).

The required build is **R1–R17** with scenarios **A–H** (Part I) and **I–R** (Part II); every one runs in the app. Traceability: [`docs/02-REQUIREMENTS-MATRIX.md`](docs/02-REQUIREMENTS-MATRIX.md) and one closed GitHub issue per requirement ([#2–#19](https://github.com/mohammadyaksafu/muhackathon-one-site/issues?q=is%3Aissue+label%3Arequirement)).

## 2. How it works: the workflow, step by step

```
Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn
```

Each incident moves through a strict state machine (`DETECTED → … → AWAITING_APPROVAL → EXECUTING → VERIFYING → RESOLVED`, with `ESCALATED` and `NEEDS_REVIEW`); illegal transitions are refused with `409`.

### Step 1–4 · Detect, measure honestly, attribute with evidence

Seed scenario **A** ("Connection pool collapsed"). The platform computes the user-visible error rate (14.20%, burn 142× against the 14.4× page threshold), finds the mechanism (`503 UO` = upstream connection-pool overflow), and attributes it to commit `a41f9c2` that lowered `DestinationRule/ledger-service … maxConnections` from 200 to 20 — with metric, log, trace and config evidence ids. The LLM writes the narrative **from the computed facts**; the agent's recommendation is attached.

![Incident: attribution, AI reasoning and agent recommendation](docs/screenshots/03-incident-attribution.png)

### Step 5 · Decide: the safety chain, AI at work and the decision trace

The plan comes from the recovery ladder (`roll_back`), then passes the safety chain: kill switch, **human-recency hold** (a person changed it 4 minutes ago → a human must approve), emergency pattern, self-heal ownership, idempotency, reversibility, autonomy level, learned human preference and change intent (M3). Every score — SLI, error budget, burn, correlation, cosine similarity — is shown with its threshold and rule.

![Plan, AI at work (M1/M2/M3) and scores](docs/screenshots/04-incident-plan-safety.png)

### Step 6–8 · Approve, execute once, verify, close, learn

The operator approves; the API writes the action to a **transactional outbox** with an idempotency key; a separate **worker** applies it (a replayed key never applies twice). Verification checks the cause is removed and the indicator recovered; only then can the incident close. Every human decision updates the learned policy.

![Incident resolved: all eight stages complete](docs/screenshots/05-incident-resolved.png)

Everything is recorded in an append-only audit trail:

![Audit trail](docs/screenshots/06-incident-history.png)

The other Part I scenarios exercise the hard cases: **B** canary failing (excluded traffic), **C** mesh shedding (rate limits are not failures), **D** retries amplified it, **E** one pod crashed (decline: no config cause), **F** a human just changed it (hold), **G** a self-healing controller fights back (escalate, never flap), **H** the remediation fails (escalate with an evidence bundle, never loop).

## 3. The bounded AI agent

On **Bounded Agent** (and **Run agent on this incident** on every incident) an LLM chooses each tool through native tool calling — `query_metrics`, `query_logs`, `get_trace`, `list_changes`, `propose_attribution`, `propose_plan`, `apply_simulated_action`, `ask_operator` — and says why. **The code checks every call**: tools outside the allowlist, conclusions before evidence, an action other than the ladder's, or a write without L3 + a dry run are **refused (red)** and fed back, so the model must choose again. Steps stream live (Server-Sent Events); budgets (12 steps, 30 tool calls, 60k real tokens, 300 s, 3 actions/hour) and the **kill switch** stop it at any point.

![Live agent run: each step with the model's reason and the guard decision](docs/screenshots/07-agent-live-run.png)

When the run ends its proposal is attached to the incident and a human can approve and execute it from the same screen. Runs are replayable from their recorded decisions without calling the model.

![Agent outcome with the refused step and the hand-over](docs/screenshots/08-agent-outcome.png)

Autonomy levels: **L0** observe · **L1** suggest · **L2** act only with approval · **L3** act within guardrails when the safety chain says auto. The model can never raise its own level. One-click demos cover the happy path, a controller conflict, a prompt injection in a log (flagged, never followed), a faulty model (rejected by named guardrails), a kill mid-run, and L3 with the hourly budget.

## 4. Live Lab: a real Git commit breaks a real mesh, the agent fixes it

Not a fixture: `docker-compose.lab.yml` runs a small real mesh next to the platform.

```
GitHub repo (DestinationRule) ──GitOps sync, 10 s──▶ Envoy sidecar ──▶ ledger-service (200 ms)
payments-api traffic (~115 req/s) ──────────────────────▲
Envoy admin counters + access log ──▶ platform worker: detect → incident → agent → revert PR → verify
```

1. In a clone of the lab config repo, `./scripts/break.sh` sets `maxConnections: 20` and pushes (Windows: `.\scripts\break.ps1`).
2. The sync applies it; Envoy rejects ~45% of calls with **503 UO**.
3. The worker's detector (`backend/app/lab.py`) sees the error budget burn for two intervals and opens **INC-LAB-n**, built from what really happened: Envoy counters, the access log, the sync log and the repo's commit history (field-level diffs).
4. The same pipeline and the agent run on that live data and name the commit.
5. A human change waits for **Approve**; a `--bot` change at autonomy **L3** is fixed by the agent alone. The fix is a real **field-level revert pull request**, merged (`backend/app/adapters/remediation/github_lab.py`).
6. After the revert syncs, the 5xx rate is re-measured on fresh traffic; the incident is verified and closed.

A change made outside Git has no commit to blame — the agent says so and hands it to a human instead of guessing (below, from the live server):

![Live Lab: real traffic, GitOps state and the incident](docs/screenshots/09-live-lab.png)

![Live Lab: what the agent did on live data](docs/screenshots/10-live-lab-agent.png)

Setup: create `mesh-lab/.env` (git-ignored) with `MESH_LAB_REPO=owner/cha-bagan-mesh-lab` and a fine-grained token limited to that repo (Contents + Pull requests: read/write), then add `-f docker-compose.lab.yml` to the compose command. The repo template is in [`mesh-lab/config-repo`](mesh-lab/config-repo).

## 5. Part II: advanced analysis, platform and observability

**Analysis (R8–R14)** on scenarios I–Q: multi-window burn on 72 h counters with resets and scrape gaps, cross-signal correlation, attribution across **Git, GitOps, Kubernetes audit and feature flags** ranked by mechanism, a Git-saga remediation with compensations, cause **and** symptom verification with a hold period, and calibration with operator corrections. The SLO objective and burn tiers come from the live config, so a judge's change applies to Part I and Part II alike.

![Advanced analysis: scores, correlation, cosine similarity](docs/screenshots/11-analysis.png)

**Collect (R7):** telemetry goes through a real OpenTelemetry Collector (memory limiter, tail sampling, batch) into Prometheus, Loki and Tempo.

![Collect](docs/screenshots/12-collect.png)

**Platform (R13, R15, R17, 14C):** worker and outbox health, live adapter swap (reasoning: llm / rules / fault; remediation: simulated / git_pr) with no restart, the live SLO objective and approval timeout, two query paths with failover and fail-closed drills.

![Platform](docs/screenshots/13-platform.png)

**Self-observability (R13):** the platform's own traces and metrics, in Grafana.

![Grafana](docs/screenshots/17-grafana.png)

**Log Analyzer:** upload a real log (Envoy/Istio, nginx, JSON, OTLP, Kubernetes events, text); it measures the honest error rate against the goal, finds the root mechanism over its symptoms, and the LLM explains with clickable line citations. Try [`test-logs/inventory-no-healthy-upstream.log`](test-logs/inventory-no-healthy-upstream.log).

![Log Analyzer](docs/screenshots/14-log-analyzer.png)

**Ask CHA-BAGAN** (chat, bottom-right) explains any incident, the fleet or a log — read-only, no tools — with **voice** (speak a question, answers read aloud) in Bangla, English and 18 more languages. The whole console is available in **English and বাংলা**:

![Bangla console](docs/screenshots/15-bangla.png)

## 6. Architecture

```
            ┌──────────── nginx (console + /api) :8096 ────────────┐
React console│                                                      │
            └──▶ nginx LB ──▶ api-1 ─┐                              │
                            api-2 ─┼──▶ SQLite (WAL, shared volume) ◀── worker (outbox, lab detector)
                                    │        ▲
                                    └──OTLP──▶ OTel Collector ──▶ Prometheus · Loki · Tempo ──▶ Grafana
```

- **Hexagonal core** — `backend/app/core` is pure (indicator, attribution, blast radius, safety chain, lifecycle); adapters plug in behind ports: telemetry, store, reasoning (rules / OpenAI / Anthropic), remediation (simulated / local Git saga / GitHub PR), planner, speech. `import-linter` makes a core import of an adapter a build failure.
- **Reliable execution** — transactional outbox + worker with leases and idempotency keys: exactly-once effect per key, survives an API instance dying mid-request.
- **Serve** — two stateless API instances behind an nginx load balancer; stop one and the console keeps working.
- **API** — FastAPI; `app/api/main.py` plus route modules in `app/api/routes/`; one error shape `{"error","message","detail"}`.

Decisions are recorded as ADRs: [outbox instead of Kafka](docs/adr/0001-outbox-instead-of-kafka.md) · [SQLite in WAL mode](docs/adr/0002-sqlite-wal.md) · [hexagonal core](docs/adr/0003-hexagonal-core.md). Full design: [`docs/03-ARCHITECTURE.md`](docs/03-ARCHITECTURE.md).

## 7. AI approach

**AI proposes, rules verify, humans decide.**

| Layer | What it does | Where |
|---|---|---|
| Deterministic core | computes every number and every decision (indicator, attribution, severity, safety chain, transitions) | `backend/app/core` |
| LLM reasoning | writes the operator narrative from computed facts; must match a JSON schema or fails closed to rules | `adapters/reasoning/llm.py` |
| LLM planner | chooses the agent's next tool by native tool calling; refused choices are fed back; falls back to rules on error | `adapters/planner/llm.py` |
| Guardrails (R16) | input: untrusted text wrapped and scanned for injection in code · output: evidence ids must exist, confidence never raised · policy: allowlist, ladder, safety chain · budgets: steps, tools, tokens, time, actions/hour | `agent.py`, `core/remediation.py` |
| M1 embeddings | MiniLM (quantized ONNX, CPU) — meaning-level similarity, supporting signal only | `app/ml/` |
| M2 log classifier | MLP on M1 — reads lines no rule matched; macro-F1 0.73 on unseen wording; every proposal passes a rule verifier | [model card](docs/model-card-m2.md) |
| M3 change intent | LLM reads the attributed commit (e.g. "hotfix" → deliberate mitigation); may only add caution | `app/ml/` |
| Learning (R14) | contextual bandit from human decisions (approve +0.5, reject −1, verified +1 …); can only make decisions more careful | `app/learning.py` |
| Chat | answers only from the incident record; no tools; Bangla/English; voice | `app/chat.py`, `app/speech.py` |

Providers: OpenAI (default) or Anthropic via `LLM_PROVIDER`. Without a key everything runs on the rules adapters.

## 8. Setup and run

**Prerequisites:** Docker (recommended), or Python 3.10+ and Node 20+.

```
backend/                 domain core, adapters, API, agent, analysis, lab detector, fixtures, tests
frontend/                React + TypeScript + Tailwind console (Vite)
mesh-lab/                Live Lab: Envoy config, ledger, load generator, GitOps sync, config-repo template
docker-compose.yml       full stack (console :4000, API :8080)
docker-compose.vps.yml   server override (console + API on :8096 only)
docker-compose.lab.yml   adds the Live Lab
```

**Configure** (optional — works without any key):

```bash
cp backend/.env.example backend/.env       # git-ignored
```

| Variable | Meaning |
|---|---|
| `CHA_REASONING` | `llm` (model + rules fallback), `rules`, or `fault` (scenario R faulty model) |
| `LLM_PROVIDER`, `OPENAI_API_KEY`, `OPENAI_MODEL` | model provider and key (`anthropic` + `ANTHROPIC_API_KEY` also supported) |
| `CHA_SECRET` | token-signing secret |
| `CHA_SPEECH_ENGINE`, `GROQ_API_KEY` | chat voice engines (read-aloud needs no key) |

SLO objective, exclusions and burn tiers live in `backend/config/slo.yaml`; autonomy, tool allowlist and budgets in `backend/config/agent.yaml`. Both can be changed live from the console.

**Run with Docker:**

```bash
docker compose up --build -d                                   # console http://localhost:4000 · API http://localhost:8080
docker compose -f docker-compose.yml -f docker-compose.lab.yml up --build -d   # with the Live Lab
docker compose stop api-1 && docker compose start api-1        # R17 failover demo
docker compose stop worker && docker compose start worker      # R17 outbox demo (queue + alert, then drain)
```

**Run without Docker:**

```bash
cd backend && pip install -r requirements.txt && python -m uvicorn app.api.main:app --port 8080
cd frontend && npm install && npm run dev                      # http://localhost:5173
```

**Deploy to the VPS:**

```bash
git archive HEAD | ssh root@SERVER 'mkdir -p /opt/cha-bagan && tar -xf - -C /opt/cha-bagan'
ssh root@SERVER 'cd /opt/cha-bagan && docker compose -p cha-bagan -f docker-compose.yml -f docker-compose.vps.yml -f docker-compose.lab.yml up -d --build'
```

**API in 60 seconds** (Swagger at `/api/docs`, every parameter has real values in a dropdown): Authorize as admin → `POST /reset` → `POST /ingest/A` → `GET /incidents/INC-A` → approve → execute → `POST /incidents/INC-A/verification` → close.

![API docs](docs/screenshots/18-api-docs.png)

## 9. Demo roles

| User | Password | Role | Can |
|---|---|---|---|
| `admin` | `admin123` | Platform Engineer | everything, including reset and the kill switch |
| `sre` | `sre123` | SRE On-Call | seed, approve/reject, execute, verify, close |
| `viewer` | `viewer123` | Service Owner / Manager | read only (buttons disabled, API returns 403) |

![Login](docs/screenshots/01-login.png)

## 10. Data: seed and reset

- **Seed:** *Incidents* → a scenario card (A–H), *Dashboard* → **Seed A–H**, or `POST /ingest/{A..H}`. Scenarios I–Q replay through the Collector on *Collect* and are analysed on *Analysis*.
- **Demo board:** on first start the board is seeded with A–H already worked by the demo users (INC-A closed by the SRE, INC-B auto-fixed, C/F awaiting approval, D/E/G/H escalated). *Incidents* → **reset demo** (admin) or `POST /reset-demo` restores it.
- **Replays:** re-seeding a scenario replaces `INC-A`; switch on **New incident per replay** (or `POST /ingest/A?new_run=true`) to record each replay as its own incident (`INC-A-12051530-1f2e`).
- **Reset:** *Incidents* → **reset all** (admin) or `POST /reset` (stays empty after a restart); `docker compose down -v` wipes the volume.
- Data persists in SQLite on the shared volume and is shared by both API instances and the worker.

## 11. Testing and CI/CD

| Check | Command | Result |
|---|---|---|
| pytest (safety chain per guard, lifecycle, architecture, Part I acceptance vs organiser answers, API, agent planner, Live Lab with a fake GitHub, Part II live SLO) | `cd backend && python -m pytest -m "not slow"` | 86 pass |
| End-to-end verify scripts as tests (R1, chain, Part II 31/31, platform 31/31, controls 29/29, logs, learning, scores, ML, speech 106/106) | `cd backend && python -m pytest -m slow` | all pass |
| Architecture contracts | `cd backend && lint-imports` | 2 kept, 0 broken |

Every push and pull request runs the contracts, the full pytest suite, the frontend typecheck and build, and a Docker image build ([workflow](.github/workflows/ci-cd.yml)). The Part II checks assert on behaviour ("recent commit ruled out", "cause removed, symptom persists"), never on a hard-coded SHA.

## 12. Project management

- **Issues:** one per requirement and feature, each closed with links to the commits that implemented it — [all issues](https://github.com/mohammadyaksafu/muhackathon-one-site/issues?q=is%3Aissue).
- **Milestones / releases:** `v0.1-core` (R1–R6) → `v0.2-part2` (R7–R17) → `v0.3-agent` (live agent, Bangla, voice) → `v1.0-live-lab`; see [`CHANGELOG.md`](CHANGELOG.md) and the [releases](https://github.com/mohammadyaksafu/muhackathon-one-site/releases).
- **Pull requests:** feature work merges through PRs that close their issue after CI passes.
- **Timeline:** [`docs/TIMELINE.md`](docs/TIMELINE.md).

## 13. Documents

| Doc | Covers |
|---|---|
| [`01-PROBLEM-AND-DECISIONS`](docs/01-PROBLEM-AND-DECISIONS.md) | the problem, the three decisions, vocabulary |
| [`02-REQUIREMENTS-MATRIX`](docs/02-REQUIREMENTS-MATRIX.md) | every requirement with inputs, outputs and acceptance checks |
| [`03-ARCHITECTURE`](docs/03-ARCHITECTURE.md) · [`adr/`](docs/adr) | hexagonal design, patterns, lifecycle, decisions |
| [`04-DATA-FIXTURES-API`](docs/04-DATA-FIXTURES-API.md) | record shapes, fixtures, API and error contract |
| [`05-TECH-STACK`](docs/05-TECH-STACK.md) | stack, compose topology, Collector pipeline |
| [`07-TESTING-AND-EVIDENCE`](docs/07-TESTING-AND-EVIDENCE.md) | test strategy and evidence rules |
| [`JUDGE-QA.pdf`](docs/JUDGE-QA.pdf) | 72 technical questions and answers |
| [/mywork](http://165.99.219.251:8096/mywork/) | live evidence page with animated walkthroughs |

![/mywork evidence page](docs/screenshots/16-mywork.png)

## 14. External dependencies

- **Backend:** Python 3.11, FastAPI, Uvicorn, PyYAML, `openai` / `anthropic`, onnxruntime (M1/M2); optional voice: `edge-tts`, `av`, `num2words` — see `backend/requirements*.txt`.
- **Frontend:** React 18, TypeScript, Tailwind CSS, framer-motion, lucide-react, Vite — see `frontend/package.json`.
- **Infrastructure:** nginx, OpenTelemetry Collector, Prometheus, Loki, Tempo, Grafana; Envoy for the Live Lab.
- **Hosted (optional):** an OpenAI or Anthropic key; Groq Whisper for voice messages; GitHub (fine-grained token) for the Live Lab.

## 15. Attribution

- Problem statement, baseline fixtures (A–H, I–Q, the LLM-fault fixture) and acceptance cases: AI Builders Hackathon 2026 organisers (MU CSE Fest, Metropolitan University, Sylhet; powered by Phitron). All names, services and records are fictional.
- Open-source libraries above, under their licences. Fonts: Inter, JetBrains Mono and Noto Sans Bengali via Fontsource.
- AI assistance: parts of the code and documentation were written with Claude Code (Anthropic); those commits carry a `Co-Authored-By` trailer.

---

All times use **Bangladesh Standard Time (UTC+6)**; timestamps are stored in UTC.

<div align="center">

Built with ❤️ by <b>Team Quad Cortex</b> · 🏆 Champion, AI Builders Hackathon 2026

</div>
