# CHANGES — `feature/real-world-ui-and-demo-data`

> **Merged into `main` as a squashed commit (branch `fix/unique-incident-per-ingest`).** What landed: the demo board seeded on first start (`app/demo_data.py`, atomic claim so two API instances seed once), `POST /reset-demo`, `GET /scenario-catalog` (`app/scenarios.py`), and per-run incident ids as an **opt-in** (`POST /ingest/{s}?new_run=true`, the *New incident per replay* switch on *Incidents*); the plain ingest keeps the stable `INC-{s}` id the docs, the agent and the API walk-through use. The branch's console rewrite was not taken because `main` had since gained the same features (scenario names, search/filters, BST times, guidance); the original notes follow.

Branch: `feature/real-world-ui-and-demo-data` · Base: `main` (`727e4c7`)
Theme: turn the scenario browser into the operator's tool it is supposed to be — real demo data on first run, incident-first console, scenario context everywhere, everything verified against the hackathon rules (Section 15 deliverables, Section 16 FAQ, R1–R17 matrix in `docs/02-REQUIREMENTS-MATRIX.md`).

---

## Why

Before this branch the console opened on an **empty incident list** next to eight bare letter buttons (A–H). To see anything, the operator had to know that clicking a letter "seeds a scenario" — a demo harness, not an incident commander. The problem statement asks for a platform an on-call engineer at 02:05 would actually use, with "persistent demo data and the baseline scenarios available" (Section 15 deliverable 1) and seeded demo accounts for the roles (Section 16).

After this branch: sign in → the board is already populated with live incidents in mixed states → pick one → the platform tells you what it found, what it refuses to do and why → you approve, execute (idempotently), watch the verified recovery, close. Scenarios are still available, but as a **replay catalog with human-readable context** instead of bare letters.

---

## Commit 1 — `feat(backend): scenario catalog API, persistent demo data, demo reset endpoint`

| File | Change |
| --- | --- |
| `backend/app/scenarios.py` **(new)** | Human-facing scenario catalog: title, one-line blurb, "watch for", requirement band (R1–R6 / R8–R14) for baseline A–H and advanced I–Q. Titles come from the fixture indexes; the copy was written after **running the real pipeline on every scenario** (see "Verified behavior" below), so each blurb describes what the platform actually does on that data. |
| `backend/app/demo_data.py` **(new)** | Idempotent demo seeding (kv-table marker so restarts don't double-seed). Seeds all 8 baseline incidents, then walks INC-A and INC-B through the **full lifecycle as the demo SRE**: approve → execute (idempotency key recorded) → verify → close. Leaves INC-C/F `AWAITING_APPROVAL` and D/E/G/H `ESCALATED` so the board has open work for a first-time user. |
| `backend/app/api/main.py` | ① `/scenario-catalog` endpoint (public, like `/scenarios`). ② FastAPI startup hook seeds demo data on first boot — never blocks boot on failure. ③ `/reset-demo` (admin-only): wipe + re-seed, the "data reset/seed steps" Section 15 requires of the README. |

Verified behavior baked into the catalog copy (rules adapter, computed live):

```
A Connection pool collapsed        AWAITING_APPROVAL SEV-1  attributed; roll_back held (human-recency guard)
B Canary is failing                EXECUTING         SEV-2  0.7% real vs 13.6% raw; auto-execute (safe by default)
C Mesh is shedding                 AWAITING_APPROVAL SEV-2  limiter 429s excluded from edge SLI
D Retries amplified it             ESCALATED         SEV-1  attribution declined: mechanism unexplained by any change
E One pod crashed                   ESCALATED         SEV-2  attribution declined: no config change in window
F A human just changed it           AWAITING_APPROVAL SEV-1  held: 22-min-old human commit + EMERGENCY- pattern
G Self-healing controller fights    ESCALATED         SEV-1  refused: argocd would flapping-loop an out-of-band revert
H The remediation fails            ESCALATED         SEV-1  declined; closure impossible without verified recovery
```

## Commit 2 — `feat(ui): operator-first console, seeded demo board, replay catalog`

| File | Change |
| --- | --- |
| `frontend/src/pages/Console.tsx` | The core rewrite. **Incident board first**: seeded incidents on login, open-before-resolved sorting, text search, SEV filter chips, 10s auto-refresh, relative timestamps ("2 min ago"). "Seed a scenario" letters → **"Replay a scenario" catalog dialog**. Detail view gains a **next-step guidance banner** per lifecycle state ("Your call — the platform is holding: *guard reason*"), BST timestamps on window/commits, a **Scenario context card** (what this fixture demonstrates + requirements), and a **"Reset demo"** button (admin) hitting `/reset-demo`. |
| `frontend/src/pages/ReplayDialog.tsx` **(new)** | The catalog dialog: baseline/advanced tabs, search, and per-scenario title / blurb / watch-for / requirement band from `/scenario-catalog`. Replaying runs the full Observe→Attribute→Decide chain live and lands the incident on the board. |
| `frontend/src/pages/Login.tsx` | Demo accounts now describe the person behind the role ("SRE On-Call — the engineer paged at 02:05", "Platform Engineer — owns the mesh and GitOps", "Service Owner / Manager — watches the error budget"), matching the statement's four named users. Sign-in note that the board is pre-seeded. |
| `frontend/src/pages/Agent.tsx` | Scenario buttons get hover context (title + blurb) from the catalog; Q/R guardrail demos labelled in place. |
| `frontend/src/pages/Collect.tsx` | Hard-coded `ADV` letter list → catalog-driven buttons with hover context. |
| `frontend/src/pages/Analysis.tsx` | Selected scenario shows its title/blurb/watch-for inline above the R8–R14 cards; buttons get hover context. |
| `frontend/src/api.ts` | `scenarioCatalog()` and `resetDemo()` API bindings. `execute` keeps a **deterministic idempotency key** (`exec-${id}`) so a double click is a true idempotent **replay** — the returned outcome is the original one and the audit trail records `action_replayed` (R5). |
| `frontend/src/types.ts` | `closure` field (closed-by + budget) surfaced for the resolved-state banner. |

## Commit 3 — `docs:` PROMPTS.md, CHANGES.md, README demo roles

This file, [`PROMPTS.md`](PROMPTS.md) (the originating prompts, verbatim, with the requirement mapping), and the README § "Demo roles & demo data" section covering seeded accounts, what the pre-seeded board shows, and reset/re-seed commands.

---

## What was verified before committing

- `python -I scripts/verify_r1.py` → exit 0 (all 8 scenarios match `cases-part1.json`)
- `python -I scripts/verify_chain.py` → exit 0 (R2/R3/R4 behaviour)
- Acceptance cases from `tests_ref/acceptance/cases-part1.json` re-checked against fixtures: **8/8 PASS** (requests / raw errors / exclusions / user-visible errors per scenario)
- `tsc --noEmit` → clean; `npm run build` → clean production bundle
- Full HTTP workflow against a live server: login (3 roles) → seeded board (8 incidents, correct states) → approve → execute → **idempotent replay returns the original outcome and records `action_replayed`** → verify → close → server restart → incidents, closure and history survive (SQLite persistence)
- Role permissions hold through the new endpoints: viewer 403 on approve/seed; sre 403 on reset-demo; admin allowed
- The browser UI itself was driven end-to-end (sign in → board → select → approve → execute → verify → close → toast → audit trail updated; replay dialog lists all 17 scenarios with context)
- `frontend/src` only; no changes to the pure core (`app/core/`), fixtures, or acceptance cases — the architecture contract (core never imports adapters) is untouched

## What did NOT change (deliberately)

- The hexagonal core, lifecycle state machine, guardrails and fixtures — behavior comes from the same verified pipeline as before; only presentation and demo-data did not exist
- The auth model (roles/permissions identical to `backend/app/auth.py`)
- Docker/compose topology (R17) — the demo seed runs inside the container the same way (startup hook, shared SQLite volume)

## Known limitations (pre-existing, unchanged)

- The reasoning adapter defaults to `rules` unless an LLM key is configured in `backend/.env` (see `backend/.env.example`); the seeded narratives are rules-generated
- Remediation execution against the "mesh" is simulated and labelled `[SIMULATED]` in the audit trail, per the statement's allowance for local stand-ins
- Advanced scenarios I–Q are analysis/collect demos; they don't create board incidents by design

## Run it

```bash
# backend
cd backend && python -m pip install -r requirements.txt
python -m uvicorn app.api.main:app --port 8080   # demo board seeds itself on first boot
# frontend
cd frontend && npm install && npm run dev         # http://localhost:5173
# reset the demo board any time (admin login required)
curl -X POST http://localhost:8080/reset-demo -H "Authorization: Bearer $ADMIN_TOKEN"
```
