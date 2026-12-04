# Build Status

What is implemented, and the check that proves it. Full requirement definitions:
[`02-REQUIREMENTS-MATRIX.md`](02-REQUIREMENTS-MATRIX.md). Judges' walkthrough with live links: `/mywork/` on the running app.

## Legend
✅ done & verified by an automated check · 🟡 done, demonstrated in the console only

## Requirements
| Req | State | Where to see it | Automated check |
|-----|-------|-----------------|-----------------|
| **R1** Indicator, exclusions, burn ladder, config not constants | ✅ | Incidents (INC-B, INC-D) · Platform → change objective live | `verify_r1.py` · `verify_controls.py` (live objective recomputes on both instances, no re-ingest) |
| **R2** Attribution with evidence, decline when insufficient | ✅ | INC-A, INC-H | `verify_chain.py` |
| **R3** Blast radius, amplification, severity | ✅ | INC-E (SEV-2, pod named), INC-A (SEV-1) | `verify_chain.py` |
| **R4** Recovery ladder + safety chain | ✅ | INC-F (recent human change held), INC-G (self-heal controller) | `verify_chain.py` |
| **R5** Idempotent execution + audit | ✅ | Plan & safety chain card, history | `verify_platform.py` (replay applied once) |
| **R6** Whole chain; failed remediation escalates, never loops | ✅ | Incidents → Human control → failure drill | `verify_controls.py` (2nd failed recovery escalates with an evidence bundle; erroring remediation escalates after max attempts) |
| **R7** Collect through a real OTel Collector | ✅ | Collect page; Collector + Tempo + Loki + Prometheus in `docker-compose.yml` | `verify_platform.py` (4 Collector faults × 2 scenarios) |
| **R8** Observe (72h, 4 tiers, M-1007, latency, no-data) | ✅ | Analysis | `verify_part2.py` |
| **R9** Correlate by query, gaps reported | ✅ | Analysis | `verify_part2.py` |
| **R10** Attribute by mechanism, 4 change sources, variants | ✅ | Analysis | `verify_part2.py` |
| **R11** Git saga (real Git, field-level revert, sync window) | ✅ | Analysis → Run the saga in real Git | `verify_platform.py` |
| **R12** Verify cause + symptom (metastable M) | ✅ | Analysis | `verify_part2.py` |
| **R13** Self-observability, own SLO, 3 alerts, degraded modes | ✅ | Platform | `verify_platform.py` · `/meta/health` degraded_modes |
| **R14** Calibration + corrections change a later decision | ✅ | Analysis | `verify_learning.py` |
| **R15** Bounded agent, L0–L3, kill switch, approval timeout, take over, resume, reopen | ✅ | Bounded Agent · Incidents → Human control | `verify_part2.py` · `verify_controls.py` |
| **R16** Guardrails as code (input, tool, output, policy, budget incl. tokens + hourly actions) | ✅ | Bounded Agent (Q, R) | `verify_part2.py` · `verify_controls.py` |
| **R17** 2 API instances behind nginx, separate worker, shared outbox | ✅ | Platform | `verify_platform.py` |
| **14C** Two query paths with failover; fail closed on actions | ✅ | Platform → Resilience | `verify_controls.py` |
| Architecture test (core is pure) | ✅ | `backend/.importlinter` | `lint-imports` · `verify_controls.py` |
| pytest suite + CI/CD (GitHub Actions: test → build → deploy → smoke test) | ✅ | `backend/tests/`, `.github/workflows/ci-cd.yml` | `python -m pytest` (74 fast + 9 end-to-end) |
| API docs with ready-to-run parameters | ✅ | `/api/docs` | browser-checked: every POST/PUT pre-filled |

## How to verify
```bash
cd backend && pip install -r requirements.txt
for s in verify_r1 verify_chain verify_part2 verify_platform verify_controls verify_learning verify_scores verify_logs verify_ml; do
  python -I scripts/$s.py
done
lint-imports
python -m pytest            # 74 fast tests + the 9 scripts above as end-to-end tests
```
