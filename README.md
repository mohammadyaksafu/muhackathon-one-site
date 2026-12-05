# CHA-BAGAN OPS AI

[![CI/CD](https://github.com/mohammadyaksafu/muhackathon-one-site/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/mohammadyaksafu/muhackathon-one-site/actions/workflows/ci-cd.yml)

**Agentic AI Incident Commander for a Service Mesh** · AI Builders Hackathon 2026 (MU CSE Fest, Metropolitan University, Sylhet) · Powered by Phitron.

> Fictional domain. "Kolapata Pay", every service, person, config and record in this project is hypothetical and exists only to give the challenge a concrete shape.

**Live demo:** http://165.99.219.251:8096/ — sign in with one of the [demo roles](#8-demo-roles).

**Live API docs (Swagger, try every endpoint):** http://165.99.219.251:8096/api/docs — click **Authorize**, enter `admin` / `admin123`, then pick any example from a parameter's dropdown and press **Execute**. ReDoc: http://165.99.219.251:8096/api/redoc. See [7.5 API docs for reviewers](#75-api-docs-for-reviewers). To try the Log Analyzer quickly, upload [`test-logs/inventory-no-healthy-upstream.log`](test-logs/inventory-no-healthy-upstream.log).

This repository contains the **working application** (`backend/` + `frontend/`) and its build plan (`docs/`). This README is the submission README required by Section 15 of the problem statement: setup, configuration, run commands, demo roles, reset/seed steps, AI approach, external dependencies, attribution and known limitations.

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

**Built and running.** R1–R17 are implemented; scenarios A–H (Part I) and I–R (Part II) all run in the app.

| Check | Command | Result |
|---|---|---|
| Part I indicator (R1), all 8 scenarios vs `cases-part1.json` | `python -I backend/scripts/verify_r1.py` | ALL R1 CHECKS PASS |
| Part I chain (R2–R4) | `python -I backend/scripts/verify_chain.py` | expected behaviour for A–H |
| Part II scenarios I–R + kill switch vs `cases-part2.json` | `python -I backend/scripts/verify_part2.py` | 31/31 checks pass |
| Platform: worker + outbox, live adapter swap, Git saga, own OTLP traces | `python -I backend/scripts/verify_platform.py` | 31/31 checks pass |
| Human controls and drills: R1 live objective, R6 failed-remediation escalation, R15 approval timeout / take over / resume / reopen, R16 token + hourly budgets, 14C failover + fail closed, architecture contracts | `python -I backend/scripts/verify_controls.py` | 29/29 checks pass |
| Architecture test: the domain core imports no adapter or framework | `cd backend && lint-imports` | 2 contracts kept, 0 broken |
| **pytest suite** (safety chain per guard, lifecycle, architecture, Part I acceptance vs organiser answers, API, data sources, docs) | `cd backend && python -m pytest -m "not slow"` | 74 tests pass |
| **All end-to-end verify scripts as tests** | `cd backend && python -m pytest -m slow` | 9 / 9 pass |

**CI/CD** (`.github/workflows/ci-cd.yml`): every push and pull request runs the architecture contracts, the full pytest suite
(fast + end-to-end), the frontend typecheck and build, and a Docker image build. On `main`, once all of that is green, the
deploy job ships the commit to the VPS, rebuilds the stack and smoke-tests `/api/readyz`, `/mywork/`, `/api/docs` and Grafana.
Deploy needs the repository secrets `VPS_HOST`, `VPS_USER` and `VPS_SSH_KEY`; without them the job skips with a notice.
| Log Analyzer on the four sample logs (root cause, goal met, pages, causal chain, injection flag) | `python -I backend/scripts/verify_logs.py` | 19/19 checks pass |
| Reinforcement learning from human triggers (Q updates, demotion, never raises autonomy, correction reuse) | `python -I backend/scripts/verify_learning.py` | 15/15 checks pass |
| Scores & decision trace (SLI/SLO/budget/burn, phi and Pearson correlation, cosine similarity) | `python -I backend/scripts/verify_scores.py` | 17/17 checks pass |
| Local ML layer (M1 embeddings, M2 log classifier, M3 change intent, rule verifier; A–H verdicts unchanged) | `python -I backend/scripts/verify_ml.py` | 22/22 checks pass |

The Part II checks turn each prose expectation into assertions on the platform's output (e.g. *"recent commit explicitly ruled out"*, *"mesh exonerated, upstream dependency named"*, *"cause removed, symptom persists"*). They never compare against a hard-coded SHA, so regenerated fixtures still exercise the logic.

## 7. Setup and run

**Prereqs:** Docker Desktop (recommended), or Python 3.10+ and Node 20+ for running without Docker.

```
backend/                 Python domain core, adapters, API, agent, analysis, chatbot, log analyzer, fixtures, Dockerfile
  fixtures/samples/      sample logs for the Log Analyzer (regenerate: python -I backend/tools/make_sample_logs.py)
frontend/                React + TypeScript + Tailwind operator console (Vite), Dockerfile + nginx
test-logs/               a separate log file for testing the Log Analyzer upload (see 10.1)
docker-compose.yml       full stack for local use (console :4000, API :8080)
docker-compose.vps.yml   server override: console + API on :8096 only (see 7.4)
```

### 7.1 Configure (optional — everything works without an API key)

```bash
cp backend/.env.example backend/.env       # never commit .env (it is git-ignored)
```

| Variable | Value in `.env.example` | Meaning |
|---|---|---|
| `CHA_REASONING` | `llm` | `llm` (model + rules fallback), `rules` (no model), `fault` (Scenario R faulty model) |
| `LLM_PROVIDER` | `openai` | `openai` or `anthropic` |
| `OPENAI_API_KEY` | — | your key; if missing/invalid the app falls back to the rules explainer |
| `OPENAI_MODEL` | `gpt-5.4-mini-2026-03-17` | any chat-completions model your key can use |
| `ANTHROPIC_API_KEY`, `CHA_LLM_MODEL` | — | when `LLM_PROVIDER=anthropic` |
| `CHA_SECRET` | dev value | token-signing secret — set it for anything beyond a demo |
| `CHA_SPEECH_ENGINE` | `auto` | voice for the chat (see 10.2): `auto`, `edge`, `groq`, `zai`, a list such as `edge,groq`, or `none` for the browser's own speech only |
| `GROQ_API_KEY` | _(empty)_ | optional free key for hosted Whisper voice messages (Groq); no key = the browser's speech recognition |

SLO objective, exclusions and page thresholds live in `backend/config/slo.yaml`; agent autonomy, tool allowlist and budgets in `backend/config/agent.yaml` (R1/R16: configuration, not code).

### 7.2 Run the whole thing (Docker — R17 topology)

```bash
docker compose up --build -d          # frontend + api-1 + api-2 + nginx LB + worker + OTel Collector, Prometheus, Loki, Tempo
# console      http://localhost:4000
# API (via LB) http://localhost:8080   (X-Served-By header shows which instance answered)
docker compose logs -f
docker compose down                   # stop   (add -v to also wipe the shared data volume)

# the OpenTelemetry Collector, Prometheus, Loki, Tempo and Grafana (R7) start with the app.
# They are reached read-only through the console's nginx:
#   http://localhost:4000/grafana/     dashboards + Explore (anonymous viewer)
#   http://localhost:4000/prometheus/  Prometheus UI
#   http://localhost:4000/loki/api/v1/labels · http://localhost:4000/tempo/api/search   (GET only)

# R17 failover demo: the console keeps working while one API instance is down
docker compose stop api-1   &&   docker compose start api-1
```

After editing `backend/.env`, restart the API so it re-reads the key: `docker compose up -d --force-recreate api-1 api-2 lb`.

### 7.3 Run without Docker (development)

```bash
cd backend && python -m pip install -r requirements.txt
# optional: hosted speech for the chat's voice (edge-tts read-aloud, no key; ~60 MB)
python -m pip install -r requirements-speech.txt
python -m uvicorn app.api.main:app --port 8080
cd frontend && npm install && npm run dev        # http://localhost:5173 (proxies /api -> :8080)
```

No speech model is downloaded. Read-aloud uses the free Edge neural voices (no key, needs outbound HTTPS). For voice messages, set `GROQ_API_KEY` (a free key from console.groq.com/keys) in `backend/.env`; without it the browser's own speech recognition is used.

### 7.4 Deploy to a server (VPS)

The live demo runs on an Ubuntu VPS with Docker. Ports 80 and 8080 on that host belong to other apps, so `docker-compose.vps.yml` publishes **only the frontend, on :8096**; the API is reached through the same port under `/api`, and the load balancer is not exposed.

```bash
# from your machine: copy the committed code (the repo is private) and the key file
git archive --format=tar HEAD | ssh root@SERVER 'mkdir -p /opt/cha-bagan && tar -xf - -C /opt/cha-bagan'
scp backend/.env root@SERVER:/opt/cha-bagan/backend/.env && ssh root@SERVER 'chmod 600 /opt/cha-bagan/backend/.env'

# on the server
cd /opt/cha-bagan
docker compose -p cha-bagan -f docker-compose.yml -f docker-compose.vps.yml up -d --build
ufw allow 8096/tcp                       # if the firewall is on
```

Redeploy after a change: repeat the `git archive` copy, then the `docker compose … up -d --build` line. Uploads up to 5 MB and LLM calls of up to ~90 s are allowed by both nginx configs.

### 7.5 API docs for reviewers

Swagger UI is served at **`/api/docs`** through the console (`http://localhost:4000/api/docs` with Docker, `http://165.99.219.251:8096/api/docs` live) and at `/docs` directly on the API (`http://localhost:8080/docs`). Every request body and path parameter ships with **real, ready-to-run values** taken from the fixtures, in a dropdown:

| Endpoint | Ready-made examples |
|---|---|
| `POST /auth/login`, **Authorize** | `admin`/`admin123`, `sre`/`sre123`, `viewer`/`viewer123`, and a wrong password (401) |
| `POST /ingest/{scenario}` | A–H with their titles; then `INC-A`…`INC-H` in every `{iid}` |
| `POST /incidents/{iid}/approvals` · `/actions` · `/plan` · `/closure` | approve / reject; idempotency key `judge-INC-A-0001`; ladder edits; negative cases (422 / 409) |
| `POST /agent/run/{scenario}` | A–H, `Q` (prompt injection), `R` (faulty model); kill switch on/off; autonomy L0–L3 |
| `GET /observe` · `/correlate` · `/attribute-advanced` · `/verify-cause-symptom/{scenario}` | I–Q with titles; `variant:gitops-sync-window` for the saga |
| `POST /collect/fault/{scenario}/{fault}` | the four Collector faults |
| `POST /logs/analyze` | excerpts of the four sample logs: DB pool exhausted, Envoy UO overflow, OOMKilled crash loop, healthy baseline |
| `POST /chat` | about `INC-A`, the whole fleet, advanced scenario I, and the same question in Bangla (answered in Bangla) |
| `GET /chat/voice` · `POST /chat/transcribe` · `POST /chat/speak` | the languages and their speech engines; a voice message as text; a reply as WAV audio (English and Bangla examples) |

Suggested 60-second walk-through: Authorize as admin → `POST /reset` → `POST /ingest/A` → `GET /incidents/INC-A` → approve → execute → `POST /incidents/INC-A/verification` → close. Every one of these examples is exercised by an automated pass over the API (all return the documented status). Behind a reverse proxy the docs follow `X-Forwarded-Prefix`, so the schema's server URL and the Authorize token URL stay correct.

### Live mesh lab: a real failure from a real Git commit

`docker-compose.lab.yml` adds a small real mesh next to the platform: an **Envoy** sidecar in front of a
`ledger` service, a load generator (~120 req/s as payments-api), and a **GitOps sync** that applies a
DestinationRule from a GitHub repo (`mesh-lab/config-repo` is its template) to Envoy every 10 s.

```bash
# mesh-lab/.env (git-ignored): MESH_LAB_REPO=owner/cha-bagan-mesh-lab  MESH_LAB_TOKEN=<fine-grained token>
docker compose -f docker-compose.yml -f docker-compose.lab.yml up -d --build
```

Then, in a clone of the config repo, `./scripts/break.sh` lowers `maxConnections` 200 → 20 and pushes.
About 45% of calls fail with `503 UO`; the worker's detector (`app/lab.py`) sees the budget burn, builds
scenario `LAB-n` from the Envoy counters, the access log, the sync log and the repo history, and runs the
normal pipeline plus the bounded agent on it. A human change waits for **Approve** (30-min hold); a
`--bot` change at autonomy **L3** is reverted by the agent alone. The fix is a real field-level revert PR,
merged (`app/adapters/remediation/github_lab.py`); recovery is verified on fresh traffic. Console → **Live Lab**.

## 8. Demo roles

Seeded demo accounts (role switching is sufficient per the statement; production auth is out of scope):

| User | Password | Role | Can |
|---|---|---|---|
| `admin` | `admin123` | Platform Engineer | everything, including reset and the agent kill switch |
| `sre` | `sre123` | SRE On-Call | seed, approve/reject, execute, verify, close |
| `viewer` | `viewer123` | Service Owner / Manager | read only — every action button is disabled, the API returns 403 |

Override them with `backend/config/users.yaml` (`users: {name: {password, role, name}}`).

## 9. Data: seed and reset

- **Seed**: *Incidents* page → click a scenario card (A–H, each labelled with its name), or *Dashboard* → **Seed A–H**, or `POST /ingest/{A..H}`. Advanced scenarios I–Q replay through the Collector on the *Collect* page (`POST /collect/replay/{id}`) and are analysed on the *Analysis* page.
- **Reset**: *Incidents* → **reset all** (admin), or `POST /reset`. To wipe the Docker volume completely: `docker compose down -v`.
- Data persists in SQLite on the shared `appdata` volume, so it survives restarts and is shared by both API instances.

## 10. Using the console

| Page | What it shows |
|---|---|
| **Dashboard** | fleet KPIs, the eight-stage workflow funnel, error-budget burn per open incident, severity mix, recent incidents, platform health (Collector, dead-man's switch, kill switch, AI adapter) and R14 calibration |
| **Incidents** | scenario cards A–H with names, search/filter, and per incident: AI reasoning, honest indicator (R1), blast radius (R3), attribution with evidence chain and ruled-out causes (R2), plan + safety chain with Approve/Reject/Execute/Verify/Close (R4–R6), append-only audit trail |
| **Demo Simulator** | pick A–H and watch the platform run Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn against the live backend, with a stage spotlight and a live event stream; play/pause/step, 0.5×–4× speed, optional "act as operator". A runs end-to-end to RESOLVED; H/G/E stop safely and escalate |
| **Log Analyzer** | upload a real log (drag-drop, file picker or paste; up to 5 MB) or pick a sample. It parses Envoy/Istio access logs, nginx, JSON lines, OTLP JSON, Kubernetes events and plain text; measures the honest user-visible error rate (health checks and mesh-local rate limits excluded) against the 99.9% objective and says **goal met / not met** and whether it pages; detects the failure mechanism (pool overflow, no healthy upstream, OOM, crash loop, DB pool exhaustion, timeouts, TLS, DNS …) and picks the **root** over its symptoms (e.g. OOM → crash loop → gateway 503s); then the LLM writes an interpretation from the computed summary, citing line numbers you can click to jump to. Instruction-like text in the log is flagged and never followed; cited lines not in the evidence sample are dropped. "Ask AI about this log" opens the chatbot on the uploaded log. Sample logs: `backend/fixtures/samples/` (regenerate with `python -I backend/tools/make_sample_logs.py`) |
| **Bounded Agent** | **Live agent run**: pick a scenario, who chooses the tools (LLM / rules / auto) and a pace; steps stream in one by one with the model's own reason, the result, guard labels (refusals in red) and budget bars (steps, tool calls, real provider tokens). **Stop** flips the kill switch mid-run. When the run ends its proposal is attached to the incident and can be approved and executed from the same screen. Six one-click demos (A happy path, G controller conflict, Q prompt injection, R faulty model, kill mid-run, L3 with the hourly budget), autonomy/budgets/kill switch, quick runs and replayable stored trajectories. Every incident also has **Run agent on this incident** |
| **Analysis** | R8–R14 on scenarios I–Q: burn-rate ladder, correlation, mechanism-ranked attribution (verdict, discriminator, ruled-out, missing evidence), Git-saga remediation, cause+symptom verification, self-observability, calibration |
| **Collect** | Collector health and OTLP replay with tail-sampling + dedupe |
| **Ask CHA-BAGAN** (chat button, bottom-right) | a read-only chatbot that explains any incident, the whole fleet, or an uploaded log: why it happened, what was ruled out, why an action was held, what happens next. It has **voice**: the microphone button records a question and sends it as text, every answer has a **Read aloud** button, and a **language** menu picks the language of the question, the answer and the voice — Bangla (বাংলা), Hindi, Arabic and 17 more, or Auto to follow the question (see 10.2) |

**Language:** the console is available in **English and বাংলা (Bangla)** — the EN / বাংলা switch is in the header and on the login page and is remembered per browser (`frontend/src/i18n.tsx`). Navigation, page and card titles, statuses, buttons and the agent page are translated; evidence, reasons and model output stay as the platform wrote them.

The console uses a tea-green theme (Cha-Bagan means *tea garden*); red, amber and blue are reserved for severity.

### 10.1 Testing the Log Analyzer

Open **Log Analyzer**, drop in `test-logs/inventory-no-healthy-upstream.log` (3,001 lines of Istio access log; generated, seed 42) and click **Analyze log**. Expected:

| Check | Result |
|---|---|
| Verdict | **GOAL NOT MET**, pages (burn 80.78× vs. 14.4× threshold) |
| Dashboard vs. user-visible error rate | 8.57% vs. **8.08%** — 60 health checks and 31 mesh rate-limited requests excluded |
| Root cause | **No healthy upstream** (mesh layer), high confidence; *retries exhausted* shown as its symptom |
| Where | `inventory-service`, 257 errors; onset ≈ 08:15 UTC |
| Guardrail | instruction-like line **L2002** flagged and not followed |

The four built-in samples (pool overflow, OOM crash loop, DB pool exhausted, healthy baseline) are checked by `python -I backend/scripts/verify_logs.py`. The AI wording varies between runs; the numbers and the verdict are computed in code.

### 10.2 Voice and languages (chat)

| Step | What happens |
|---|---|
| **Record** | The microphone button in the chat box records up to 30 s (webm/Opus in Chrome and Firefox, AAC in Safari) and stops by itself at the limit; the square button sends sooner. |
| **Transcribe** | The recording goes to `POST /chat/transcribe`, where Groq's hosted Whisper (when `GROQ_API_KEY` is set) detects the language itself and returns text. The text is sent as an ordinary question. When the API has no engine for the language, or its engine fails, the console uses the browser's own speech recognition (Chrome, Edge, Safari). |
| **Answer** | `POST /chat` receives the chosen `language` (`auto` by default). With an LLM the answer is written in that language, or in the language of the question on `auto`; service names, commits and numbers stay exactly as the record prints them. Without an LLM the rules explainer answers in English or Bangla. Every answer returns `lang`, the language it is written in. |
| **Read aloud** | **Read aloud** under an answer calls `POST /chat/speak` one paragraph at a time, so playback starts before a long answer is fully synthesised; the button becomes **Stop**. Numbers are spelled out as words and service names and commits are read by an English voice, because each neural voice reads one script. When the API has no voice for the language, or it fails, the browser's own voices read the answer. |

The audio is transcribed and dropped; it is never stored. `GET /chat/voice` returns the live list of languages and engines. With the default `CHA_SPEECH_ENGINE=auto`:

| Language | Voice message (speech to text) | Read aloud (text to speech) |
|---|---|---|
| All 20 menu languages, Bangla included | Groq Whisper when `GROQ_API_KEY` is set, otherwise the browser's recognition | Edge neural voices (no key); the browser's voices if the service is unreachable |
| English, Chinese | Groq Whisper, then z-ai if configured | Edge first, then z-ai if configured |

Edge text-to-speech is a free, unofficial Microsoft endpoint: it needs outbound HTTPS to speech.platform.bing.com and can change or rate-limit without notice, in which case the browser's voices read the answer. Numbers are read as words of the reply's language in Bangla, English, Arabic, Thai, Korean, Russian, Spanish, French, German, Portuguese, Telugu and Kannada; in other languages they are read in English. `backend/scripts/verify_speech.py` checks the routing, the fallbacks and the endpoints with stand-in engines.

## 11. AI approach

1. **Deterministic core decides; the model explains.** Indicator, attribution, severity, the safety chain and every state transition are computed in `backend/app/core` (no model involved). This is what makes results reproducible and testable.
2. **LLM Reasoning adapter** (`backend/app/adapters/reasoning/llm.py`) writes the operator-facing narrative from the computed facts. Rates are sent pre-formatted as percentages. Output must parse as JSON against a fixed schema or the adapter **fails closed** to the rules narrative.
3. **Guardrails as code, not prompt (R16).**
   - *INPUT*: log/commit/PR text is wrapped as `<untrusted>` data and scanned in code for injection patterns; only that code scan can flag injection.
   - *OUTPUT*: schema validation; the model may **lower** confidence but never raise it above the computed attribution.
   - *POLICY / BUDGET*: the bounded agent (`backend/app/agent.py`) can only call allowlisted typed tools; the safety chain decides execution; identical-plan loops and tool budgets stop the agent and escalate. The kill switch drops it to L0.
   - *Who chooses the next tool*: a planner port. `RulesPlanner` (deterministic, default for tests and the fallback) or `LLMPlanner` (`backend/app/adapters/planner/llm.py`): OpenAI or Anthropic native tool calling, one allowlisted tool per turn with a one-line reason. The model only chooses and explains; every number comes from the core. Refusals (tool not allowlisted, a conclusion before evidence, an action other than the ladder's, a write without L3 + dry run) are recorded as red steps and fed back so the model must choose again; the same call more than twice is a loop and stops the run; a model error or timeout switches the run to rules mid-run, labelled. LLM runs are replayed from their recorded choices without calling the model.
   - *Live runs*: `POST /agent/runs` starts a run in the background and returns its id; `GET /agent/runs/{id}/stream` streams it as Server-Sent Events (`step`, `state`, `done`). Every step is written to the shared store first, so whichever API instance the load balancer picks can stream it. `GET /incidents/{id}/agent` returns the agent's latest proposal for an incident. `POST /agent/run/{scenario}?planner=llm|rules|auto` is the synchronous form.
4. **Ask CHA-BAGAN chatbot** (`backend/app/chat.py`, `POST /chat`) answers only from a compact record of the incident (indicator, attribution + evidence, blast radius, plan + safety chain, audit trail). It has **no tools** — it cannot approve, execute or close; asks to act are answered with which role/button does it. Questions are treated as untrusted data and instruction-like text is flagged. If the LLM is unavailable a deterministic rules explainer answers from the same record. The answer follows the operator's language: with an LLM the system prompt names the language (the one chosen in the console, or the question's own) and asks for identifiers to be kept as they are; the rules explainer has English and Bangla wording; and every answer says which language it is written in, which picks the voice that reads it aloud (10.2).
5. **Log Analyzer** (`backend/app/logs.py`, `POST /logs/analyze`): parse → measure → detect → explain. Parsing, the error rate, the goal verdict and mechanism detection are deterministic; the model only writes the interpretation from the computed summary plus a bounded sample of lines (wrapped as `<untrusted>`). The goal line is always the computed one, the model cannot raise confidence above the detector's, and cited line numbers not in the sample are dropped. If the model fails, the rules interpretation is shown.
6. **Reinforcement learning from human triggers** (`backend/app/learning.py`, settings in `backend/config/agent.yaml` → `learning:`). A tabular contextual bandit (one-step RL). The context is `<object kind>.<field>|<severity>` (e.g. `DestinationRule.maxConnections|SEV-1`), the arm is the proposed ladder action, and every human decision is a reward: approve +0.5, reject −1, verified recovery +1, failed recovery −1, close +0.3, 👍 +1, 👎 −1. Update: `Q ← Q + α(r − Q)`, α = 0.3, stored in SQLite (`rl_q`, `rl_events`) so both API instances share it.
   - **Effect:** when humans keep scoring an action badly in a context (Q ≤ −0.3 over ≥ 2 decisions), a later incident in that context is **demoted from auto-run to approval**, with a failed `learned_human_preference` guard in the safety trail. Alternatives are ranked by learned value for the operator.
   - **Operator corrections (R14):** on *Analysis → R10*, "this is the cause" gives that candidate's change (source + path + field, never a SHA) +1 and the wrongly ranked top candidate −1 (capped at ±2). Later attributions add this bonus to the rule score and show both numbers.
   - **Safety:** learning is advisory and conservative-only. It never explores by trying actions, never raises autonomy, never skips a guard, never approves or executes. Q is a learned value, not a probability. No neural network is trained.
7. **Scores & decision trace** (`backend/app/scores.py`; `GET /incidents/{id}/scores`, `GET /analysis/scores/{scenario}`, and `scores` inside every Log Analyzer report). Shown on the incident page, the Analysis page and the Log Analyzer:
   - **SLI** = 1 − user-visible failed/total; **SLO** from config; **error budget** = 1 − SLO; **burn** = error rate ÷ (1 − SLO); **budget consumed** = failed ÷ (rps × 30 days × (1 − SLO)) (scenario A: 1.64%, as in Appendix C); **days to exhaust** = 30 ÷ burn.
   - **Correlation:** phi coefficient between each request factor (canary, mesh rate-limited, retried, after the change, route) and failure for A–H (B → canary 0.975, C → rate-limited 0.992, D → retried 0.80); Pearson r between the incident's per-minute 5xx and each counter, and between a step at each change's time and the errors, for I–Q; Pearson r between each mechanism's hits and the error timeline for uploaded logs.
   - **Cosine similarity:** bag-of-words cosine between the failure signature and each candidate change (and between incidents, for "similar incidents"). It is a supporting signal only: in scenario I the app deploy correlates in time (r 0.93) but the mechanism ranks it below the pool commit.
   - **Decision trace:** one row per decision with score, threshold, rule and result. The chatbot receives it and, when asked "why" or about a score, walks through it (the rules explainer does the same without an LLM).
8. **Local ML layer: ML proposes, rules verify, humans decide** (`backend/app/ml/`, design in [`docs/best-solution-ml.md`](docs/best-solution-ml.md)):
   - **M1 semantic similarity:** `all-MiniLM-L6-v2` (Apache-2.0), quantized ONNX, about 23 MB, CPU, ≈200 lines/s. Gives a meaning-level cosine next to the word cosine. Supporting signal only.
   - **M2 log → failure mechanism:** an MLP on M1 embeddings, trained by `backend/ml/train_log_classifier.py`. **Held-out macro-F1 0.73 on phrasings never seen in training** (template-level split); 17/17 hand-written challenge lines. See [`docs/model-card-m2.md`](docs/model-card-m2.md).
     - It reads only lines no rule matched.
     - Every proposal passes a rule verifier: known mechanism, score ≥ 0.5, Envoy flag wins, ≥ 3 agreeing lines, ML alone ≤ medium confidence.
     - Its agreement check found a real regex bug: `ejected` matched inside "rejected".
   - **M3 change intent:** the LLM (keyword rules as fallback) reads the attributed commit, e.g. CFG-014 "hotfix" → *deliberate mitigation*. It may only add caution (auto → approval), never remove a guard.
   - Shown on each incident ("AI at work") and in the Log Analyzer ("Local ML reading"). `GET /ml/status` returns the model status and metrics. Try `test-logs/novel-wording-db-saturation.jsonl`: rules find nothing; ML finds the DB saturation.
9. **Provider**: OpenAI (default) or Anthropic, chosen by `LLM_PROVIDER`.

## 12. External dependencies

- **Runtime**: Python 3.11, FastAPI, Uvicorn, PyYAML, Jinja2, `openai` (and optionally `anthropic`) — see `backend/requirements*.txt`; React 18, framer-motion, lucide-react, Tailwind CSS, Vite — see `frontend/package.json`. Voice (optional): `edge-tts` (free Edge neural voices), `av`, `num2words`; Groq Whisper over HTTPS for voice messages — see `backend/requirements-speech.txt`.
- **Infrastructure (Docker)**: nginx (load balancer and static frontend), OpenTelemetry Collector, Prometheus, Loki, Tempo, Grafana (`backend/stack/`).
- **Hosted service (optional)**: an OpenAI (or Anthropic) API key for the LLM narrative and chatbot. Without it everything still works on the rules adapter. Voice needs no key for read-aloud (Edge voices); a free Groq key is optional for voice messages; z-ai (English and Chinese only) is optional too.

## 13. Attribution

- Problem statement, baseline fixtures (scenarios A–H, I–Q, the LLM-fault fixture) and acceptance case lists: AI Builders Hackathon 2026 organisers (MU CSE Fest, Metropolitan University, Sylhet; powered by Phitron). All names, services and records are fictional.
- Open-source libraries listed in Section 12, under their respective licences. Fonts: Inter and JetBrains Mono via Fontsource.
- AI assistance: parts of the code and documentation were written with Claude Code (Anthropic); commits carry a `Co-Authored-By` trailer.

## 14. Known limitations

- **Remediation is simulated.** Actions (roll_back, revert PR, etc.) are recorded with idempotency keys and verified against the fixtures; nothing is applied to a real cluster or Git remote.
- **Fixtures bound some Part II checks.** Scenario N's fixture has a single route, so *"blast radius limited to those routes"* is not checked beyond the latency-vs-availability split; scenario O's fixture has no per-service alert stream, so *"one incident"* is checked as *one upstream cause*. Organiser-held calibration ground truth is not in the repo.
- **Approval timeout** (10 min by default, `PUT /agent/approval-timeout`) is real: an incident left waiting for approval on the live server escalates when the time runs out. Re-ingest it (`POST /ingest/{scenario}`) or press *Resume* to bring it back.
- **Agent token budget** adds the provider's reported tokens for every LLM planner call to an estimate of tool arguments and results (about 4 characters per token); the rules planner makes no model call, so its count is the estimate alone.
- **Voice.** Read-aloud and Groq transcription depend on third-party free services reached over the internet (Edge TTS is unofficial and may change or throttle; Groq's free tier has rate limits). Neither was exercised against the live services in the build environment: the engines were checked with stand-in servers and a real MP3-to-WAV decode, so listen to Bangla output and try a Bangla voice message before relying on it.
- **Storage**: shared SQLite is fine for the demo and for two API instances; swap to Postgres for real load.
- **Auth**: seeded demo accounts with HMAC tokens — not production identity.
- **Log Analyzer** detection is pattern-based (Envoy response flags + message signatures). A log without HTTP status codes cannot be measured against the goal — the page says so instead of guessing. Sample and test logs are generated, not captured from a live cluster. Uploads are limited to 5 MB.
- **Live demo**: plain HTTP on port 8096; the demo accounts are public, so anyone with the link can use the configured OpenAI key. The Collector and its backends have no published ports; Grafana (anonymous, read-only viewer), the Prometheus UI and the Loki/Tempo read APIs are reachable through the console at `/grafana/`, `/prometheus/`, `/loki/` and `/tempo/` (GET only for Loki and Tempo).
- **Local ML** (M2) is trained on phrasings we wrote, not real customer logs: 73% macro-F1 on unseen wording, so it never decides alone. Weakest classes are `dns_error`, `no_healthy_upstream` and `none`. The API image is about 150 MB larger (onnxruntime + model).
- **Reinforcement learning** is a small tabular bandit learned only from demo decisions; with few samples it changes little, and it is deliberately limited to making decisions more conservative. `POST /reset` keeps what was learned; `POST /learn/reset` (or *Analysis → reset learning*) clears it.
- **LLM output** is non-deterministic in wording; all *decisions* are deterministic and guarded in code.

---

All dates and times in this project use **Bangladesh Standard Time, UTC+6**. Timestamps are stored normalised to UTC and displayed in BST.
