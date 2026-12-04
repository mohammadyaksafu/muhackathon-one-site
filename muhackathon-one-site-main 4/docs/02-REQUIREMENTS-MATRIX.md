# 02 · Requirements Matrix (R1–R17) — the "nothing missing" guarantee

Every required capability, with its **required input**, **required output**, **acceptance checks** (what judges must be able to see), and **"do not" rules**. Part II (R7–R17) **takes precedence** over Part I where they differ. Errata (Section 17) that change required answers are folded in and flagged **[ERRATA]**.

Legend: ✅ required · ◻️ optional/stretch · ⚠️ a trap the fixtures are designed to catch.

---

## PART I — R1–R6 (the minimum complete build)

### R1 — Compute the SLI honestly, and say what you excluded ✅
- **Input (required):** a series of requests, each with timestamp, route, response outcome, attempt number, and flags for canary routing and mesh-level rejection. *(Optional: service/route labels, dependency attribution, histogram buckets.)*
- **Output:** per edge-path service — the SLI = successful user-visible / total user-visible, measured at `gateway-edge`, with **three exclusions applied** (canary route, mesh rate-limiter rejections, retried attempts of an already-failed request). A **30-day error budget** per service. A burn rate from the **multi-window multi-burn-rate ladder** (below), not one window.
- **Burn-rate ladder (fixed by the statement; thresholds you configure):**

  | Tier | Long window | Short window | Burns 30-day budget in |
  |------|-------------|--------------|------------------------|
  | 1 | 1 hour | 5 minutes | ~2 days |
  | 2 | 6 hours | 30 minutes | ~5 days |
  | 3 | 1 day | 2 hours | ~10 days |
  | 4 | 3 days | 6 hours | ~30 days |

  Burn factor = observed error rate ÷ error rate the objective permits. `0.142 / 0.001 = 142` ⇒ clears every tier. **[ERRATA #6]** the **long** window gives significance; the **short** window (ANDed) makes the alert reset quickly.
- **Config, not constants:** objective, budget window, ladder thresholds and exclusion rules live in **configuration**. A reviewer changes 99.9%→99% and sees the indicator, budget, burn rate and tier decisions recompute from the same stored data, no code change, no re-ingest.
- **Acceptance checks (judges see):** current indicator + budget remaining + burn rate with **both windows named**; a canary failing 100% leaves the indicator ~unchanged and the canary named as the excluded source; each exclusion's removed-request count shown separately **and** the indicator recomputed without each exclusion; change objective/window in config and watch burn rate + tier decisions move on the same stored data.
- **Do not:** present a dashboard widget's number as your indicator; treat a retried attempt that fails after the original as an additional request.
- **⚠️ Traps:** Scenario B (canary 13.6% / 0.7% real), C (limiter 429s), D (retry double-count). **[ERRATA #1]** consistent numbers: 4,242 failing canary + 18 of 25,758 stable (0.07%) = 4,260/30,000 = 14.2%; **edge burn 0.7×** (a 7× burn, still *outside* 99.9% strictly, but below the 14.4× page threshold — state the assumption).

### R2 — Attribute the failure to a specific object, field and change, with evidence ✅
- **Input:** metric series, log lines and trace spans for the affected window, plus the config repo history for candidate objects. *(Optional: commit messages, author identity, deployment annotations, dashboard definitions.)*
- **Output:** an attributed cause naming the **control-plane object**, the **field**, **current value**, **previous value**, and the **change event**, each linked to concrete evidence (≥1 metric series, ≥1 log line, ≥1 trace span). Must distinguish the 503 failure modes (pool overflow, host ejection, deadline exceeded, genuine upstream error) **and** the 429 rate-limit-shed case (`x-envoy-ratelimited`). When evidence is insufficient → **decline**, say why, request review, and **do not** name the nearest recognised service.
- **[ERRATA #2]** `upstream_cx_overflow` fires first and only **queues**; `upstream_rq_pending_overflow` counts the 503s (flag **UO**). **[ERRATA #3]** maxConnections 200→20 **alone** gives queueing, not 503s — the same commit also lowered `http1MaxPendingRequests`.
- **Acceptance checks:** attribution naming object/field/old/new/commit; evidence links open the specific series/log/span; "overflowing its pool" separated from "is down" with the distinguishing metric named; a decline in a genuinely-insufficient scenario with the **missing evidence named**.
- **Do not:** name a service as the cause when evidence points at a config object inside another team's service; present a confident cause when evidence is only a correlation — say "correlated with" and request review.
- **⚠️ Trap:** the `fx-rates-service`/`fx-rates-cache` near-name pair; attributing by name similarity is wrong.

### R3 — Measure blast radius, separate internal amplification from user-visible impact, set severity ✅
- **Input:** the request series + retry counters for the window, and the dependency graph. *(Optional: replica counts, readiness, queue depth, session affinity.)*
- **Output:** affected set (services + routes) with user-visible request count and user-visible error rate; internal error rate shown **side by side** with the user-visible rate; a **retry amplification factor** computed from observed counters so internally-amplified failures are **not charged to the budget more than once**; a **severity** from the table, from measured impact + burn rate, not loudness.
- **[ERRATA #4]** Scenario D: failed attempts **3,600 / 32,400 = 11.1%**; **3 attempts per failed request**; load amplification total ÷ (total − retry) ≈ **1.08×** (distinct from the 12%÷4%=3 symptom-level factor).
- **Acceptance checks:** affected set as a list with user-visible count + rate; internal vs user-visible side by side with the amplification factor and its counters; one crashed pod among six → **SEV-2 with the pod named**, not a SEV-1 page; SEV-1 when burn crosses the page threshold, threshold shown.
- **Do not:** charge internally-retried failures to the budget as separate user-visible failures; raise severity because a service logged many errors; widen blast radius to services that merely share a namespace/team/reverse dependency.

### R4 — Propose a remediation from an ordered recovery ladder, with a safety classification ✅
- **Ladder levels (least→most invasive):** retry with backoff, refresh, circuit-break, fall back, roll back, quarantine, escalate to a human.
- **Output:** a proposed plan; each action names its ladder level; each carries an **idempotency class** (idempotent / non-idempotent / irreversible), a **reversibility assessment**, and a **blast radius**. Only idempotent + reversible + not-targeting-a-recent-human/emergency-change actions may proceed without approval; everything else is held with the reason. The platform must also **detect that its own fix will be reverted by another controller** (self-healing GitOps active on the object) and hold with an explanation, not execute.
- **Acceptance checks:** plan with ladder level per action, ordered least→most invasive; a non-idempotent action held with the approval requirement + reason; refusal to act on a mesh object a self-healing controller owns, naming the controller and the conflict; a plan that refuses to roll back a human change from minutes ago, with the reason.
- **Do not:** offer a plan whose first step is "restart the service that looks broken"; treat an action as safe because a previous run succeeded; propose an action with no reversibility assessment.

### R5 — Execute safely, idempotently and reversibly, and record what happened ✅
- **Output:** execution of approved remediations; every execution is **idempotent** (replaying the same request applies the side effect **once**) and **recorded** with action, actor, timestamp, the justifying evidence, and outcome. Never auto-reverts a human change within the last **30 minutes** or one matching the declared emergency pattern. **Recovery is verified, not assumed** — a single successful action closes nothing; the platform must observe the indicator return to target before proposing closure.
- **Acceptance checks:** an approved rollback executes and appears in the audit trail with its evidence; the same action submitted twice has no additional effect, with the replay **recorded** (not silently dropped); refusal to revert a recent human change, author + age shown; a recovery that did not restore the indicator leaves the incident **open**.
- **Do not:** execute an unapproved non-idempotent action; mark an incident resolved on action success rather than indicator recovery; lose prior history on apply.

### R6 — Prove the whole chain under injected failure, and close only when closed ✅
- **Output:** against the baseline scenarios (A–H, Appendix A fixtures) the platform runs the complete chain: failure present in telemetry → detected → attributed with evidence → remediation proposed → approved where required → executed → verified → incident closed with recovery recorded and budget consumption stated. A **second run where the remediation itself fails** must **escalate**, not loop. It must also **survive the failure of what it observes**: if the monitored service is down, the platform's own status/history stay readable.
- **Acceptance checks:** full chain end-to-end on an injected fault; a failed remediation escalates with the evidence bundle rather than retrying indefinitely; the platform keeps serving its own status/history while the monitored service is fully down; error budget consumption recorded alongside closure.
- **Do not:** close an incident whose indicator has not recovered; treat a failed injection as a failed platform (report the fault it is watching); discard prior incident history when a new fault is injected.

---

## PART II — R7–R14, R17 (advanced, **required**)

Workflow grows to: **Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn.**

### R7 — Collect ✅
Ingest all three signals through a **real OpenTelemetry Collector** (otlp + prometheus receivers; `memory_limiter`, `batch`, `resource`, `transform` for semconv normalisation; **tail-sampling that keeps error traces**) into **one backend per signal**. **Judges see:** injected faults noticed (broken traceparent, split tail sampler, dropped exemplars); a **90-second Collector outage handled in a labelled degraded mode without double-counting**.

### R8 — Observe ✅
Evaluate SLOs over **72 hours of 1-minute counters**: all four tiers, **counter resets**, a **latency SLI**, a **per-merchant SLI**, a **low-traffic guard**, Occurrences-vs-Timeslices. **OpenSLO or Prometheus-rule export.** **Judges see:** a **no-data alert** during the gap; merchant **M-1007** at 100% failure inside a healthy aggregate; queueing on latency **before** the first 503.

### R9 — Correlate ✅
Retrieve evidence **by query** (PromQL, LogQL, TraceQL or equivalent); join by **trace_id, x-request-id, exemplars and normalised labels**; **bound its own query load**. **Judges see:** evidence links open the real query; **join failures reported as gaps**; **orphan CLIENT spans** used as evidence.

### R10 — Attribute (advanced) ✅
Classify every 5xx/429 by **`response_flags` × reporter**; ingest change events from **four sources** (Git, GitOps, Kubernetes audit, feature flags); rank multiple candidates; **attribute by mechanism, not recency**; separate **author, merger, bot and service account**. **Judges see:** variants with stats missing, HTTP/2, ambient waypoint, partial-vs-full ejection, authorship ambiguity; an emergency tied to a change-record ID.

### R11 — Remediate (Git-Saga) ✅
Remediate **through Git as a Saga**: `safety chain → revert PR → human approval → CI → sync confirmed → verify`, each step **compensatable**. **Judges see:** a revert conflict resolved as a **field-level change**; the **sync window** recognised; a Flux-style 10-minute silent regression predicted (Figure 10).

### R12 — Verify (cause + symptom) ✅
Record **cause removed AND symptom resolved**, using the **R8 evaluator** with a **hold period**. **Judges see:** a **metastable retry storm (M)** detected; a **held load-shedding step** instead of a loop.

### R13 — Meta (self-observability) ✅
The platform emits **its own** OTel traces/metrics/logs (a span per stage, tool call and LLM call), runs **its own SLO** and a **dead-man's switch**. **Judges see:** the **three 14B alerts** firing and clearing; a labelled degraded mode when a backend or the LLM is down.

### R17 — Serve (load-balanced) ✅
Run the platform API as **≥2 instances behind a free local load balancer** (nginx, HAProxy, Traefik or Envoy) with **health + readiness** endpoints reflecting **dependency state**; the **worker runs separately**; **idempotency keys and the outbox live in the shared store** so any instance can serve any request. **Judges see:** one API instance killed mid-incident — the balancer stops routing to it within its health-check interval, the UI keeps working, and a replayed action is still applied **once**.

### R14 — Learn ✅
Measure **calibration** (attribution precision, correct-abstention rate, evidence-path validity); generate a **post-incident review**; **reuse operator corrections**. **Judges see:** one later decision visibly changed by an earlier correction.

---

## AGENT & GUARDRAILS — R15, R16 (**required**)

### R15 — Bounded agent, human in the loop ✅
The AI is a **bounded agent**: observe → plan → act **through a typed tool** → reflect, inside code-enforced limits, under human control. It works **only through typed tools** (e.g. `query_metrics`, `query_logs`, `get_trace`, `list_changes`, `propose_attribution`, `propose_plan`, `open_revert_pr`). It **never writes incident state directly** — the Section 9 state machine changes only through **tool results and human decisions**.

**Autonomy levels:**
| Level | The agent may | Default for |
|-------|---------------|-------------|
| L0 Observe | Read telemetry and explain | Any incident while the kill switch is on |
| L1 Suggest | Propose attributions and plans; a human confirms each | Attribution; every R11 Git remediation |
| L2 Act with approval | Execute after a named human approves the exact action + arguments | Non-idempotent/irreversible actions; recent-human or emergency targets |
| L3 Act within guardrails | Execute idempotent, reversible, allowlisted actions, then report | Retry with backoff, refresh, circuit-break on a single route |

**Human checkpoints** (recorded with person/role/time/rationale): confirm/correct an attribution; approve/edit/reject a plan before execution (an **edit** is stored as a correction); **take over** at any step; lower autonomy or press the **kill switch** (drops every incident to L0 within one step); close an incident. An approval that **times out escalates — it never auto-approves**. When unsure, the agent asks the operator **one** specific question (NEEDS_REVIEW).

### R16 — Guardrails are code outside the model ✅
| Layer | Required behaviour |
|-------|--------------------|
| Input | Logs, commit messages, PR text, span attributes are **untrusted data**; instructions inside them are **never followed**; suspected prompt injection is flagged + recorded |
| Tool | Allowlisted tools only, least privilege, args validated against a schema, no shell/raw cluster write; every write tool supports **dry-run** and an **idempotency key** |
| Output | Model output must parse against a **JSON schema**; every cited evidence ID must exist in the store; unknown IDs rejected (Section 8); **no invented probability** |
| Policy | The safety chain (Figure 10) decides whether an action may run; the model **cannot override it** and **no model output can raise the autonomy level** |
| Budget | Per incident: max agent steps, tool calls, tokens, wall-clock; per hour: max executed actions; a repeated identical action/plan is detected as a **loop** — any breach stops the agent and **escalates with the trajectory** |

**Judges see:** an incident's full trajectory replayed step by step; the same action held at L2 and executed at L3 after the operator changes the level; an edited plan executed with the edit recorded; the kill switch stopping a running agent; **Scenario Q's injected instruction ignored and flagged**; **Scenario R's faulty model outputs rejected and the step budget stopping the loop.**

---

## Cross-cutting required behaviours

- **Record identity (Section 8):** an unknown service/mesh-object/repo-path/incident id is **never silently converted** to a valid one; it is reported as unknown and the record stays in manual review. Two observations of **different** entities with similar values are **separate** observations.
- **Lifecycle (Section 9):** DETECTED → ATTRIBUTING → {ATTRIBUTED | NEEDS_REVIEW} → PLANNING → AWAITING_APPROVAL → EXECUTING → VERIFYING → {RESOLVED | ESCALATED}. Return paths: VERIFYING→PLANNING (recovery failed, reason recorded), ESCALATED→PLANNING (human resumes, escalating reason preserved), RESOLVED reachable **only** from VERIFYING and only with a closure record. A reopened incident returns to ATTRIBUTING, preserving the original closure + reopen reason.
- **History fields (Section 9):** each decision records event type, timestamp, actor/role, affected record id, and a note or before/after values. Event types: `incident_detected`, `indicator_computed`, `cause_attributed`, `cause_declined`, `severity_changed`, `plan_proposed`, `approval_requested`, `action_executed`, `action_replayed`, `action_refused`, `recovery_verified`, `incident_resolved`, `incident_escalated`. **Persist across refresh and restart** (DB or documented local storage). A normal application history is sufficient — no blockchain/tamper-proof ledger.
- **Keep processing state separate from decision state:** a successfully generated attribution is **not** a confirmed cause; a successfully executed action is **not** a confirmed recovery.

---

## Section 14A–14D — production shape (stretch, but R13 & R17 pull parts in)

- **14A reliable processing/deployment** → largely satisfied by **R17** (≥2 instances, separate worker, DB persistence, rolling release + rollback on your own app).
- **14B live observability** → **R13**'s three alerts: (1) indicator crosses page burn threshold; (2) worker stalls / action-queue age exceeds threshold; (3) a self-healing controller reverts a platform action. Each alert has a condition, an observation window, a recovery condition and evidence of **firing and clearing**.
- **14C independent paths & network resilience** → query telemetry through **≥2 independent paths**; when the preferred fails, the backup is used automatically (show the failover). Fail **closed** on actions: remediation refused unless the platform can reach its own state store + audit trail; a labelled read-only degraded mode for analysis. Bounded self-polling.
- **14D rules of evidence** → one evidence section: environment, workload, test steps, expected result, observed result, logs/metrics, limitations. Label each result **implemented / simulated / measured / proposed**. Keep raw results + timestamps + frozen commit + seed. See [`07-TESTING-AND-EVIDENCE.md`](07-TESTING-AND-EVIDENCE.md).

---

Next: [`03-ARCHITECTURE.md`](03-ARCHITECTURE.md).
