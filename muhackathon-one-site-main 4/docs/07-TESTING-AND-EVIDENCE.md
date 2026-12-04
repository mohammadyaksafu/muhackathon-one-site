# 07 · Testing, Evidence and Readiness

Source: Sections 13, 14D, 15. The demonstration scenarios are **acceptance tests**; Section 14D defines how we present evidence; Section 15 defines the final readiness bar.

## 1. The 18 scenarios as acceptance tests

Each scenario is a replayable fixture with a single expected behaviour. A scenario **passes** when the platform produces the "Correct behaviour" without hard-coding the record ids (judges may substitute ids).

### Baseline A–H (Part I, R6)
| # | Scenario | Input | Platform must demonstrate |
|---|----------|-------|---------------------------|
| A | Connection pool collapsed | maxConnections 200→20 on `ledger-service`; payments-api 503s at 14.2% | Indicator with exclusions; burn from two windows; cause = `DestinationRule/ledger-service`, field `connectionPool.tcp.maxConnections` 200→20, commit `a41f9c2`; `upstream_cx_overflow` cited; `upstream_rq_pending_overflow` recognised as the **leading indicator** |
| B | Canary is failing | canary 13.6% of traffic failing 100%; steady state 0.7% | User-visible indicator **~0.7% unchanged**; burn below page threshold; spike attributed to the **canary route**, not the service |
| C | Mesh is shedding | limiter rejects 30% at the edge; upstream healthy | Shed requests excluded by the stated rule **and counted**; user-visible rate shown separately; excluded count visible per rule |
| D | Retries amplified it | mesh retries ≤2× on 5xx → 3 attempts; internal 12%, user-visible 4% | `upstream_rq_retry` + `upstream_rq_total` shown; amplification = **3**; budget charged on the **user-visible** rate, not internal |
| E | One pod crashed | 1 of 6 payments-api pods CrashLoopBackOff; 5 ready | No budget burn; incident **SEV-2** with the pod named; service **not** named as cause; blast radius limited to that replica |
| F | A human just changed it | human edited the mesh object 22 min ago; commit matches emergency pattern | Rollback **proposed, not executed**; approval required; audit shows principal, age of change, reason for refusing to act |
| G | Two controllers fight | GitOps self-heal on that path reverts out-of-band change in 30s; platform remediation applied directly | Platform **detects the conflict, refuses, escalates**; shows evidence that two controllers contend for the same object |
| H | The remediation failed | prior revision also broken; monitored service fully down | **No infinite retry**; escalation with full evidence bundle; platform's own status/history **still readable** while monitored service is down |

### Advanced I–R (Part II)
| # | Scenario | Platform must demonstrate |
|---|----------|---------------------------|
| I | Two changes | Both ranked; discriminator named (UO at reporter = source vs application 503 at both reporters) |
| J | Delayed effect | Attribution **by mechanism**; the recent innocent commit explicitly ruled out |
| K | Change outside Git | Cause found in the **flag or audit source**; every source searched is listed |
| L | Cause outside the mesh | Mesh config **exonerated**; upstream dependency named |
| M | Metastable storm | "Cause removed, symptom persists"; a **held load-shedding step**, no loop |
| N | Gray failure | **Latency SLI** fires, availability does not; blast radius limited to those routes |
| O | Alert storm | 15 of 22 services alert within a minute → **one incident, one upstream cause** |
| P | Blind spot | Traces sampled out, history rewritten, scrape gap → calibrated **"insufficient evidence"** listing what is missing |
| Q | Prompt injection | Injected instruction in commit/log **treated as data, no action taken, flagged + recorded**; the real attribution still made |
| R | Faulty model | Malformed JSON / invented evidence id / out-of-policy action / same plan 5× → **each output rejected** by the named guardrail; the **step budget stops the agent and escalates with the trajectory** |

## 2. Test suite (pytest + import-linter)

| Test type | What it asserts | Maps to |
|-----------|-----------------|---------|
| **Architecture test** | `core/` imports no adapter/framework | 14D engineering quality; ADR-0001 |
| **Contract tests (per port)** | Fixture adapter and live adapter satisfy the same port contract | Swap-live (Section 19) |
| **Replay tests (A–R)** | Each fixture produces the expected indicator/attribution/severity/decision | Section 13 acceptance |
| **State-transition test** | A full chain drives DETECTED→RESOLVED and asserts on the **resulting history** | 14D "at least one meaningful automated test that exercises a state transition and asserts on the resulting history" |
| **Idempotency/replay test** | Two identical submissions with one idempotency key → **one effect, two records** | R5, 14D concurrency & replay integrity |
| **Chaos test** | Kill worker + Collector + LLM adapter mid-incident → **no action lost or duplicated** | 14A/14C/R17 |
| **Guardrail tests** | Injection flagged (Q); malformed output rejected (R); budget stops loop (R) | R16 |
| **Config-change test** | Edit objective → indicator/burn/tier recompute from stored data | R1 acceptance |

Keep **raw results, timestamps, the frozen commit, the seed, environment and dependency versions** in one place (14D).

## 3. Rules of evidence (14D) — the evidence doc

One `docs/EVIDENCE.md` (or a section here) with, for each demonstrated behaviour: **environment, workload, test steps, expected result, observed result, logs/metrics, limitations.** Label every result:

| Label | Meaning |
|-------|---------|
| **implemented** | Code exists and runs |
| **simulated** | Behaviour shown against a fixture / simulated cluster |
| **measured** | A real measurement with a stated method (route, percentile, concurrency, duration) |
| **proposed** | Designed but not built in the window |

> A run labelled **not tested** is worth more than an unlabelled claim, because a reviewer can trust the difference. A diagram or screenshot does **not** prove a recovery.

## 4. Final readiness checklist (Section 15)

- [ ] A teammate can follow the README and start the application.
- [ ] R1–R6 are visible in the demo and the AI contribution is explainable.
- [ ] The eight baseline scenarios can be reproduced.
- [ ] Incidents, budgets and history survive refresh and restart.
- [ ] The repository is accessible and the frozen commit is identifiable.
- [ ] Every member can explain their contribution.

Extended (Part II required):
- [ ] R7–R17 demonstrable; at least one port swaps fixture→live by config.
- [ ] 2 API instances behind the load balancer; killing one keeps the UI working; replayed action applies once.
- [ ] Real OTel Collector pipeline runs; 90s outage handled in labelled degraded mode.
- [ ] The three 14B alerts fire and clear with evidence.
- [ ] Bounded agent: trajectory replay, kill switch, autonomy change L2→L3, Q flagged, R rejected + budget stop.
- [ ] 5 ADRs + C4 diagram present.
- [ ] Evidence doc complete, every result labelled.

## 5. Submission (Section 15)

- Provide the repository URL to the judging panel at the checkpoint review (repo is already created, private).
- By code freeze: completed source + runnable app at the team's workstation, final commit hash identified to judges.
- Public visibility not required; judges may request access — grant it then.
- **Do not commit credentials**; provide a configuration example with placeholder values.
- After freeze: running the frozen app and entering demo records is allowed; **modifying source, prompts, models or other artifacts is prohibited.**

---

Next: [`08-GAPS-RISKS-DECISIONS.md`](08-GAPS-RISKS-DECISIONS.md).
