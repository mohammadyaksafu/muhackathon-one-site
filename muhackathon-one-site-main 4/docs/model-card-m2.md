# Model card — M2 log line → failure mechanism

| | |
|---|---|
| Purpose | Read error/warn log lines that **no rule matched** and propose a mesh/app failure mechanism |
| Architecture | MiniLM sentence embedding (384-d, M1) → MLP 128 ReLU → softmax over 13 classes (12 mechanisms + `none`) |
| Weights | `backend/models/m2/mlp.npz` (numpy; no scikit-learn or PyTorch at runtime), labels + metrics in `labels.json` |
| Training | `python -I backend/ml/train_log_classifier.py` (scikit-learn `MLPClassifier`, seed 7) |
| Data | `backend/ml/templates.py`: phrasings we wrote in the style of Envoy/Istio, Kubernetes, runtimes and DB/HTTP clients, rendered in 5 log formats with random services, IPs and numbers. **No real customer logs, no record IDs or commit SHAs.** |
| Output | `{label, model_score}`. `model_score` is a softmax output, **not a calibrated probability**, and is never shown as one |

## How it was evaluated (honest)
- **Template-level split:** 30% of the phrasings of every class are held out *as whole templates*, so the test wording is never seen in training. A line-level split would leak and inflate the score.
- **Challenge set:** 17 hand-written lines whose wording appears in no template.

| Metric | Value |
|---|---|
| Held-out macro-F1 (unseen phrasings) | **0.731** |
| Held-out accuracy | 0.725 |
| Challenge accuracy | 1.0 (17 lines) |
| Train / test lines | 1032 / 432 |

Per-class F1 on held-out phrasings:

| Class | F1 |
|---|---|
| `connection_pool_overflow` | 0.792 |
| `no_healthy_upstream` | 0.462 |
| `crash_loop` | 0.762 |
| `out_of_memory` | 1.0 |
| `db_pool_exhausted` | 0.839 |
| `upstream_timeout` | 0.667 |
| `retry_exhausted` | 0.716 |
| `upstream_connect_failure` | 0.667 |
| `tls_error` | 0.923 |
| `dns_error` | 0.286 |
| `local_rate_limited` | 0.923 |
| `no_route` | 1.0 |
| `none` | 0.472 |

The shipped weights are refit on all templates; the numbers above come from the held-out run, so they are not inflated by the refit.

## Known limits
- **73% macro-F1 on unseen phrasings is not good enough to decide anything alone.** That is why every proposal goes through the rule verifier (`backend/app/ml/verify.py`):
  - known mechanism;
  - model score ≥ 0.5;
  - an Envoy response flag always wins;
  - ≥ 3 agreeing lines;
  - ML alone is capped at **medium** confidence.
- Weak classes: `dns_error`, `no_healthy_upstream` and `none` (short, generic phrasings). Very short lines carry little meaning for any embedding model.
- The training data is written by us. Real-world accuracy is unknown until real logs are labelled. Operator corrections are the intended source of real labels.
- The challenge set is small (17 lines), so 100% there is encouraging, not proof.

## What it changed in practice
- `test-logs/novel-wording-db-saturation.jsonl`: rules find nothing; M2 reads 75 lines as `db_pool_exhausted` and the verifier accepts them at medium confidence.
- The **agreement check found a real rule bug**: the regex `ejected` matched inside "re**jected**", so "write rejected" was misread as host ejection. The regex is now `ejected`.
- On logs the rules already understand, the rule finding always stays primary (`verify_ml.py`).
