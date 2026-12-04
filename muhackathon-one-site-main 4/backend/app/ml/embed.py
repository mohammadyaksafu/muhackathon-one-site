"""M1 - sentence embeddings with all-MiniLM-L6-v2 (Apache-2.0), quantized ONNX, CPU only.

Mean pooling over token embeddings, then L2 normalisation, exactly as the
sentence-transformers reference. Loaded lazily; if the model or runtime is
missing, `available()` is False and callers fall back to word cosine.
"""
from __future__ import annotations

import threading
from functools import lru_cache
from pathlib import Path
from typing import Optional

MODEL_DIR = Path(__file__).resolve().parents[2] / "models" / "minilm"
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2 (quint8 ONNX)"
MAX_TOKENS = 128

_lock = threading.Lock()
_state: dict = {}


def _load() -> Optional[dict]:
    with _lock:
        if "ok" in _state:
            return _state if _state["ok"] else None
        try:
            import numpy as np  # noqa: F401
            import onnxruntime as ort
            from tokenizers import Tokenizer
            tok = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
            tok.enable_truncation(MAX_TOKENS)
            tok.enable_padding(pad_id=0, pad_token="[PAD]")
            so = ort.SessionOptions()
            so.intra_op_num_threads = 2
            sess = ort.InferenceSession(str(MODEL_DIR / "model_quint8_avx2.onnx"), so,
                                        providers=["CPUExecutionProvider"])
            _state.update(ok=True, tok=tok, sess=sess, inputs={i.name for i in sess.get_inputs()})
        except Exception as e:  # missing runtime/model -> fall back, never crash
            _state.update(ok=False, error=f"{type(e).__name__}: {e}")
            return None
        return _state


def available() -> bool:
    return _load() is not None


def status() -> dict:
    s = _load()
    return {"model": MODEL_NAME, "available": s is not None, "error": _state.get("error")}


def embed(texts: list[str], batch: int = 64):
    """Return an (n, 384) float32 array of unit vectors."""
    import numpy as np
    s = _load()
    if s is None:
        raise RuntimeError("embedding model unavailable")
    out = []
    for i in range(0, len(texts), batch):
        enc = s["tok"].encode_batch([str(t)[:2000] or " " for t in texts[i:i + batch]])
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in s["inputs"]:
            feed["token_type_ids"] = np.zeros_like(ids)
        tok_emb = s["sess"].run(None, feed)[0]
        m = mask[..., None].astype(np.float32)
        v = (tok_emb * m).sum(1) / np.clip(m.sum(1), 1e-9, None)
        v /= np.clip(np.linalg.norm(v, axis=1, keepdims=True), 1e-9, None)
        out.append(v.astype(np.float32))
    return np.vstack(out) if out else np.zeros((0, 384), dtype=np.float32)


@lru_cache(maxsize=4096)
def _one(text: str):
    return embed([text])[0]


def semantic_cosine(a: str, b: str) -> Optional[float]:
    """Cosine of meaning in [-1, 1]; None when the model is unavailable."""
    if not available() or not a or not b:
        return None
    import numpy as np
    return round(float(np.dot(_one(a[:2000]), _one(b[:2000]))), 3)
