"""M2 - log line -> failure-mechanism classifier.

A small MLP (one hidden ReLU layer) on M1 sentence embeddings, trained by
backend/ml/train_log_classifier.py and shipped as plain numpy weights
(models/m2/mlp.npz) so the runtime needs no scikit-learn or PyTorch.

`model_score` is the MLP's softmax output. It is NOT a calibrated probability
and is never shown as one; the rule verifier decides whether a proposal is used.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Optional

from app.ml import embed

M2_DIR = Path(__file__).resolve().parents[2] / "models" / "m2"
_lock = threading.Lock()
_m: dict = {}


def _load() -> Optional[dict]:
    with _lock:
        if "ok" in _m:
            return _m if _m["ok"] else None
        try:
            import numpy as np
            w = np.load(M2_DIR / "mlp.npz")
            meta = json.loads((M2_DIR / "labels.json").read_text(encoding="utf-8"))
            _m.update(ok=True, W1=w["W1"], b1=w["b1"], W2=w["W2"], b2=w["b2"], labels=meta["labels"], meta=meta)
        except Exception as e:
            _m.update(ok=False, error=f"{type(e).__name__}: {e}")
            return None
        return _m


def available() -> bool:
    return embed.available() and _load() is not None


def status() -> dict[str, Any]:
    m = _load()
    out = {"model": "M2 MLP on MiniLM embeddings", "available": available(), "error": _m.get("error")}
    if m:
        out.update(labels=m["labels"], trained=m["meta"].get("trained"), metrics=m["meta"].get("metrics"))
    return out


def classify(texts: list[str]) -> list[dict[str, Any]]:
    """[{label, model_score, runner_up}] per text (empty list if unavailable)."""
    import numpy as np
    m = _load()
    if not texts or m is None or not embed.available():
        return []
    X = embed.embed(texts)
    h = np.maximum(0, X @ m["W1"] + m["b1"])
    z = h @ m["W2"] + m["b2"]
    z -= z.max(1, keepdims=True)
    p = np.exp(z); p /= p.sum(1, keepdims=True)
    out = []
    for row in p:
        o = np.argsort(-row)
        out.append({"label": m["labels"][o[0]], "model_score": round(float(row[o[0]]), 3),
                    "runner_up": m["labels"][o[1]], "runner_up_score": round(float(row[o[1]]), 3)})
    return out
