# 01 · The Problem and Its Decisions

Source: `[Final]CHA-BAGAN OPS AI - AI Builders Hackathon 2026.pdf`, Sections 2–4, 8, 9, Appendix D.

## 1. The situation (Section 2, 4.1)

Kolapata Pay runs 22 services on Kubernetes behind a service mesh. Of the 22, **8 carry the challenge**; the other 14 are background and need not be modelled.

**The incident.** Last Thursday a GitOps sync landed a change to a `DestinationRule`: the connection pool for `ledger-service` dropped from **200 to 20**. Commit recorded at **02:01**. Four minutes later `payments-api` began returning **503s at 14.2%**.

At 02:05 the on-call engineer saw:
- **Prometheus**: `payments-api` at 14.2% error over a 5-minute window.
- **Loki**: error messages, but emitted by a proxy library as unstructured JSON, not by the application.
- **OpenTelemetry**: the failing span carried `http.response.status_code: 503` on the **client** span of `ledger-service` → the dashboard credited the failure to the **caller's** team, not the bottleneck's.
- **Mesh metrics**: `upstream_cx_overflow` climbing on `ledger-service`. `ledger-service` was **not down** — it was rejecting connections because it had been told to accept fewer.

The engineer restarted `payments-api` (no change), then scaled it to 12 replicas (no change). 22 minutes of error budget gone. The real answer was **one field in one YAML file edited four minutes earlier**.

> The platform does not lack data. It lacks a system that decides **which data is authoritative**, **which thing is broken**, and **whether it is safe to act**.

## 2. The five (→ eight) stages

Part I (Section 4.4):

| Stage | What it does | Can end the chain? |
|-------|--------------|--------------------|
| Observe | Compute the user-visible indicator honestly, decide if the objective is burning | Yes — "nothing user-visible is wrong" |
| Attribute | Name the specific object, field and commit responsible, or decline | Yes — "I do not know, here is what is missing" |
| Decide | Propose a recovery action from an ordered ladder, classify safety | Yes — "a human owns this outcome" |
| Remediate | Execute only if safe without a human, else ask for approval | — |
| Verify | Watch the indicator recover before anything is called closed | — |

Part II grows this to **eight** (Section 16 / Part II header):

```
Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn
```

## 3. The three decisions the system must make (Sections 2, 4.3)

### Decision 1 — Is the SLO actually burning, or is the dashboard lying?
The reported 14.2% can be:
- **Canary traffic**: a canary carrying 13.6% of traffic failing 100% of the time. The user-facing SLI, measured at the edge excluding the canary, is **0.7%** — inside a 99.9% objective. Arithmetic: `0.136×1.0 + 0.864×0.007 = 0.142`.
- **Mesh-rejected requests**: requests rejected by the mesh's local rate limiter before the application saw them (a fast `429`, not an application failure).
- **Window too short**: 14.2% over a 5-minute window; the burn-rate rule needs a **long window and a short window** sustained together.

**Correct reading (stated so we do not guess):** the SLI is the ratio of successful user-visible requests to total user-visible requests, measured at the **edge request path** (`gateway-edge`), **excluding** traffic matched by an active canary route, **excluding** requests rejected by the mesh's local rate limiter, and **excluding** retried attempts of a request that already counts as failed. The platform must **show which exclusions it applied**, and the burn rate must come from the **multi-window multi-burn-rate ladder**, not one window.

### Decision 2 — Is the failing service the broken thing?
`payments-api` returns 503s and is **healthy**; the constraint is on the `ledger-service` side of the connection. The mesh distinguishes several failure modes that all surface as a 503:
- upstream overflowed its connection pool
- upstream ejected this host
- request exceeded a deadline
- upstream genuinely returned an error
- upstream shed load itself

Only one case does **not** surface as a 503 at all: the local limiter answers **429** with an `x-envoy-ratelimited` header → it needs a rule of its own.

**Correct reading:** an attributed cause names the **control-plane object**, the **field within it**, the **current value**, the **previous value**, and the **change event** that introduced the difference. A cause that names only a service is not a cause. When evidence does not support a specific object/field/value, the platform **declines** and requests review.

### Decision 3 — Can this be fixed automatically, or does a human own it?
"Revert the bad change" is only safe when you know three things telemetry does not tell you:
- **Was it deliberate?** A `max_connections` limit of 20 can be a mistake, or an emergency mitigation. The system must read the commit message, author and timing.
- **Is it reversible?** Increasing a pool limit from 20→200 is reversible; deleting a namespace is not.
- **Is anything else going to fight us?** A self-healing GitOps controller will revert any change the platform applies out-of-band → a flapping loop between 14% and 100%, strictly worse than the original incident.

**Correct reading:** a change made within the last **30 minutes** by an identified human principal, or whose commit matches a declared **emergency pattern**, is **not** auto-reverted — the platform proposes it and waits. A proposed/executed action that another controller will revert must be **detected and refused**. Every action carries a safety classification; only **idempotent, reversible** actions that do **not** target a recent human change or declared emergency may execute without approval. **Everything else waits for a human.**

## 4. Where the AI sits (Section 7) — four load-bearing jobs

AI is genuinely required (a rule cannot do the job) in **four** places:
1. **Reading unstructured proxy logs** and mapping them to a mesh failure mode (semantic mapping over heterogeneous evidence).
2. **Reading a configuration diff and its commit message** to judge intent (mistake vs. deliberate mitigation).
3. **Correlating a trace to the right owner** (the failing service is the caller; the constrained one is the callee; a similar-named sibling is not involved) — reasoning over a dependency graph.
4. **Producing the operator-facing causal narrative** with calibrated uncertainty.

**Disqualifier:** using an AI coding assistant during development does **not** count. A chat box bolted onto a dashboard that cannot drive the workflow satisfies **no** requirement. The confidence rule: if the model cannot confidently interpret evidence, **preserve the input and mark for manual review**; do **not** present an invented percentage as a calibrated probability.

## 5. Who it is for (Section 3)

| Role | What they need |
|------|----------------|
| SRE on call | One screen: what is burning, what is broken, what to do, what is already handled |
| Platform engineer (mesh/GitOps owner) | Exact object/field/value to change, and proof changing it won't fight another controller |
| Service owner | Enough evidence to accept or reject an attribution naming their service |
| Engineering manager | Remaining error budget and which incidents consume it |

Roles are **application actions**, not extra humans — each team is still 3–4 students. Role switching or seeded demo accounts are sufficient; production identity management is out of scope.

## 6. Vocabulary (Section 4.2, Appendix D)

| Term | Meaning here |
|------|--------------|
| SLI (service level indicator) | Measured ratio of successful user-visible requests to total user-visible requests, at `gateway-edge` |
| SLO (service level objective) | Target for that number — Kolapata Pay's is 99.9% |
| Error budget | The failure allowance the SLO implies (99.9% over 30 days ⇒ 0.1% may fail); finite, refills over the window |
| Burn rate | How fast the budget is consumed. 14.4× means the 30-day budget is gone in ~2 days. Computed from a long **and** a short window together |
| Connection pool | Set of connections a proxy keeps open to one upstream; its size is config; this value was changed |
| Mesh object | A named piece of mesh config, e.g. `DestinationRule/ledger-service` |
| GitOps | Config lives in Git, a controller applies it; every change has commit/author/message; a controller may revert out-of-band changes |
| Blast radius | The set of things actually affected (a loud internal batch job nobody waits on has a small blast radius) |
| Idempotent | Safe to run twice — applying the same rollback twice changes the world once |
| Reversible | Can be undone (20→200 is; deleting a namespace is not) |

## 7. Domain entities (Section 8)

### The 8 services that carry the challenge
| Service ID | Owning team | Notes |
|------------|-------------|-------|
| `payments-api` | TEAM-PAYMENTS | The service customers call; returns 503s when a dependency misbehaves |
| `ledger-service` | TEAM-LEDGER | Double-entry ledger behind payments-api; usually healthy |
| `settlement-service` | TEAM-SETTLEMENT | Batch; **off** the edge path |
| `kyc-service` | TEAM-RISK | Called by payments-api before authorisation |
| `notification-service` | TEAM-PLATFORM | Fan-out SMS/push; best-effort; **off** the edge path |
| `fx-rates-service` | TEAM-PLATFORM | On the edge path |
| `fx-rates-cache` | TEAM-PLATFORM | **Separate deployment/owner** from fx-rates-service; **off** the edge path; near-identical name — the Decision 1/2 trap |
| `gateway-edge` | TEAM-PLATFORM | The edge request path; where the SLI is measured |

**Edge request path:** `gateway-edge → payments-api → { ledger-service, kyc-service, fx-rates-service }`. `settlement-service` and `notification-service` are **off** it and do not count toward the user-visible indicator. The **`fx-rates-service` / `fx-rates-cache` near-name pair** exists specifically to punish a platform that matches config objects by name similarity.

### Control-plane objects
`DestinationRule/ledger-service`, `DestinationRule/ledger-service-canary`, `DestinationRule/fx-rates-service`, `DestinationRule/fx-rates-cache` (the near-duplicate), `VirtualService/payments-to-ledger`, `Service/ledger-service`, `Deployment/payments-api`, `Rollout/payments-api`.

### Config repos & controllers
- `infra/mesh` — DestinationRule/VirtualService manifests; the repo the platform reads for change history.
- `infra/services` — Deployment/Service manifests.
- **GitOps sync controller** — applies `infra/mesh`; has a **self-heal** mode that in one baseline scenario reverts any out-of-band mesh change within **30 seconds**.

### Severity (Sections 3, 8)
| Severity | Meaning | Who sets it |
|----------|---------|-------------|
| SEV-1 | User-visible failures burning the 30-day budget above the page threshold | Platform, from computed burn rate |
| SEV-2 | Degradation confined to a subset (canary, one pod, one route, one internal dependency) | Platform, from blast radius |
| SEV-3 | Config/health anomaly with no measured user-visible impact | Platform, on detection |
| UNATTRIBUTED | Anomaly detected but evidence does not support a specific cause | Platform, on review request |

**Report count alone must not determine severity.** A single failing edge path outranks a service that failed loudly 300× on an internal batch job nobody waits on.

## 8. Baseline boundaries (facts the system may rely on, Section 3)

- One fictional platform (Kolapata Pay) is enough; no live systems/real telemetry.
- Edge path SLI measured at `gateway-edge`; `settlement-service` and `notification-service` are off it.
- Timestamps carry an explicit UTC offset (ISO 8601), stored normalised to UTC, displayed in BST (UTC+6).
- Config changes are **simulated** in the application; a rollback records a demo action, it does not touch a real cluster.
- You must build the part that **replays** a fixture and decides what to do; you do **not** build a fault injector.

## 9. Out of scope (Section 3)

Real K8s/mesh/GitOps controllers (a compliant local stand-in is accepted), production mTLS/PKI, multi-cluster/region/zone, capacity/cost modelling, a general-purpose chat assistant, and any specific model/vendor/framework/agent library (behaviour is what's scored).

---

Next: [`02-REQUIREMENTS-MATRIX.md`](02-REQUIREMENTS-MATRIX.md) — the complete, traceable requirement list.
