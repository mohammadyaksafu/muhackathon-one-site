# Build Status

Live tracker of what is implemented vs. planned. Update as the build proceeds.
Full requirement definitions: [`02-REQUIREMENTS-MATRIX.md`](02-REQUIREMENTS-MATRIX.md).

## Legend
✅ done & verified · 🟡 in progress · ⬜ not started

## Foundation
| Item | State | Notes |
|------|-------|-------|
| Organizer fixtures/tools/stack copied in | ✅ | `fixtures/`, `tools/`, `stack/`, `examples/`, `starter/`, `tests_ref/` |
| Config externalised | ✅ | `config/slo.yaml`, `config/agent.yaml` (from templates) |
| Pure domain-core package | ✅ | `app/core/` — models, slo, attribution, blast, remediation, lifecycle |
| Fixture adapter | ✅ | `app/adapters/fixtures.py` — replays compact scenarios |
| Persistence store | ✅ | `app/adapters/store.py` — SQLite; incidents/history/idempotency survive restart |
| Orchestration service | ✅ | `app/service.py` — runs chain, persists, drives lifecycle |
| API + operator UI | ✅ | `app/api/main.py` + `app/ui/index.html` — runnable web app |

## Requirements
| Req | State | Evidence |
|-----|-------|----------|
| **R1** Indicator + exclusions + burn | ✅ | `app/core/slo.py`; `scripts/verify_r1.py` → **ALL 8 scenarios match** `tests_ref/acceptance/cases-part1.json` exactly (A 14.2%/142×, B 0.7%/7×, C 0.5%, D 4%/40×, E 0.04%) |
| **R2** Attribution + evidence | ✅ | `app/core/attribution.py`; `verify_chain.py` → A attributes `DestinationRule/ledger-service` 200→20 (a41f9c2) w/ 6 evidence links; D/E/H decline correctly |
| **R3** Blast radius + severity | ✅ | `app/core/blast.py`; E=SEV-2 pod named, D amplification ×3, A=SEV-1 |
| **R4** Recovery ladder + safety chain | ✅ | `app/core/remediation.py`; F holds (recent human + emergency), G escalates (self-heal) |
| **R5** Execute idempotently + audit | 🟡 | execute + idempotent replay + audit trail done (simulated cluster); outbox/worker next |
| **R6** Prove chain + close-when-closed | 🟡 | lifecycle + verify + close-refusal done; full fault-proof + escalation-on-failed-remediation next |
| **R7** OTel Collect | ✅ | real OTel Collector stack running (`stack/`); `app/collect.py` forwards 3 signals through it, tail-samples error traces, dedupes (no double-count), degraded-mode on outage; `/collect/*` + UI |
| **R8** 72h Observe | ✅ | `analysis.observe` — 4 tiers over 72h 1-min counters, counter-reset + scrape-gap + no-data, per-merchant SLI (M-1007 100%), latency SLI, low-traffic guard, Prometheus-rule export |
| **R9** Query Correlate | ✅ | `analysis.correlate` — PromQL/LogQL/TraceQL queries (bounded), join by trace_id, gaps reported, orphan CLIENT spans kept |
| **R10** Mechanism Attribute | ✅ | `analysis.attribute_advanced` — response_flags×reporter matrix, 4 change sources, ranked by mechanism, author/merger/bot/service-account split |
| **R11** Git-Saga Remediate | ✅ | `analysis.remediate_saga` — 7-step compensatable saga, sync-window/flux hazards, field-level revert |
| **R12** cause+symptom Verify | ✅ | `analysis.verify_cause_symptom` — cause-removed AND symptom-resolved with hold; metastable (M) held, no loop |
| **R13** Self-observability + alerts | ✅ | `analysis.meta_health` — own SLO + dead-man's switch + the three 14B alerts fire/clear |
| **R14** Calibration Learn | ✅ | `analysis.calibration` — precision/abstention/evidence-validity over A-H, post-incident review, operator-correction reuse |
| **R15** Bounded agent | ✅ | `app/agent.py` — observe→plan→act via typed tools, autonomy L0–L3, kill switch, trajectory; `/agent/*` + UI |
| **R16** Guardrails as code | ✅ | INPUT (Q: injection flagged), TOOL (allowlist+dry-run+idem), OUTPUT (schema+evidence-id), POLICY (no autonomy raise), BUDGET (R: loop detection stops + escalates) |
| **R17** Load-balanced Serve | ⬜ | `stack/lb/nginx.conf` ready |
| API (FastAPI + endpoints) | ⬜ | contract in `docs/reference/API.md` |
| Operator UI | ⬜ | minimal web UI next |
| Architecture test | ⬜ | import-linter: core must not import adapters |

## How to verify what exists today
```bash
pip install pyyaml
python -I scripts/verify_r1.py      # prints the indicator for A–H; asserts A–E match acceptance values
python starter/load_fixture.py A    # organizer's loader (sanity check on the data)
python tools/check_fixtures.py      # organizer's own fixture checker (every check should PASS)
```

## Next implementation order (see 06-BUILD-PLAN.md)
1. R2 attribution engine (rules: object/field/change by mechanism + evidence links + decline path) → verify on A (DestinationRule/ledger-service) and a decline scenario.
2. R3 blast radius + severity → verify E = SEV-2 with pod named.
3. R4 safety chain → verify F (hold recent human change) and G (escalate on self-heal conflict).
4. SQLite store + lifecycle state machine (R5/R6) → full chain A to verified closure.
5. FastAPI endpoints + minimal operator UI → the interactive application.
6. Part II: R17 (compose + nginx), R7 (Collector), R13 alerts, then R8–R16 depth.
