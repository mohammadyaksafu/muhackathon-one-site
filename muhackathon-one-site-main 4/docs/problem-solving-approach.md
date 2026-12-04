# Problem-Solving Approach — CHA-BAGAN OPS AI

> Companion to [`problem-understanding.md`](problem-understanding.md).
> References like **§5 R1, p.14** point to `[Final]CHA-BAGAN OPS AI - AI Builders Hackathon 2026.pdf`.
>
> **Every segment below has four parts:** what the statement asks → how we approached it → where it lives in the code → status and evidence.
>
> **Status legend:**
> - ✅ implemented and verified
> - 🟡 partial, or simulated on fixtures
> - ⬜ not built
>
> The 🟡 and ⬜ rows are the honest gaps.

---

## 0. Guiding principles (the decisions that shape everything)

| # | Principle | Why (statement reference) |
|---|---|---|
| P1 | **Rules decide, AI explains, humans approve.** Every decision is deterministic code. The LLM writes explanations and interpretations. Risky actions and closure need a human. | Guardrails "must be code outside the model; a prompt is not a guardrail" (§20, p.44). No invented probabilities (§7, p.20). Closure is a human act (§9, p.22). |
| P2 | **Fail closed.** If the model fails, times out or returns bad JSON, the rules adapter answers from the same facts. Nothing blocks. | "A clear status when AI processing is unavailable … original input preserved" (§7, p.20); the Circuit Breaker pattern (§19, p.43). |
| P3 | **Configuration, not constants.** The objective, window, exclusions, ladder, holds, autonomy and budgets live in YAML. | "Hard-code nothing … judges will change the SLO" (§4.6, p.14; R1, p.15). |
| P4 | **Decline rather than guess.** Attribution returns `attributed=false` with the missing evidence named. | "A platform that confidently names the wrong service is worse than one that admits it does not know" (p.6). |
| P5 | **No hard-coded outcomes.** Logic keys on mechanisms and fields, never on record IDs or SHAs. Tests assert behaviour, not IDs. | "A platform that pattern-matches on REQ-00001 scores nothing" (A.5, p.39; §21). |
| P6 | **Build one complete chain first, then deepen.** Scenario A end-to-end, then B–H, then Part II. | "Build one complete chain first — observe, attribute, decide" (§1, p.3; §4.6, p.13). |

---

## 1. Segment: Data intake and fixtures (§10, Appendix A, p.24, p.35–39)

**Asked**

- Replay the supplied fixtures into the platform and **detect** incidents from them. Loading a fixture is not the same as detecting an incident (p.10).
- Decode the columnar request rows.
- Compute the indicator from **both** the request path and the metric path.

**Approach**

- A **fixture adapter** expands `scenario-*.compact.json` into named records. IDs are derived as `REQ-00001`; timestamp offsets are added to `window.start`.
- Timestamps are normalised to UTC and displayed in BST (+06:00).
- `POST /ingest/{scenario}` runs the full chain on the replayed data. Nothing is precomputed.
- Advanced scenarios I–Q come from `fixtures/advanced/`; the faulty-model replay comes from `fixtures/agentic/llm-faults.json`.

**Where**

- `backend/app/adapters/fixtures.py`
- `backend/app/service.py` (orchestration)
- `backend/fixtures/`

**Status** ✅ All A–H ingest and run the chain. The organiser's `tools/check_fixtures.py` passes.

---

## 2. Segment: Observe — honest indicator (R1; Decision 1; §5, p.14–15; Appendix C)

**Asked**

- SLI = successful ÷ total **user-visible** requests at `gateway-edge`, excluding canary, mesh-rejected and retried attempts.
- Show the per-exclusion counts and the SLI **without** each exclusion.
- A 30-day budget, and burn from the **four-tier two-window ladder**.
- Changing the objective recomputes from stored data, with no re-ingest.

**Approach**

1. Exclusions are **Specification objects** built from `config/slo.yaml` (`canary-route`, `mesh-local-rate-limit`, `retried-attempt`). Each one reports `removed` and `removed_errors`.
2. `compute_indicator` returns the raw rate, the user-visible rate, the burn (user rate ÷ (1 − objective)), whether it pages, and a `without_exclusion` map (the "what if this rule were off" rate).
3. The ladder (14.4×/6×/3×/1× with 1h/5m … 3d/6h) is read from config. All four tiers are treated as paging, as the FAQ allows (p.34).
4. **Errata #5** (a 5-minute fixture has no long window): we label the result "point burn shown" (`window_note`) instead of pretending a 1-hour window exists.
5. The **two-path rule** is checked: the same numbers come from request rows and from metric series (`http_requests_total` / `errors_total`).

**Where**

- `backend/app/core/slo.py`
- `backend/config/slo.yaml`
- `backend/scripts/verify_r1.py`

**Status** ✅ `verify_r1.py` → **ALL R1 CHECKS PASS** against `cases-part1.json`:

| Scenario | Result |
|---|---|
| A | 14.2% / 142× |
| B | 14.2% raw → **0.70%** user-visible / 6.98× (no page) |
| C | 30.35% → **0.50%** |
| D | 11.1% → **4.0%** |
| E | 0.04% |

---

## 3. Segment: Attribute — object, field, change, evidence (R2; Decision 2; §5, p.15–16; Appendix B)

**Asked**

- Name the object, field, old value, new value and change event, with ≥1 metric, ≥1 log and ≥1 span.
- Separate overflow, ejection, deadline exceeded, genuine error and 429 shedding.
- Decline when the evidence is thin.
- Never name "the nearest service".

**Approach: mechanism first, then the change**

1. **Find the mechanism:** the dominant Envoy `response_flags` value carrying the 5xx volume.

   | Flag | Mechanism | Points at |
   |---|---|---|
   | `UO` / `UC` | pool overflow / termination | `DestinationRule.connectionPool` |
   | `UH` | host ejection | `DestinationRule.outlierDetection` |
   | `UT` | 504 timeout | `VirtualService.timeout` |
   | `URX` | retries exhausted | `VirtualService.retries` |
   | `RL` | rate limited | **not an application failure** |

   Overflow counters (`cx_overflow`, `rq_pending_overflow`) corroborate the mechanism.
2. **Find the change:** the revision on that object and field family **inside the incident window**.
3. **Link the evidence:** metric, log, trace span and config revision, each with its own ID.
4. **Rule out alternatives:**
   - pod failure (all replicas Ready?)
   - client timeout (any `UT`/504?)
   - older revisions (before the onset?)
5. **Decline:** if only a correlation exists, return `confidence="correlated"`, a `decline_reason` and the `missing_evidence`.

**`fx-rates` trap:** objects are matched by the **mechanism plus the field family on the edge-path upstream**, never by name similarity.

**Where**

- `backend/app/core/attribution.py`
- `backend/scripts/verify_chain.py`

**Status** ✅

- **A** → `DestinationRule/ledger-service` `trafficPolicy.connectionPool.tcp.maxConnections` 200→20, `a41f9c2`, `farhana.akter`, 6 evidence links, 3 alternatives ruled out.
- **D, E and H** correctly **decline**.

---

## 4. Segment: Decide (part 1) — blast radius and severity (R3; §5, p.16–17)

**Asked**

- Affected services and routes, user-visible count and rate.
- Internal vs. user-visible rate, and retry amplification from counters.
- Severity from impact and burn, never from how loud the symptom is.

**Approach: an explainable severity rule (§8 allows one, p.21)**

| Severity | Rule |
|---|---|
| **SEV-1** | Pages (burn ≥ 14.4×) **and** user-visible errors > 0 |
| **SEV-2** | Confined to one replica (pod named) **or** confined to an excluded subset (canary or shed) while the user-visible rate is inside the objective |
| **SEV-3** | Attributed config or health anomaly with no measured user impact |
| **UNATTRIBUTED** | Anomaly, but no supported cause |

- **Amplification** = failed attempts ÷ user-visible failed requests (D gives 3).
- The budget is charged on the **user-visible** rate only.

**Where:** `backend/app/core/blast.py`

**Status** ✅

| Scenario | Severity |
|---|---|
| A, D, F, G, H | SEV-1 |
| B, C | SEV-2 (subset) |
| E | SEV-2, pod named, service not blamed |

---

## 5. Segment: Decide (part 2) — recovery ladder and safety chain (R4; Decision 3; §6, p.17; §19 Chain of Responsibility)

**Asked**

- Ladder-level actions, each with idempotency class, reversibility and blast radius.
- Hold non-idempotent actions.
- **Refuse** a self-heal conflict, naming the controller.
- Never roll back a recent human change.

**Approach: a Chain of Responsibility with seven guards, in order**

| # | Guard | Fails when | Result |
|---|---|---|---|
| 0 | kill_switch | kill switch on | hold (L0) |
| 1 | human_recency | a **human** changed the target **< 30 min** ago (`human_change_hold_minutes`) | await_approval |
| 2 | emergency | the commit matches `^EMERGENCY-` | await_approval |
| 3 | self_heal_ownership | the target path (`infra/mesh`) is owned by a self-heal controller (`argocd`) | **escalate** |
| 4 | idempotency | the action is not idempotent | await_approval |
| 5 | reversibility | the action is irreversible | await_approval (never auto) |
| 6 | autonomy_level | the action's allowed level is too low; model output can **never raise** it | await_approval / escalate |

- Every guard writes pass/fail and a reason to `guard_trail`. **The first refusal sets the disposition**, and the UI names that guard.
- Actions come from the ladder: retry → refresh → circuit-break → fall back → roll back → quarantine → escalate. We never start with "restart".

**Where**

- `backend/app/core/remediation.py`
- `backend/config/slo.yaml` (`safety:`)
- `backend/config/agent.yaml` (`autonomy:`)

**Status**

- ✅ A and F → `await_approval` (human_recency: 4 min and 22 min).
- ✅ G → `escalate` (ArgoCD self-heal; flapping loop named).
- ✅ B → `auto` (all guards pass).
- ✅ D, E and H → escalate (no reversible action).
- 🟡 Plans usually hold **one** primary action, not a full multi-rung ordered ladder.
- 🟡 The "sync window" and "blast radius" guards from the §19 chain are not separate guards.

---

## 6. Segment: Remediate — idempotent execution and audit (R5; §6, p.17–18; §12, p.26–27)

**Asked**

- Execute only approved actions.
- A replay has no second effect and is **recorded**.
- Audit the actor, time, evidence and outcome.
- Validation order: idempotency **before** state.

**Approach**

- `POST /incidents/{id}/actions` with an `idempotency_key`. Keys live in the **shared SQLite store**, so either API instance can answer a replay with the original outcome (HTTP 200) and record an `action_replayed` history event.
- Refusals carry reasons: missing approval, wrong status, recent human change.
- Remediation is **simulated**, as the statement allows (p.10).

**Where**

- `backend/app/service.py`
- `backend/app/adapters/store.py`
- `backend/app/api/main.py`

**Status**

- ✅ Approve → execute → replay suppression → audit trail.
- 🟡 Execution is inline in the request handler: there is **no separate worker or transactional outbox** (§14A, §19).

---

## 7. Segment: Verify and close (R6; §6, p.18; §9 lifecycle, p.21–23)

**Asked**

- Close only after a recorded verification **and** a human closure.
- A failed remediation **escalates, never loops**.
- The platform stays readable while the monitored service is down.
- Budget consumption is recorded at closure.

**Approach**

- A **State machine** with a transition table:
  - `RESOLVED` is reachable only from `VERIFYING`;
  - closing without a verification is refused and recorded;
  - `RESOLVED → ATTRIBUTING` allows a reopen.
- **H:** the prior revision is broken too, so there is no reversible action → `ESCALATED` with the evidence bundle.
- History is append-only and every meaningful event is written (§9 event list).

**Where**

- `backend/app/core/lifecycle.py`
- `backend/app/service.py`

**Status**

- ✅ A runs to RESOLVED in the console and the Demo Simulator.
- ✅ H escalates.
- ✅ Data persists across restart (SQLite volume).

---

## 8. Segment: AI integration (§7, p.19–20; FAQ, p.33–34)

**Asked**

- At least one substantive AI step in the chain (not a bolted-on chat).
- Show the evidence and the unknowns.
- Let the operator correct suggestions.
- A clear status on AI failure.
- No invented probabilities.
- Explain the model, its input and output, where rules decide, and one limitation.

**Approach**

| Where AI sits | What it does | Guarded by |
|---|---|---|
| Reasoning adapter (`llm.py`) | Writes the operator narrative from **computed** facts. Rates are pre-formatted as %. JSON `{narrative, confidence, injection_detected}`. | Schema check; confidence **capped** at the computed level; injection flagged **only by the code scan**; fallback to the rules adapter |
| Bounded agent (`agent.py`) | Observes, plans and acts through typed tools | Allowlist, budgets, safety chain, autonomy (§12 below) |
| Chatbot "Ask CHA-BAGAN" (`chat.py`) | Explains an incident, the fleet or an uploaded log | **No tools**: cannot approve, execute or close |
| Log Analyzer (`logs.py`) | Interprets real uploaded logs | Goal line always computed; citations outside the sample dropped |

- **Model:** OpenAI `gpt-5.4-mini-2026-03-17` (Anthropic supported). Selected by `CHA_REASONING=llm|rules|fault`.
- **Not trained or fine-tuned:** the FAQ says training is not required (p.33). Rules and thresholds were **tuned against the acceptance cases** using the verify scripts.
- **Observed limitations and how we handled them:**
  - The model falsely flagged injection on D and E and inflated confidence → flagging is now code-only and confidence is capped.
  - The model printed fractions instead of percentages → rates are pre-formatted.

**Status**

- ✅ Narrative, fallback, chatbot and log interpretation.
- 🟡 "Correct a suggestion before confirming" exists through approve and reject, but **attribution correction is not recorded as a reusable correction** (see R14).

---

## 9. Segment: Collect — real OpenTelemetry (R7; §18, p.41)

**Asked:** a real OTel Collector; handle the injected pipeline faults; a 90 s outage in degraded mode without double-counting.

**Approach**

- A separate stack: OTel Collector → Prometheus, Loki and Tempo, plus Grafana.
- `collect.py` replays fixtures through OTLP, tail-samples error traces, dedupes, and labels degraded mode when the Collector is unreachable.

**Where**

- `backend/stack/docker-compose.yml`
- `backend/app/collect.py`
- UI page: **Collect**

**Status**

- 🟡 The Collector path, tail sampling, dedupe and degraded mode work locally.
- The specific injected faults (broken traceparent, split tail sampler, dropped exemplars) are not each demonstrated.
- The live VPS has no Collector, so the page shows it as down there.

---

## 10. Segment: Observe at depth / Correlate (R8, R9; §18, p.42)

**Approach**

- **R8 `observe()`:**
  - all four tiers over **72 h of 1-minute counters**
  - counter-reset handling
  - scrape gap → no-data alert
  - **per-merchant SLI** (M-1007 at 100% inside a healthy aggregate)
  - latency SLI (fraction ≤ 300 ms)
  - low-traffic guard
  - occurrences / timeslices
  - Prometheus-rule export
- **R9 `correlate()`:**
  - bounded PromQL, LogQL and TraceQL-style queries
  - joins by `trace_id`
  - failed joins reported as **gaps**
  - orphan CLIENT spans kept as evidence (errata #8)

**Where:** `backend/app/analysis.py`; UI page **Analysis**.

**Status**

- ✅ On the advanced fixtures.
- 🟡 Queries run over fixture data, not against live Prometheus, Loki or Tempo backends.

---

## 11. Segment: Attribute at depth (R10; §18; scenarios I–L, P)

**Asked:** response_flags × reporter; four change sources; rank by **mechanism, not recency**; author, merger, bot or service account.

**Approach: `attribute_advanced`**

1. Read the response flags at each reporter:
   - a mesh flag (`UO`/`UH`) at `reporter=source` → **the mesh generated the error**;
   - a plain 503 at **both** reporters → **application error, mesh exonerated** (L);
   - no 503s → a latent capacity change.
2. Gather change events from **Git, GitOps, Kubernetes audit and feature flags**, and list every source searched (K).
3. Score each candidate by **relevance to the mechanism**:
   - stable sort, so ties are never broken by recency;
   - a change < 30 min old that doesn't match is **explicitly ruled out** (J);
   - a **revert commit** is recognised as a revert (M).
4. Detect **missing evidence**: history rewritten, no error traces, scrape gap → verdict `insufficient_evidence` (P).
5. Find the upstream dependency from the 503 `destination_service` or the CLIENT span `server.address`. Error logs with `db.system` name a DB dependency (L).

**Status** ✅ `verify_part2.py` checks I, J, K, L and P.

---

## 12. Segment: Remediate via Git saga / Verify cause + symptom (R11, R12)

**Approach**

- **R11 `remediate_saga`:** seven compensable steps:
  1. safety chain
  2. revert PR (close PR)
  3. approval (withdraw)
  4. CI (cancel)
  5. merge (revert the revert)
  6. sync confirmed (re-apply)
  7. verify

  It also produces a field-level revert and a Flux silent-regression warning.
- **R12 `verify_cause_symptom`:** counts errors **before and after the revert** (excluding 500s).
  - Cause removed **and** errors gone → resolved.
  - Cause removed but errors remain → **metastable** → held load-shedding step, **no loop** (M).

**Status**

- ✅ R12 is data-driven; M is detected.
- 🟡 R11 is a **simulated** saga description. There is no real Git PR adapter, and sync-window detection is a placeholder.

---

## 13. Segment: Meta / self-observability (R13; §14B)

**Approach:** `meta_health`:

- the platform's own SLO;
- a dead-man's switch heartbeat;
- the three 14B alerts (page-burn threshold, worker or queue stall, self-heal reverted an action) with fire and clear states;
- labelled degraded mode when the LLM or a backend is down.

**Status** 🟡 The alerts are evaluated over fixture and state data. The platform does **not** yet emit its own OTel spans per stage and tool call.

---

## 14. Segment: Learn — calibration (R14)

**Approach:** compare attribution against the A–H ground truth (embedded so the container needs no test files) and compute:

- **attribution precision**
- **correct-abstention rate**
- **evidence-path validity**

It also generates a post-incident review.

**Status**

- ✅ precision 1.0 (only **1** scored case); abstention 1.0 (3/3: D, E, H); evidence validity 1.0.
- ✅ **Reinforcement learning from human triggers** (`backend/app/learning.py`, `config/agent.yaml` → `learning:`):
  - tabular contextual bandit; context `<object kind>.<field>|<severity>`, arm = proposed action;
  - rewards: approve +0.5, reject −1, verified recovery +1, failed recovery −1, close +0.3, 👍 +1, 👎 −1;
  - `Q ← Q + α(r − Q)`, α = 0.3, persisted in the shared SQLite store;
  - Q ≤ −0.3 over ≥ 2 decisions → a later incident in that context is demoted auto → approval (guard `learned_human_preference`);
  - operator corrections on R10 add a bounded (±2) bonus to the corrected candidate, so **a later attribution visibly changes** (scenario I: `11aa0c3` moves from rank 1 to rank 0).
- Learning is advisory and conservative-only: it can never raise autonomy, skip a guard or execute. `scripts/verify_learning.py` → 15/15.

---

## 15. Segment: Bounded agent and guardrails (R15, R16; §20, p.43–44; scenarios Q, R)

**Approach**

- **Agent loop:** observe → plan → act **only through typed tools**:
  - read: `query_metrics`, `query_logs`, `get_trace`, `list_changes`, `get_revision`
  - propose: `propose_attribution`, `propose_plan`, `ask_operator`
  - write: `open_revert_pr`, `apply_simulated_action`
- It never writes incident state directly.
- Every step is recorded in a **trajectory**.

**Autonomy (`agent.yaml`)**

| Setting | Value |
|---|---|
| Default level | L1 |
| retry / refresh / single-route circuit break | L3 |
| roll_back, quarantine | L2 |
| open_revert_pr | L1 |
| Kill switch | drops every incident to L0 |

**Guardrails in code**

| Layer | Implementation |
|---|---|
| Input | Untrusted text wrapped in `<untrusted>`; regex injection scan; **Q**: the instruction is ignored and flagged, and the real attribution is still made |
| Tool | Allowlist; dry-run and idempotency key on write tools |
| Output | JSON schema; evidence IDs must exist; no probabilities; **R**: malformed JSON, invented ID and out-of-policy action each rejected by the named guardrail |
| Policy | The safety chain decides; no model output raises autonomy |
| Budget | 12 steps, 30 tool calls, 60k tokens, 300 s, `max_identical_plans` 2 (**R**'s 5× repeat is stopped and escalated), 3 actions/hour |
| Approval timeout | 10 min → **escalate**, never auto-approve |

**Where**

- `backend/app/agent.py`
- `backend/config/agent.yaml`
- `backend/app/adapters/reasoning/fault.py`
- UI page: **Bounded Agent**

**Status**

- ✅ Q, R and the kill switch are verified in `verify_part2.py`.
- 🟡 "Same action held at L2 then executed at L3", "edited plan executed with the edit recorded" and "trajectory replay" are shown in the console but **not automated** in a test.

---

## 16. Segment: Serve — load-balanced API (R17; §14A)

**Approach**

- Two API instances (`api-1`, `api-2`) behind an **nginx** load balancer.
- `/healthz` and `/readyz` endpoints; a shared SQLite volume holds state and idempotency keys.
- `docker compose stop api-1` → nginx routes to `api-2`, the UI keeps working, and a replayed action is applied once.

**Where**

- `docker-compose.yml`
- `backend/deploy/nginx.conf`
- `docker-compose.vps.yml` (server)

**Status**

- ✅ Running locally and on the live VPS (`http://165.99.219.251:8096/`).
- 🟡 There is no separate worker process.

---

## 17. Segment: Architecture and patterns (§19, p.42–43)

| Required | Our approach | Status |
|---|---|---|
| Hexagonal core | `app/core/` holds the pure domain (SLO, attribution, blast, remediation, lifecycle) with no framework imports. Adapters sit in `app/adapters/`. | 🟡 Only the **Reasoning** port is formalised (`ports.py`) |
| Reasoning adapters | `llm`, `rules`, `fault`, chosen by `CHA_REASONING` | ✅ |
| Swap live by config | Switching the reasoning adapter by env var | 🟡 Needs an API restart |
| Strategy + Specification | Exclusions and policies built from config, each explaining what it removed | ✅ |
| Chain of Responsibility | The safety chain (§5 above) | ✅ |
| State | Lifecycle transition table | ✅ |
| Command + Saga | Idempotent actions; simulated Git saga | 🟡 |
| Event history | Append-only history per incident; agent trajectories | 🟡 Not full event sourcing or CQRS |
| Anti-Corruption Layer | Model output validated at the adapter boundary | ✅ |
| Circuit breaker | LLM failure → rules fallback | ✅ |
| Transactional Outbox, Bulkhead, Retry Budget | — | ⬜ |
| Architecture test, contract tests, chaos test, 5 ADRs, C4 diagram | Verify scripts exist instead (§19 below) | ⬜ |

---

## 18. Segment: Operator interface (§1 "operator review interface"; §14B)

**Approach:** a React + TypeScript + Tailwind console, tea-green themed, with seeded demo roles (admin, sre, viewer):

| Page | Covers |
|---|---|
| Dashboard | Fleet health, workflow funnel, burn, severity |
| Incidents | Detail view: R1, R2, R3 and the R4 safety chain, with buttons; audit trail |
| Demo Simulator | All eight stages live on the real API |
| Log Analyzer | Upload real logs (see §20 below) |
| Bounded Agent | R15/R16 |
| Analysis | R8–R14 |
| Collect | R7 |
| Ask CHA-BAGAN | Chatbot |

**Status** ✅ Tested end-to-end in Chrome with no console errors.

---

## 19. Segment: Testing and evidence (§13 checks; §14D)

| Script | What it proves | Result |
|---|---|---|
| `scripts/verify_r1.py` | R1 for A–H vs. `cases-part1.json` | ✅ ALL PASS |
| `scripts/verify_chain.py` | R2–R4 behaviour A–H | ✅ |
| `scripts/verify_part2.py` | I–R + kill switch vs. `cases-part2.json` (behavioural assertions, no hard-coded SHAs) | ✅ 24/24 |
| `scripts/verify_logs.py` | Log Analyzer on four samples | ✅ 19/19 |
| `scripts/verify_scores.py` | SLI/SLO/budget/burn, phi and Pearson correlation, cosine similarity, decision trace | ✅ 17/17 |
| `scripts/verify_learning.py` | RL from human triggers: Q updates, demotion, never raises autonomy, correction reuse | ✅ 15/15 |

**Gaps**

- No pytest unit tests per guard.
- No architecture or contract tests.
- Not automated: N's "blast radius limited to routes" and O's "one incident" (fixture limits; see the README limitations).

---

## 20. Segment: Extra features beyond the statement

| Feature | Why |
|---|---|
| **Log Analyzer** (`logs.py`) | Lets judges upload **real** logs. It runs Parse → Measure (honest rate, goal met or not) → Detect (12 mechanisms with a root-vs-symptom causal map) → Explain (AI, with cited lines). The same principles apply: computed verdict, untrusted input, citation guardrail. |
| **Ask CHA-BAGAN** chatbot | Read-only explanations. It is **not** the AI requirement; the statement warns that a chatbot alone doesn't count (§7). |
| **Demo Simulator** | Makes the eight-stage chain visible in a 3-minute demo |
| Live deployment | Two APIs + LB + frontend on a VPS, on port 8096 |
| Judge briefing PDF | `docs/CHA-BAGAN-Judge-Briefing.pdf` (Bangla-English) |

---

## 21. Segment: Deliverables (§15, p.32–33)

| Deliverable | Status |
|---|---|
| Runnable app, persistent data, scenarios available | ✅ `docker compose up --build -d` |
| GitHub repo, meaningful commits, no secrets (`backend/.env` git-ignored; `.env.example` has placeholders) | ✅ |
| README: setup, config, commands, roles, seed/reset, AI approach, dependencies, attribution, limitations | ✅ `README.md` §6–14 |
| On-site demo | Script in the judge briefing PDF, §14 |

---

## 22. Build order we followed (and would follow again)

1. Fixtures → **R1** indicator (`verify_r1.py` green) — everything depends on it (§4.6).
2. **R2** attribution with the decline path → **R3** severity → **R4** safety chain.
3. SQLite store and lifecycle → **R5/R6** (A to verified closure; H escalates).
4. FastAPI and the operator UI.
5. Part II: **R17** compose + nginx → **R7** Collector → **R8–R14** analysis → **R15/R16** agent and guardrails.
6. LLM adapter (OpenAI) with fallback and code-level guardrails.
7. Part II verification (24/24), then the UI overhaul, chatbot, simulator and Log Analyzer.

## 23. Known gaps — what we would build next

1. A separate **worker** with a **transactional outbox** (R17/§14A, §19).
2. Formal **ports** for Metrics, Log, Trace, ChangeEvent, Remediation, Notification and AuditStore, plus an **architecture test** and contract tests (§19).
3. A real **Git PR remediation adapter** and sync-window detection (R11).
4. The platform's own OTel spans per stage, tool call and LLM call (R13).
5. Five **ADRs** and a **C4** diagram (§19).
6. Automated tests for the L2→L3 change, edited-plan execution and trajectory replay (R15).
