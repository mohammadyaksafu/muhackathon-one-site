"""Local machine-learning models (docs/best-solution-ml.md).

M1  embed.py       sentence embeddings (all-MiniLM-L6-v2, quantized ONNX) -> semantic cosine
M2  classifier.py  log line -> failure-mechanism classifier (MLP on M1 embeddings)
    verify.py      rule verifier: every ML proposal is checked by code before use
M3  intent.py      change-intent judge (LLM when available, keyword rules otherwise)

ML proposes, rules verify, humans decide. Nothing here can approve, execute,
raise autonomy or remove a guard.
"""
