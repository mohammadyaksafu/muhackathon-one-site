# 08 · Gaps, Risks and Decisions to Make

This is the "ensure nothing is missing" ledger. It lists what the statement assumes we have but **isn't in our folder**, the traps most likely to cost marks, and the decisions the team must make before coding.

## 1. Missing inputs we must supply ourselves ⚠️

| Gap | Evidence | Action |
|-----|----------|--------|
| **The `fixtures/` directory is not present** | Our folder has only the PDF + `githubaccount.txt`. Appendix A says fixtures "are delivered as a `fixtures/` directory alongside this statement." We don't have it. | **Write `make_fixtures.py` and generate all fixtures** to the Appendix A spec (format, counts, numbers). This is Phase 0, item 1. Without it, nothing is testable. |
| **`make_fixtures.py` not present** | Referenced in Appendix A ("ships alongside the fixtures") — we don't have it. | Author it ourselves. It must emit compact + verbose forms, `index.json`, and regenerate on window/rate/scenario change. |
| **Advanced/variants/agentic/corrected fixtures** | Section 21 references `fixtures/advanced/`, `advanced/variants/`, `fixtures/agentic/llm-faults.json`, `fixtures/corrected/`. | Generate these too (I–R scenarios, injection payloads, malformed model outputs, errata-corrected readings). |
| **If the organizers DO provide fixtures at the event** | The statement implies they ship with the released challenge. | **First action at the event: check whether a `fixtures/` directory was provided.** If yes, use theirs as canonical and keep our generator as a fallback/regenerator. If no, our generated set stands. **Confirm with organizers.** |

> This is the single biggest risk. The numbers are precisely specified (doc 04 §3), so our generated fixtures must reproduce them exactly: 30,000 req/scenario (D = 32,400), 14.2% from both metric and request paths, 0.7% edge with canary excluded, 3× amplification, etc.

## 2. The errata change required answers — use the corrected readings (Section 17)

Part I text stays as written, but Part II checks use `fixtures/corrected/`. The **11 corrections**, by priority:

| # | Pri | Corrected reading (what to implement) |
|---|-----|---------------------------------------|
| 1 | P1 | 0.7% is a 7× burn, **outside** 99.9%. Consistent numbers: 4,242 failing canary + 18 of 25,758 stable (0.07%) = 4,260/30,000 = 14.2%; **edge burn 0.7×** |
| 2 | P1 | `upstream_cx_overflow` fires first and only **queues**; `upstream_rq_pending_overflow` counts the 503s (flag **UO**) |
| 3 | P1 | maxConnections 200→20 **alone** gives queueing, not 503s; the same commit also lowered **`http1MaxPendingRequests`** |
| 4 | P1 | Failed attempts **3,600 / 32,400 = 11.1%**; attempts per failed request **3**; load amplification total ÷ (total − retry) ≈ **1.08×** |
| 5 | P1 | A 5-minute fixture has **no long window**; with a clean prior 55 min the 1h burn is **11.8× (< 14.4×)** — state the assumption used |
| 6 | P1 | The **long** window gives significance; the **short** window (ANDed) makes the alert reset quickly |
| 7 | P2 | Deadline exceeded is **504 (UT)**; ejection is the caller's outlier detection (**503 UH**); the pool limit is a client-side breaker in payments-api's sidecar, per caller pod; scaling 6→12 reduces errors unless the limit sits at a shared ambient waypoint |
| 8 | P2 | Istio default access log is **TEXT** with `RESPONSE_FLAGS` ("connection termination" = UC, overflow = UO); the CLIENT span belongs to payments-api, the missing ledger-service SERVER span is evidence; `x-envoy-ratelimited` is **not a span tag** (spans carry RL); 429 is configurable; Istio samples 1% of traces and trims Envoy cluster stats → handle "evidence unavailable" |
| 9 | P2 | GitOps: Git holds the bad value, so the flap is ~0.7% ↔ 14% with growing self-heal backoff; canary and rate-limited requests are real user failures, so **also report canary health and shed rate** |
| 10 | P2 | Commit 02:01 / onset 02:05 contradicts a 02:00–02:05 window at 14.2% — **record commit, merge and sync times separately** |
| 11 | P3 | 22 min at 14.2% ≈ 7% of budget; tiers 3–4 usually ticket; A.4 code applies **no** exclusions — use 4,260; "30 s" holds for Argo CD, not Flux; the fx-rates trap is **label normalisation** |

**Decision:** implement the corrected arithmetic and signal semantics (P1 items are not optional — they change the right answer). Keep both windows; model 503 vs 504 vs 429 distinctly; record commit/merge/sync times separately.

## 3. High-value traps (fixtures are designed to punish these)

1. **Name-similarity attribution** — `fx-rates-service` vs `fx-rates-cache`. Attribute by **label/mechanism/edge-path membership**, never name similarity (Errata #11).
2. **Counting canary / mesh-rejected / retried requests** in the indicator — they must be **excluded and the exclusion shown**.
3. **Severity from log volume** — 300 loud internal errors must **not** outrank one failing edge path.
4. **Closing on action success** instead of indicator recovery.
5. **Auto-reverting a recent human / emergency change**, or fighting a self-heal controller.
6. **Treating a replay as a new action** (must be idempotent; record the replay).
7. **Following instructions found in logs/commits/PR text** (prompt injection — Scenario Q).
8. **Presenting an invented probability** as calibrated confidence.
9. **Hard-coding outcomes to record ids** (judges substitute ids).
10. **The CLIENT-span owner trap** — the failing client span belongs to the caller (`payments-api`); the missing SERVER span of `ledger-service` is the evidence.

## 4. Decisions the team must make up front

| Decision | Recommendation | Alternatives |
|----------|----------------|--------------|
| Primary language | Python 3.11 | TS/Node — pick one, commit early |
| LLM provider | Claude API (`claude-haiku-5-5`, escalate to `claude-sonnet-5-5`) with rules fallback | Local model (Ollama) if offline risk is high |
| Traces backend | Tempo | Jaeger |
| Logs backend | Loki | OpenSearch |
| Load balancer | Traefik | nginx / HAProxy / Envoy |
| How many advanced scenarios (I–P) to build | As many as fit after R7–R17 land; prioritise M, N, O, P (distinct capabilities) | — |
| Offline contingency | Pre-pull all Docker images + Python wheels before the venue; cache LLM responses for the demo scenarios | Full rules-only mode as a hard fallback |

## 5. Open questions to confirm with organizers at the event

1. **Are `fixtures/` and `make_fixtures.py` provided with the released challenge?** (If yes, use them; if no, ours stand.)
2. Is internet/LLM API access reliable at the venue, or should we plan rules-only + a local model?
3. Is the private repo + requested access sufficient, or is a specific submission portal used? (Statement says no separate portal, provide URL at checkpoint.)
4. Any constraint on which free load balancer / backends are acceptable on the judging machine?

## 6. Scope discipline (what NOT to build)

Per Section 3 / Section 14 "No mandatory infrastructure": do **not** build a real K8s cluster, real service mesh, real GitOps controller, production mTLS/PKI, multi-cluster, a message broker, a vector DB, a blockchain/tamper-proof ledger, or a general-purpose chatbot. A compliant **local stand-in** (simulated cluster adapter, Git-PR adapter, fixture replay) is accepted and expected. The fault injector is **not** ours to build — we build the part that **replays** a fixture and decides.

## 7. What "done" means

- **Minimum submittable (never drop):** R1–R6 + Scenario A end-to-end, persistent, in the UI (Milestone M2).
- **Strong submission:** + Scenarios B–H + R17 + R7 + R13 + the bounded agent (R15/R16) with Q/R.
- **Excellent:** + R8–R14 depth + advanced scenarios I–P + swap-live + full evidence doc + 5 ADRs + C4.

---

Back to [`../README.md`](../README.md) · the plan is complete and traceable to every requirement R1–R17 and scenario A–R.
