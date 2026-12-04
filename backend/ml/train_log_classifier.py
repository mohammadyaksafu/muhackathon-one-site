"""Train M2 (log line -> failure mechanism) and write the shipped weights + metrics.

    python -I backend/ml/train_log_classifier.py

1. Build the dataset with a TEMPLATE-LEVEL split (make_dataset.py, seed 7).
2. Embed every line with M1 (MiniLM ONNX, the same model used at runtime).
3. Fit an MLP (128 ReLU units) and report on held-out templates + hand-written
   challenge lines whose wording is in no template.
4. Refit on all templates (train + test) for the shipped model; the reported
   metrics are from step 3, so they are not inflated by the refit.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

import numpy as np  # noqa: E402
from sklearn.metrics import classification_report, f1_score  # noqa: E402
from sklearn.neural_network import MLPClassifier  # noqa: E402

from app.ml import embed  # noqa: E402
from make_dataset import build  # noqa: E402
from templates import CHALLENGE, T  # noqa: E402

SEED = 7
OUT = ROOT / "models" / "m2"


def fit(X, y):
    clf = MLPClassifier(hidden_layer_sizes=(128,), activation="relu", alpha=1e-3, max_iter=600,
                        random_state=SEED, early_stopping=False)
    clf.fit(X, y)
    return clf


def main():
    labels = list(T.keys())
    train, test = build(seed=SEED)
    Xtr = embed.embed([d["text"] for d in train]); ytr = [d["label"] for d in train]
    Xte = embed.embed([d["text"] for d in test]); yte = [d["label"] for d in test]
    Xch = embed.embed([t for t, _ in CHALLENGE]); ych = [l for _, l in CHALLENGE]

    clf = fit(Xtr, ytr)
    pte, pch = clf.predict(Xte), clf.predict(Xch)
    rep = classification_report(yte, pte, labels=labels, output_dict=True, zero_division=0)
    metrics = {
        "split": "template-level (30% of templates per class held out, never seen in training)",
        "train_lines": len(train), "test_lines": len(test), "classes": len(labels),
        "heldout_macro_f1": round(f1_score(yte, pte, labels=labels, average="macro", zero_division=0), 3),
        "heldout_accuracy": round(float(np.mean(np.array(pte) == np.array(yte))), 3),
        "challenge_accuracy": round(float(np.mean(np.array(pch) == np.array(ych))), 3),
        "challenge_lines": len(CHALLENGE),
        "per_class_f1_heldout": {k: round(rep[k]["f1-score"], 3) for k in labels},
        "challenge_errors": [{"text": t, "expected": l, "got": g} for (t, l), g in zip(CHALLENGE, pch) if l != g],
    }
    print(json.dumps({k: v for k, v in metrics.items() if k != "per_class_f1_heldout"}, indent=1))
    print(classification_report(yte, pte, labels=labels, zero_division=0))

    final = fit(np.vstack([Xtr, Xte]), ytr + yte)
    order = [list(final.classes_).index(l) for l in labels]
    W2 = final.coefs_[1][:, order]; b2 = final.intercepts_[1][order]
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez(OUT / "mlp.npz", W1=final.coefs_[0].astype(np.float32), b1=final.intercepts_[0].astype(np.float32),
             W2=W2.astype(np.float32), b2=b2.astype(np.float32))
    meta = {"labels": labels, "embedding": embed.MODEL_NAME, "architecture": "384 -> 128 ReLU -> softmax",
            "seed": SEED, "trained": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "shipped_model": "refit on all templates; metrics below are from the held-out run",
            "metrics": metrics}
    (OUT / "labels.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
