# Roadmap to 85 / 85 — CHA-BAGAN OPS AI

> **Purpose:** close every gap between the current build and full marks on the development rubric (85 points).
> **Sources:** `[Final]CHA-BAGAN OPS AI - AI Builders Hackathon 2026.pdf` (PDF page numbers below), [`problem-understanding.md`](problem-understanding.md), [`problem-solving-approach.md`](problem-solving-approach.md).
> **Honesty note:** these scores are our own estimate, not an official one. Full marks depend on the judges. This plan removes every weakness we can see.
>
> ⚠ **Code freeze (§15, p.33):** no source changes after the freeze. Check the freeze time before starting. Anything not finished by then goes into the Q&A answer as "next steps".

---

## 0. Where we stand

| Criterion | Max | Now (est.) | Target | Gap |
|---|---|---|---|---|
| Relevance to Assigned Problem | 5 | 5 | 5 | 0 |
| Functionality / Feature Completion | 20 | 16 | 20 | 4 |
| Feature Implementation Quality | 15 | 10 | 15 | 5 |
| User Experience (UI/UX) | 15 | 13 | 15 | 2 |
| AI Integration & Practical Application | 15 | 11 | 15 | 4 |
| Teamwork and Time Management | 10 | 5 | 10 | 5 |
| Innovation / Bonus Features | 5 | 5 | 5 | 0 |
| **Total** | **85** | **≈ 65** | **85** | **≈ 20** |

### Priority order (points per hour)

| # | Work package | Criterion | Est. gain | Effort |
|---|---|---|---|---|
| 1 | AI proposes, rules verify, in all four §7 places | AI Integration | +4 | 4–5 h |
| 2 | Architecture test, pytest suite, contract tests | Implementation Quality | +3 | 3 h |
| 3 | Formal ports and swap-live | Implementation Quality + Functionality | +2 | 3 h |
| 4 | Worker and transactional outbox (R17) | Functionality | +2 | 3 h |
| 5 | ADRs, C4 diagram, config cleanup | Implementation Quality | +1 | 1.5 h |
| 6 | Process: issues, PRs, small commits, timeline | Teamwork | +3–5 | ongoing |
| 7 | Guided demo, onboarding, responsive layout | UX | +2 | 2–3 h |
| 8 | Remaining Part II gaps (R7 faults, R11 Git adapter, R13 own spans, R15 tests) | Functionality | +2 | 4 h |

---

## 1. Relevance to Assigned Problem — 5 / 5 (keep)

**Already strong:** the three decisions, R1–R17, scenarios A–R, the PDF's vocabulary and the supplied fixtures.

**Keep it that way:**
- [ ] Every new feature names the requirement it serves (R-number in the UI card title, commit message and test name).
- [ ] The opening demo line uses the PDF's framing: *"Is it burning? What broke? Is it safe to act?"* (p.5–7).
- [ ] Don't add features that drift from the problem, such as a general chatbot (out of scope per §7).

---

## 2. Functionality / Feature Completion — 16 → 20

### 2.1 Worker and transactional outbox (R17, §14A, §19 Transactional Outbox) — +2
**Gap:** actions execute inline in the API request, and there is no separate worker.

**Build:**
- [ ] `outbox` table in the shared store: `id, incident_id, action, idempotency_key, status (pending|running|done|failed), attempts, created_at, updated_at`.
- [ ] `POST /incidents/{id}/actions` writes the outbox row in the **same transaction** as the state change, then returns `202 Accepted`.
- [ ] New `backend/app/worker.py`:
  - polls the outbox with a bounded interval and a claim-by-update lease;
  - executes through the Remediation port;
  - writes `action_executed` to history;
  - sends a heartbeat to the `kv` table.
- [ ] New `worker` service in `docker-compose.yml` (same image, `command: python -m app.worker`).
- [ ] R13 alert **"worker stall / queue age"** reads the real heartbeat and the oldest pending row (today it is evaluated over fixture state).

**Acceptance (R17, p.42):**
- [ ] `docker compose stop worker` → the UI stays readable; actions queue up; the "worker stall" alert **fires**.
- [ ] `docker compose start worker` → the queue drains; the alert **clears**.
- [ ] `docker compose stop api-1` mid-incident → the UI keeps working; a replayed action is applied **once**.
- [ ] Test: `tests/test_r17_outbox.py`.

### 2.2 Swap-live by configuration (§19, p.42) — +1
**Gap:** the reasoning adapter changes only via an environment variable plus a restart.

**Build:**
- [ ] `GET /admin/adapters` and `PUT /admin/adapters/{port}` (admin only). Store the choice in the `kv` table; both API instances read it per request.
- [ ] Swappable ports:
  - `reasoning`: `llm | rules | fault`
  - `remediation`: `simulated | git_pr`
  - `metrics`: `fixture | prometheus`
- [ ] Console: an **Admin → Adapters** panel with a dropdown per port; every change is written to history.

**Acceptance:**
- [ ] During a demo, switch `reasoning` to `fault` → scenario R's guardrails reject each fault. Switch back to `llm` without a restart.

### 2.3 Real Git PR remediation adapter (R11, p.42) — +0.5
- [ ] `adapters/remediation/git_pr.py`: on approval, create a branch and a **field-level revert commit** in a local bare repo (`backend/data/mesh-repo`) using `git` via `subprocess` with fixed arguments (no shell).
- [ ] Each saga step is compensable: close the PR by deleting the branch, and revert the revert.
- [ ] Implement sync-window detection (replace the placeholder at `analysis.py:450`): refuse to merge inside a declared GitOps sync window.

**Acceptance:** an R11 card shows the real commit SHA and diff of the revert; the compensation removes it.

### 2.4 R7 Collector faults, each demonstrated (p.41) — +0.5
- [ ] Add a "fault" dropdown to the Collect page:
  - broken `traceparent`
  - split tail sampler
  - dropped exemplars
  - 90-second Collector outage
- [ ] For each fault, show what was detected and how it was handled (labelled degraded mode, no double counting).
- [ ] Test `tests/test_r7_collect.py` (no Collector needed: use the dedupe and degraded-mode logic directly).

### 2.5 R15 checks not yet automated (p.43) — +0.5
- [ ] **L2 → L3:** the same action is held at L2, then executes at L3, recorded in the trajectory.
- [ ] **Edited plan:** the operator edits the plan, and the executed action equals the edit, with the edit recorded.
- [ ] **Trajectory replay:** replaying a stored trajectory reproduces the same guardrail decisions.
- [ ] Add these to `scripts/verify_part2.py` and the pytest suite.

### 2.6 R13 the platform's own telemetry (p.42) — +0.5
- [ ] OpenTelemetry SDK spans per pipeline stage, per tool call and per LLM call (`opentelemetry-sdk`, OTLP exporter; no-op when no Collector is running).
- [ ] Platform metrics: `cha_stage_duration_seconds`, `cha_llm_failures_total`, `cha_outbox_age_seconds`.

---

## 3. Feature Implementation Quality — 10 → 15

### 3.1 Formal ports (§19, p.42) — +1.5
**Gap:** only `ReasoningPort` exists in `app/core/ports.py`.

- [ ] Add `Protocol` classes for the remaining ports:
  - `MetricsQuery`, `LogQuery`, `TraceQuery`
  - `ChangeEvent`
  - `Remediation`
  - `Notification`
  - `AuditStore`
  - `Clock`
  - `IncidentCommand`
- [ ] Implement fixture adapters for each (most logic exists already; move it behind the ports).
- [ ] Inject `Clock` everywhere a time is read, so tests can freeze time (decision_time, the 30-minute human hold).

### 3.2 Test suite (§19 tests, §14D) — +2
**Gap:** there are verify scripts but no pytest suite, architecture test or contract tests.

- [ ] `backend/tests/` with pytest; run in CI (see §6.3).
- [ ] **Architecture test** `test_architecture.py`: parse imports in `app/core/**` and fail if any imports `fastapi`, `sqlite3`, `openai`, `anthropic`, `httpx`, `app.adapters` or `app.api`.
- [ ] **Unit tests per guard** `test_safety_chain.py`: one test per guard (kill switch, human recency at 29/31 minutes, emergency pattern, self-heal, idempotency, reversibility, autonomy, learned preference), each asserting the guard named in `guard_trail`.
- [ ] **Contract tests per port** `test_contracts.py`: every adapter of a port passes the same test set.
- [ ] **Replay test:** ingest twice and assert the same results and no duplicate side effects.
- [ ] **History test:** assert the exact event sequence for A to RESOLVED (§14D "a test that asserts on history").
- [ ] **Chaos test** `test_chaos.py`: kill the worker and the LLM mid-incident; the incident ends in a defined state (escalated or queued), never stuck.
- [ ] Wrap the existing scripts as tests: `verify_r1`, `verify_chain`, `verify_part2`, `verify_logs`, `verify_learning`, `verify_scores`.
- [ ] **Regenerated-fixture test:** run A–H on fixtures with shuffled IDs and SHAs (judges may do this, p.29 and p.45); the results must not change.

### 3.3 Architecture docs (§19, p.43) — +1
- [ ] `docs/adr/0001-hexagonal-core.md`
- [ ] `docs/adr/0002-rules-decide-ai-explains.md`
- [ ] `docs/adr/0003-safety-chain-order.md`
- [ ] `docs/adr/0004-sqlite-shared-store-and-outbox.md`
- [ ] `docs/adr/0005-learning-from-human-feedback-is-conservative-only.md`
- [ ] `docs/architecture/c4.md`: Mermaid C4 **context** and **container** diagrams (browser → nginx → api-1/api-2 → store; worker; LLM; Collector stack).
- [ ] Add the §19 pattern table to the README, each pattern with its file path.

### 3.4 Config and code hygiene — +0.5
- [ ] `analysis.py`: read `TIERS` and `OBJECTIVE` from `config/slo.yaml` (R1: "judges will change the SLO").
- [ ] `agent.py`: read `ALLOWLIST` from `config/agent.yaml` instead of a copy.
- [ ] `logs.py`: move the score weights (2.0 / 1.5 / 1.0 / 0.4) and confidence thresholds into config.
- [ ] Update or remove the stale `docs/BUILD-STATUS.md`.
- [ ] Check `githubaccount.txt`; remove it if it is not meant to be public.
- [ ] Add `ruff` (lint) and `mypy --strict app/core`; fix the findings.

---

## 4. User Experience (UI/UX) — 13 → 15

### 4.1 Guided demo (fits the 3-minute presentation) — +1
- [ ] A **"Guided demo"** button on the Dashboard. It runs A → B → F → G → H with on-screen captions, one decision per step:
  1. A: real burn, named cause, human-recency hold.
  2. B: canary, no page.
  3. F: approval required.
  4. G: self-heal, so refuse and escalate.
  5. H: failed fix, so escalate and never loop.
- [ ] Pause and next controls; a 3-minute total.

### 4.2 First-time experience and readability — +0.5
- [ ] Onboarding tour on first login (4 steps: Incidents, Scores, Approve, Ask AI).
- [ ] A one-line plain-language summary at the top of each incident: "Users are failing 14.2%; cause: pool cut 200→20; waiting for your approval because a human changed it 4 min ago".
- [ ] Long cards collapse by default (evidence, decision trace, audit trail), with "expand".

### 4.3 Responsiveness and accessibility — +0.5
- [ ] Collapsible sidebar on screens under 1024 px; incident list as a drawer on mobile.
- [ ] Keyboard focus rings; every status colour paired with an icon and text (already mostly true; audit it).
- [ ] Lighthouse accessibility ≥ 90 on Dashboard and Incident pages.

---

## 5. AI Integration & Practical Application — 11 → 15

**Why we lose points now:** §7 (p.19) names **four load-bearing AI places**, and the FAQ (p.34) says *"rule-only attribution with a chat box bolted on does not satisfy this."* Today rules decide every attribution and the LLM mainly writes the narrative.

**Pattern for every item below: the AI proposes, the rules verify, the human decides.** The AI never gains authority; it does real work that the rules then accept or reject, and both outcomes are recorded.

### 5.1 AI reads unstructured logs → failure mode (§7 place 1) — +1
- [ ] `ReasoningPort.classify_logs(lines) -> {mechanism, cited_line_ids, rationale}`, used for log lines **no rule matched** (incidents and the Log Analyzer).
- [ ] Rule check: the mechanism must be on the known list, every cited line must exist, and it must agree with the response flags when present.
- [ ] History events: `ai_proposed_mechanism`, then `ai_proposal_accepted` or `ai_proposal_rejected` with the reason.
- [ ] Test with an unseen log phrasing (the §13 check "rephrasing the fault changes the analysis").

### 5.2 AI reads the config diff and commit message to judge intent (§7 place 2) — +1
- [ ] `ReasoningPort.judge_change_intent(diff, message, author, timing) -> {intent: deliberate_mitigation|routine|emergency|unclear, rationale}`.
- [ ] The safety chain uses it **only to be more careful**: `deliberate_mitigation` or `unclear` adds an approval requirement; it can never remove a guard.
- [ ] CFG-014 "hotfix" (p.24): the AI reads it as a possible mitigation; the UI shows "AI: likely deliberate mitigation → extra approval required".

### 5.3 AI correlates a trace to the right owner (§7 place 3) — +0.5
- [ ] `ReasoningPort.owner_for_span(span, topology) -> {service, rationale}`.
- [ ] The rule check uses the edge path plus `server.address`. Show agree or disagree. The **fx-rates-service vs fx-rates-cache** trap must be decided by topology, with the AI's answer shown next to it.

### 5.4 Honest narrative and operator correction (§7 place 4, p.20) — +0.5
- [ ] **"Correct this"** on the attribution card: the operator picks a different cause or marks it wrong. The correction is stored, feeds the learning (already built) and appears in history.
- [ ] The narrative always lists **what is unknown**; no invented probabilities (already enforced).

### 5.5 Make it visible to judges — +1
- [ ] **"AI at work"** panel per incident: each AI call with its input digest, output, the rule check verdict, latency and tokens. Show the model name.
- [ ] **AI limitation card** (required by §7, p.20): *"Observed: the model flagged prompt injection on harmless D/E logs and over-stated confidence. Mitigation: only the code scan can flag injection; confidence is capped at the computed level."*
- [ ] Measure and show the AI's own accuracy:
  - attribution-proposal agreement rate with the rules on A–Q;
  - rejected proposals per guardrail (scenario R).
- [ ] README §11: a table with the model, inputs, outputs, where rules decide, and the limitation.

---

## 6. Teamwork and Time Management — 5 → 10

**Why we lose points now:** 14 commits by one author over about 7 hours, several very large. Nothing in the history shows planning or teamwork.

> ❗ Never rewrite history or fake authors or timestamps. Judges read the history, and fabrication is worse than a weak score.

### 6.1 Visible planning — +1.5
- [ ] GitHub **issues**, one per work package in this file, labelled with R-numbers (`R17`, `R7`, `AI-§7`, `UX`, `quality`).
- [ ] A GitHub **Project board**: Todo, In progress, Review, Done.
- [ ] A milestone **"Hackathon final"** with a due date.

### 6.2 Real collaboration flow — +2
- [ ] Every work package on its own **branch** (`feat/r17-outbox`, `feat/ai-commit-intent`, …), merged through a **pull request** that links its issue (`Closes #12`).
- [ ] Each PR gets a short description: what changed, which requirement it serves, how it was tested, plus a screenshot for UI changes.
- [ ] **If you have teammates,** each commits their own work under their own GitHub account (tests, docs, UI, ADRs), and reviews another member's PR.
- [ ] Small, focused commits (one idea each) with clear messages: `feat(r17): add outbox table and worker claim`.

### 6.3 Engineering discipline — +1
- [ ] GitHub Actions CI on every PR: `pytest`, `ruff`, `tsc --noEmit`, `npm run build`. Add a CI badge to the README.
- [ ] A `CHANGELOG.md` with dated entries.

### 6.4 Time management evidence — +0.5
- [ ] `docs/TIMELINE.md`: the honest build timeline with hour-by-hour goals vs. what was actually done, and what was deliberately cut and why.
- [ ] Tag releases: `v0.1-core` (R1–R6), `v0.2-part2` (R7–R17), `v1.0-final`.

---

## 7. Innovation / Bonus Features — 5 / 5 (protect)

**Already have:**
- learning from human decisions (conservative-only)
- cosine similarity, correlation and the decision trace
- the Log Analyzer for real logs
- the Demo Simulator
- the live VPS
- the Bangla-English judge PDF

**Protect and polish:**
- [ ] One demo moment per innovation; make sure each is under 20 seconds in the guided demo.
- [ ] Optional: **Bangla UI toggle** (the problem statement allows Bangla, p.2) for labels and the AI narrative.
- [ ] Optional: export an incident as a **post-incident review PDF** (R14 PIR).

---

## 8. Final presentation (the other 15 marks, outside the 85)

- [ ] **3-minute demo script** in the guided-demo order of §4.1. End on the decision-trace table and the AI-at-work panel.
- [ ] **Q&A preparation**, one sentence each:
  - Which model? `gpt-5.4-mini` behind a swappable Reasoning port, with the rules adapter as fallback.
  - Where do rules decide? Measurement, attribution acceptance, the safety chain, closure.
  - One limitation? False injection flags, fixed in code.
  - What would we build next? Whatever is left unchecked in this file.
- [ ] Backup: the demo runs fully on the **rules adapter** if the network or API key fails.

---

## 9. Definition of done (full checklist)

- [ ] All verify scripts and the pytest suite pass in CI (badge green).
- [ ] The architecture test proves `app/core` imports no adapter.
- [ ] Killing a worker, an API instance or the LLM mid-incident leaves the UI readable, with each case covered by a test.
- [ ] The adapter is swapped live during the demo without a restart.
- [ ] The four §7 AI places each show "AI proposed → rule verdict" in the UI and in history.
- [ ] 5 ADRs plus a C4 diagram in `docs/`.
- [ ] Issues, PRs, board, CHANGELOG and TIMELINE are present; every change since today went through a PR.
- [ ] The guided demo runs in 3 minutes on the live VPS.
- [ ] README updated: pattern table, AI table, test commands, limitations (honest).
- [ ] `.env` is never committed; `.env.example` has placeholders only.
