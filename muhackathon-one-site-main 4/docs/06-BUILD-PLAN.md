# 06 · Build Plan — 24 Hours, 3–4 People

Strategy: **build one complete vertical slice first** (Scenario A, fixture adapters, R1→R6 chain, minimal UI), then widen to R7–R17 and scenarios B–R. The statement is explicit: "Build one complete chain first — observe, attribute, decide — then improve AI quality, safety classification and the operator view." A working narrow chain always beats a broad half-built one.

## 1. Golden rules

1. **Vertical slice before breadth.** Scenario A end-to-end (detect→attribute→propose→approve→execute→verify→close) before touching B–R.
2. **Hard-code nothing** the judges will change: SLO, windows, exclusions, thresholds, emergency pattern — all config.
3. **The core stays pure.** The architecture test runs from hour 2 and must stay green.
4. **Fixtures first.** Nothing works without them and they are NOT shipped — generate them in Phase 0.
5. **Record every decision.** Persistence + history from the first slice; retrofitting an audit trail is painful.
6. **Label evidence honestly** (14D: implemented / simulated / measured / proposed) as you go, not at the end.

## 2. Team roles (3–4 students)

| Role | Owns | Primary docs |
|------|------|--------------|
| **A — Core/Domain** | `core/` (SLO, exclusions, attribution, blast, ladder, safety chain, lifecycle, guardrails), arch test | 02, 03 |
| **B — Adapters/Infra** | fixtures + `make_fixtures.py`, telemetry adapters, OTel Collector, Postgres, outbox, Traefik, docker-compose, R17/R7 | 04, 05 |
| **C — Agent/AI** | Reasoning port (LLM/rules/fault), bounded agent loop, tools, guardrail layers, R15/R16, calibration R14 | 02 (R10/R14/R15/R16), 03 §5 |
| **D — UI/Demo/Evidence** | operator UI, live dashboard, history/trajectory replay, demo script, 14D evidence doc, ADRs, C4 | 07 |

(With 3 people: D's UI merges into A/B part-time; keep the dashboard minimal but real — 14B's dashboard + 14D's evidence are the cheapest Implementation-Quality marks.)

## 3. Phased timeline

### Phase 0 — Foundations (H0–H3) · everyone
- [ ] Repo skeleton (module layout, doc 03 §9), docker-compose up with empty services, CI lint.
- [ ] **`fixtures/make_fixtures.py` + Scenario A** compact+verbose, `index.json`, record counts per doc 04. Reproduce **14.2% from both the metric path and the request path**, and **0.7% edge** with canary excluded.
- [ ] Postgres schema: events, outbox, projections (incidents, plans, history).
- [ ] Core skeletons + **architecture test** (import-linter) green.
- [ ] `config/slo.yaml`, `config/exclusions.yaml`, `.env.example`.
- **Milestone M0:** `make seed SCENARIO=A` loads data; arch test green; compose topology boots.

### Phase 1 — The vertical slice, R1–R3 (H3–H9)
- [ ] **R1** indicator with 3 exclusions (Strategy+Spec), 30-day budget, multi-window ladder, config-driven. Show each exclusion's removed count + recomputed indicator.
- [ ] **R2** attribution: object/field/old/new/change, 503-vs-429 classifier, evidence links, decline path. Rules adapter first; LLM adapter in Phase 3.
- [ ] **R3** blast radius, internal-vs-user-visible, amplification factor, severity from impact.
- [ ] Lifecycle state machine DETECTED→ATTRIBUTING→ATTRIBUTED; history events persisted.
- [ ] API: `/incidents`, `/incidents/{id}`, `/observations`, `/slo` with the error contract (doc 04 §6).
- [ ] Minimal UI: incident list + one incident view (indicator, exclusions, attribution, evidence).
- **Milestone M1:** Scenario A shows honest indicator + exclusions + correct attribution (`DestinationRule/ledger-service`, `maxConnections` 200→20, commit `a41f9c2`) with evidence, in the UI.

### Phase 2 — Decide, Remediate, Verify, Close, R4–R6 (H9–H14)
- [ ] **R4** recovery ladder + **safety chain** (Chain of Responsibility, doc 03 §3): human-recency, emergency, self-heal ownership, idempotency, reversibility, blast, autonomy.
- [ ] **R5** execution: Command+Saga, idempotency key + replay (record, not drop), never auto-revert recent human/emergency change, audit trail.
- [ ] **R6** verify (indicator must recover before closure) + closure refusal without verification + escalation on failed remediation. Platform self-status readable while monitored service is down.
- [ ] UI: plan view, approval buttons, verify/close, history timeline.
- **Milestone M2 (CRITICAL — this is the minimum complete build R1–R6):** Scenario A runs the **whole chain** to a verified, recorded closure, and a replayed action applies once. **Commit + tag `r1-r6-complete`.** If time runs out, we have a submittable system.

### Phase 3 — AI substance + scenarios B–H (H14–H18)
- [ ] **LLM adapter** for the 4 load-bearing jobs; JSON-schema output; evidence-id validation; no invented probability; rules fallback.
- [ ] Scenarios **B** (canary), **C** (limiter/429), **D** (retry amplification), **E** (one pod → SEV-2), **F** (recent human change held), **G** (two controllers fight → refuse/escalate), **H** (remediation fails → escalate). Each via replay, each with its acceptance check.
- [ ] Config knobs proven: change objective in `slo.yaml`, watch burn/tier move.
- **Milestone M3:** all 8 baseline scenarios demonstrate their Section-13 expected behaviour.

### Phase 4 — Part II required: R7–R17 (H18–H22)
Parallelise across B (R7/R17/R13), A (R8/R12), C (R9/R10/R11/R14/R15/R16).
- [ ] **R17** 2 API instances behind Traefik, separate worker, health/readiness on dependency state, idempotency+outbox in shared store; kill one instance mid-incident.
- [ ] **R7** real OTel Collector pipeline live; 90s outage degraded mode, no double-count.
- [ ] **R13** platform self-observability + 3 alerts (14B) firing and clearing; dead-man's switch.
- [ ] **R8** 72h 1-min counters, counter resets, latency SLI, per-merchant SLI (M-1007), low-traffic guard, no-data alert.
- [ ] **R9** query-based evidence (PromQL/LogQL/TraceQL), join by trace_id/x-request-id, gaps reported, bounded query load.
- [ ] **R10** response_flags×reporter classification, 4 change sources, mechanism-not-recency ranking, author/merger/bot/service-account split.
- [ ] **R11** Git-PR Saga with compensations, sync-window awareness.
- [ ] **R12** cause-removed AND symptom-resolved with hold period; metastable storm (M) handling.
- [ ] **R15/R16** bounded agent through typed tools, autonomy L0–L3, kill switch, guardrail layers; Scenarios **Q** (injection flagged) and **R** (faulty model rejected, budget stops loop).
- [ ] **R14** calibration metrics + post-incident review + reuse operator corrections.
- [ ] Advanced scenarios **I–P** as time permits (I,J,K,L,M,N,O,P).
- **Milestone M4:** R7–R17 demonstrable; swap-live works for ≥1 port.

### Phase 5 — Evidence, docs, demo, freeze (H22–H24)
- [ ] 5 ADRs + C4 context/container diagram.
- [ ] 14D evidence section: environment, workload, steps, expected/observed, logs, limitations; every result labelled.
- [ ] README complete (setup, config, startup, demo roles, reset/seed, AI approach, external deps, attribution, known limitations).
- [ ] Final readiness checklist (doc 07 §4) all ticked.
- [ ] **Freeze:** identify the final commit hash to judges. No source/prompt/model changes after freeze (Section 15) — only running the app + entering demo records is allowed.
- **Milestone M5:** frozen, demonstrable, submittable.

## 4. Priority ladder if time is short (drop from the bottom)

1. R1–R6 + Scenario A (M2) — **never drop; this is the required minimum.**
2. Scenarios B–H (M3) — strongly weighted (Functionality + AI Integration).
3. R17 + R7 + R13 (M4 infra) — Part II required; 14B dashboard is cheap marks.
4. R15/R16 agent + Q/R — Part II required; high innovation marks.
5. R8/R9/R10/R11/R12/R14 depth.
6. Advanced scenarios I–P.
7. 14A–14D polish beyond what R13/R17 already give.

> Every team "must do" R1–R6; "no team is penalised for not reaching 14A", but Part II (R7–R17) **is** required and takes precedence. Realistically: land M2 solid, then push as far into Phase 4 as the team can, keeping the demo coherent.

## 5. Demo narrative (3-minute live demo + 2-minute Q&A, Section 15)

1. Open Scenario A. Show the dashboard: raw 14.2% vs honest edge indicator, exclusions applied, burn rate (both windows), budget remaining.
2. Show the attribution: object/field/old/new/commit with evidence links opening the series/log/span.
3. Flip to Scenario B live: canary excluded, indicator ~unchanged, no page — "the dashboard was lying."
4. Scenario F: platform **refuses** to auto-revert a recent human change, shows author + age + reason.
5. Scenario G: platform detects the self-heal controller and **escalates** rather than fighting it.
6. Approve a plan, execute, **verify** recovery, close — show the history timeline and budget consumed.
7. Agent trajectory replay; press the **kill switch**; Scenario Q injection flagged.
8. Kill one API instance — UI keeps working (R17).
9. Change the objective in config — burn rate and tier decisions move on the same data (R1).

---

Next: [`07-TESTING-AND-EVIDENCE.md`](07-TESTING-AND-EVIDENCE.md).
