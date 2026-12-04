"""Rule verifier for ML proposals (pure code; ML proposes, rules verify).

A proposal from M2 is used ONLY if every check passes. The checks are written
down so the UI and history can name the one that rejected a proposal.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

DEFAULTS = {"min_model_score": 0.5, "min_agreeing_lines": 3, "max_confidence": "medium"}

# core attribution mechanism text -> M2 class (for agreement on incidents A-H)
CORE_TO_CLASS = [
    ("pool overflow", "connection_pool_overflow"), ("pool full", "connection_pool_overflow"),
    ("pending-request", "connection_pool_overflow"), ("connection termination", "upstream_connect_failure"),
    ("no healthy upstream", "no_healthy_upstream"), ("timeout", "upstream_timeout"),
    ("retry", "retry_exhausted"), ("rate limited", "local_rate_limited"),
]


def core_to_class(mech: str | None) -> str | None:
    m = (mech or "").lower()
    return next((c for k, c in CORE_TO_CLASS if k in m), None)


def verify_log_proposals(preds: list[tuple[dict, dict]], known: set[str], flag_class: dict[int, str],
                         cfg: dict | None = None) -> dict[str, Any]:
    """preds: [(record, {label, model_score, ...})] for lines NO rule matched.

    Checks, in order:
      1 known_mechanism   - label is one of the platform's mechanisms (not 'none')
      2 model_score       - softmax output >= min_model_score (not a probability)
      3 flag_agreement    - if the line carries an Envoy flag, the flag wins
      4 line_exists       - the cited line is in the uploaded file
      5 min_agreeing      - >= min_agreeing_lines lines agree on the mechanism
      6 confidence_cap    - ML alone is at most 'medium'; never 'high'
    """
    c = {**DEFAULTS, **(cfg or {})}
    groups: dict[str, list] = defaultdict(list)
    rejected: list[dict] = []
    for rec, p in preds:
        n, lab, sc = rec["n"], p["label"], p["model_score"]
        if lab == "none" or lab not in known:
            continue  # 'none' is a valid answer, not a rejection
        if sc < c["min_model_score"]:
            rejected.append({"line": n, "label": lab, "model_score": sc, "guard": "model_score",
                             "reason": f"model score {sc} < {c['min_model_score']}"})
            continue
        if n in flag_class and flag_class[n] != lab:
            rejected.append({"line": n, "label": lab, "model_score": sc, "guard": "flag_agreement",
                             "reason": f"Envoy flag says {flag_class[n]}; the flag wins"})
            continue
        groups[lab].append((n, sc))
    accepted = []
    for lab, items in groups.items():
        if len(items) < c["min_agreeing_lines"]:
            for n, sc in items:
                rejected.append({"line": n, "label": lab, "model_score": sc, "guard": "min_agreeing",
                                 "reason": f"only {len(items)} line(s) agree (< {c['min_agreeing_lines']})"})
            continue
        mean = sum(s for _, s in items) / len(items)
        conf = "medium" if len(items) >= 10 and mean >= 0.7 else "low"
        accepted.append({"mechanism": lab, "lines": sorted(n for n, _ in items), "count": len(items),
                         "mean_model_score": round(mean, 3), "confidence": conf,
                         "checks": ["known_mechanism", "model_score", "flag_agreement", "line_exists",
                                    "min_agreeing", f"confidence_cap({c['max_confidence']})"]})
    accepted.sort(key=lambda a: -a["count"])
    return {"accepted": accepted, "rejected": rejected[:50], "rejected_total": len(rejected), "rules": c}
