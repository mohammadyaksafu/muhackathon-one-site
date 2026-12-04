# Best ML Solution for CHA-BAGAN OPS AI

> **Question answered here:** the project already has rules and an LLM. Which machine-learning design is best for *this* problem, and why is it better than what exists today?
> **Short answer:** a **hybrid "ML proposes → rules verify → human decides"** design with three small local models plus the existing LLM. Rules keep every decision; ML fixes the places where rules are blind.
> References: `[Final]CHA-BAGAN OPS AI - AI Builders Hackathon 2026.pdf` (p. = page), [`problem-understanding.md`](problem-understanding.md), [`ROADMAP-TO-85.md`](ROADMAP-TO-85.md).

> ✅ **Implemented** (M1, M2, M3 + rule verifier): `backend/app/ml/`, model card [`model-card-m2.md`](model-card-m2.md), checks `backend/scripts/verify_ml.py` (22/22).
> Measured: M2 held-out macro-F1 **0.73** on unseen phrasings; all A–H verdicts unchanged.
> M4 (onset detector) was not built.

---

## 1. What exists today

| Layer | How it works now | Strength | Weakness |
|---|---|---|---|
| Measurement (SLI, budget, burn) | Arithmetic over request rows and counters (`core/slo.py`) | Exact, auditable | — (nothing for ML to improve) |
| Failure mechanism | Envoy response-flag lookup + **regex** on log messages (`core/attribution.py`, `logs.py`) | Exact when a flag or a known phrase exists | **Misses any wording the regex doesn't know** (real logs from other teams) |
| Cause ranking | Mechanism relevance score + change window (`analysis.py`) | Explainable, beats the recency trap | Can't read *intent* in a commit message ("hotfix" on p.24) |
| Similarity | Bag-of-words cosine (`scores.py`) | Simple, transparent | Zero when two texts mean the same thing with different words ("pool cut" vs "maxConnections lowered") |
| AI | LLM writes the narrative, chatbot, log interpretation (`adapters/reasoning/llm.py`) | Good explanations | Mostly **explains** instead of doing work; FAQ (p.34) warns that rule-only attribution with a chat box bolted on does not count. Needs a network and an API key. |
| Learning | Tabular bandit from human feedback (`learning.py`) | Safe, conservative | Learns only from demo decisions |

**Bottom line:** the rules are already 100% on the judged scenarios A–R. The remaining gaps are:
- **unseen real-world wording**;
- **meaning-level similarity**;
- **AI that does real work** (not only narration) and still works offline.

---

## 2. Options considered

| Option | Idea | Verdict | Why |
|---|---|---|---|
| A. Rules only (today) | Keep regex + lookups | ❌ not best | Exact on fixtures, blind on new wording; weak on the AI criterion (§7) |
| B. LLM only | Send everything to the LLM and let it decide | ❌ rejected | Violates the PDF: guardrails must be code (§20), no invented probabilities (§7), the model can't raise autonomy. Non-deterministic. Needs a network. |
| C. One big deep model end-to-end (logs → cause → action) | Train a network to output the cause and the action | ❌ rejected | Only 8 + 9 scenarios, so it would overfit and memorise IDs (p.29 forbids hard-coding; judges regenerate fixtures). It can't explain its decisions, and it is unsafe for actions. |
| D. Time-series deep model for everything | LSTM/Transformer anomaly detection on all metrics | ⚠ optional only | The burn-rate ladder is already the correct, standard detector; DL would duplicate it |
| **E. Hybrid: small ML proposers + rules verify + human decides** | ML fills the blind spots; every ML output is checked by code before use | ✅ **BEST** | See §3–§5 |

---

## 3. The best solution: hybrid architecture

```
                   ┌─────────────── untrusted input (logs, commits, spans) ───────────────┐
                   ▼                                                                       ▼
        ┌──────────────────────┐   ┌───────────────────────────┐   ┌───────────────────────────┐
        │ M1 Embedding model    │   │ M2 Log-mechanism          │   │ M3 Change-intent judge    │
        │ (MiniLM, local, ONNX) │   │ classifier (local)        │   │ (LLM, existing adapter)   │
        │ meaning-level cosine  │   │ unmatched lines → mech.   │   │ diff + message → intent   │
        └──────────┬───────────┘   └─────────────┬─────────────┘   └─────────────┬─────────────┘
                   │ proposals + model score (NOT a probability)                  │
                   ▼                               ▼                               ▼
        ┌─────────────────────────────────────────────────────────────────────────────────────┐
        │ RULE VERIFIER (code): known mechanism? cited lines exist? agrees with response flags? │
        │ change in window & on the mechanism's field? may only make decisions MORE careful    │
        └──────────────────────────────┬──────────────────────────────────────────────────────┘
                                       ▼
            accepted / rejected → history event → "AI at work" panel → decision trace
                                       ▼
                 SAFETY CHAIN (unchanged) → HUMAN approves / rejects / corrects
                                       ▼
                    human feedback → learning.py (existing) + new labelled examples for M2
```

### M1 — Semantic similarity (sentence embeddings)
- **Model:** `sentence-transformers/all-MiniLM-L6-v2`, exported to **ONNX** (about 90 MB, CPU, a few ms per text). Pre-trained; no training needed.
- **Replaces:** bag-of-words cosine in `scores.py`. The word-overlap score stays visible next to it for transparency.
- **Used for:**
  - failure signature ↔ candidate change;
  - "similar past incidents";
  - Log Analyzer signature grouping.
- **Fixes:** "pool cut 200→20" and "maxConnections lowered" now score as similar.
- **Guardrail:** a supporting signal only. The rules still choose the cause, and the fx-rates trap is still decided by topology.

### M2 — Log → failure-mechanism classifier (the main ML model)
- **Model:** M1 embeddings → a small **MLP classifier** (2 layers, 13 classes = 12 mechanisms + `none`). Trains in seconds on CPU. Optional upgrade: fine-tuned DistilBERT.
- **Runs only on lines that no rule matched**, plus "what else could it be" suggestions.
- **Output:** `{mechanism, cited_line_ids, model_score}`.
- **Verifier rules:**
  - the class is on the known list;
  - the cited lines exist;
  - if the line has an Envoy flag, the flag wins;
  - a mechanism needs ≥ N agreeing lines;
  - confidence is capped at "medium" unless a rule corroborates it.
- **Fixes:** real logs with unfamiliar wording ("backend refused: too many open sockets", "connection queue saturated").

### M3 — Change-intent judge (uses the existing LLM, no training)
- **Input:** config diff, commit message, author type, time since the change.
- **Output:** `{intent: deliberate_mitigation | routine | emergency | unclear, rationale}`.
- **Verifier rule:** may only **add** caution. `deliberate_mitigation` or `unclear` → approval required. It can never remove a guard or raise autonomy.
- **Fixes:** CFG-014 "hotfix: cap ledger upstream connections during freeze" (p.24). Today the word "hotfix" is ignored; with M3 it reads as a possible deliberate mitigation, so the platform asks before reverting.
- **Fallback:** keyword rules (`hotfix|mitigat|freeze|cap|temporar`) → `unclear`.

### Optional M4 — Error-onset detector (only if time allows)
A robust statistical change-point detector (CUSUM / median-MAD) on the 72-hour series. It only sharpens "onset time" for the change-onset correlation. Not deep learning, because it doesn't need to be.

---

## 4. Why this is the best (compared with what exists)

| Criterion | Rules only (today) | LLM only | Big DL model | **Hybrid (this design)** |
|---|---|---|---|---|
| Correct on judged scenarios A–R | ✅ 100% | ⚠ varies run to run | ❌ overfits | ✅ 100% (rules still decide) |
| Handles **new log wording** (real uploads) | ❌ misses | ✅ | ⚠ only if trained on it | ✅ M2 proposes, rules check |
| Meaning-level similarity | ❌ word overlap | ⚠ slow and costly | ✅ | ✅ M1, local, fast |
| Reads commit **intent** (p.24 "hotfix") | ❌ | ✅ but unchecked | ❌ | ✅ M3 + "only more careful" rule |
| Explainable (decision trace) | ✅ | ⚠ | ❌ | ✅ every proposal + verdict recorded |
| Safe: guardrails in code (§20) | ✅ | ❌ | ❌ | ✅ ML can only propose or add caution |
| No invented probabilities (§7) | ✅ | ⚠ | ⚠ | ✅ "model score", capped, labelled |
| Survives regenerated fixtures (p.29, p.45) | ✅ | ✅ | ❌ memorises IDs | ✅ features never include IDs/SHAs |
| Works **offline / no API key** | ✅ (no AI) | ❌ | ✅ | ✅ M1 + M2 local; M3 falls back to rules |
| Counts as "AI doing real work" (§7, FAQ p.34) | ❌ weak | ✅ but unsafe | ✅ but unsafe | ✅ AI in all four §7 places, safely |
| Learns from operators (R14) | ⚠ bandit only | ❌ | ⚠ retrain | ✅ corrections become new M2 training examples |
| Cost to run | free | per-call API cost | GPU / large image | free, CPU, about 150 MB |

**The one-line reason:** the hybrid keeps everything that is already right (exact rules, safety, explainability) and adds ML **only where rules are blind**, with every ML output checked by code. Nothing that works today gets worse; every known gap gets better.

### It covers the four AI places named in §7 (p.19)

| §7 place | Today | With the hybrid |
|---|---|---|
| 1. Read unstructured logs → mesh failure mode | regex | **M2** classifier + rule check |
| 2. Read the config diff and commit message → intent | ignored | **M3** intent judge + "only more careful" rule |
| 3. Correlate a trace to the right owner (fx-rates trap) | topology rules | **M1** similarity shown next to the topology verdict; rules decide |
| 4. Operator narrative with honest uncertainty | LLM narrative | unchanged + "AI at work" panel showing proposals and verdicts |

---

## 5. Data, training and honest evaluation

### Training data for M2
1. **Generated, labelled lines:** extend `backend/tools/make_sample_logs.py` to emit `(line, mechanism)` pairs. Use **many phrasings per mechanism** (templates × synonyms × formats: Envoy text, JSON, nginx, plain), with a fixed seed.
2. **Documentation-style phrasing:** short hand-written lines in the style of Envoy, Istio, Kubernetes and database client error messages (written by us, not copied logs).
3. **Operator corrections:** every "this is the cause" or "wrong mechanism" click in the UI becomes a labelled example (closes the R14 loop).

### Evaluation (must be reported, not hidden)
- **Split by template, not by line.** Test phrasings are never seen in training; otherwise accuracy is fake.
- **Metrics:**
  - macro-F1 per mechanism;
  - accuracy on **reworded** lines (the §13 "rephrasing the fault changes the analysis" check);
  - **agreement rate with the rules** on lines both can judge;
  - **rejection rate by the verifier**.
- **Regression gates:**
  - all existing checks stay green (`verify_r1`, `verify_part2` 24/24, `verify_logs` 19/19, `verify_scores`, `verify_learning`);
  - **no A–R verdict may change**.
- **Model card:** `docs/model-card-m2.md` covering the data, the split, the scores, known failure cases, and "not a probability".

### Known limits (we say them out loud)
- Training data is mostly generated, so real-world accuracy is unknown until real logs are labelled.
- M1 similarity can rate lookalike names as similar (fx-rates-service vs fx-rates-cache). That is exactly why it never decides.
- M3 depends on the LLM; when it is unavailable it falls back to keyword rules marked `unclear`.

---

## 6. Where it plugs into the code

| Piece | File (new / changed) |
|---|---|
| Port methods `embed()`, `classify_logs()`, `judge_change_intent()` | `backend/app/core/ports.py` (extend `ReasoningPort`) |
| M1 + M2 adapter (ONNX runtime) | `backend/app/adapters/reasoning/local_ml.py` (new) |
| M3 on the LLM adapter + keyword fallback | `backend/app/adapters/reasoning/llm.py`, `rules.py` |
| Verifier rules | `backend/app/ml_verify.py` (new; pure code, unit-tested) |
| Use in the incident chain | `backend/app/service.py` (after attribution, before the safety chain) |
| Use in uploaded logs | `backend/app/logs.py` (unmatched lines → M2) |
| Similarity upgrade | `backend/app/scores.py` (embedding cosine + keep word cosine) |
| Training script | `backend/scripts/train_log_classifier.py` (seeded; writes `models/m2.onnx` + metrics JSON) |
| Checks | `backend/scripts/verify_ml.py` + `tests/test_ml_verifier.py` |
| UI | "AI at work" panel (proposal → verdict), model score next to rule score in the decision trace |
| Config | `config/agent.yaml` → `ml: {enabled, min_agreeing_lines, max_confidence_without_rule: medium}` |
| Docker | `onnxruntime` + `tokenizers` (no PyTorch at runtime; about 150 MB extra) |

---

## 7. Build plan (about 6–7 hours)

| Step | Work | Time | Done when |
|---|---|---|---|
| 1 | M1 embeddings (ONNX) + embedding cosine in `scores.py` | 1 h | similar-meaning pairs score > 0.6; `verify_scores` green |
| 2 | Labelled generator + train M2 + model card | 2 h | macro-F1 on held-out phrasings reported |
| 3 | Verifier rules + wiring into `logs.py` and `service.py` | 1.5 h | no A–R verdict changes; unmatched real-style lines get proposals |
| 4 | M3 change-intent + "only more careful" rule | 1 h | CFG-014 shows "possible deliberate mitigation → approval required" |
| 5 | UI "AI at work" panel + decision-trace rows | 1 h | every proposal and verdict visible and in history |
| 6 | Docs (README AI table, limitation card) + VPS deploy | 0.5 h | live demo works with and without the API key |

---

## 8. Expected impact

| Area | Effect |
|---|---|
| Real usefulness | The Log Analyzer understands logs from teams that don't use our wording; similarity becomes meaningful |
| Safety | Unchanged: ML can only propose or add caution |
| Judged scenarios A–R | Unchanged results (regression-gated) |
| AI Integration score | AI does real work in all four §7 places, checked by code → **+3 to +4** (estimate) |
| Innovation score | Local, offline ML + LLM + rules, with a model card and honest evaluation → protects 5/5 |
| Offline demo | Works without network or API key (M1 + M2 local) |

> **Decision rule kept from day one:** *Rules decide, AI proposes and explains, humans approve.* The hybrid makes the AI more capable without giving it more authority.
