"""Scenario catalog: human-facing metadata for the demo scenarios.

The fixtures are telemetry records; the operator console needs a layer that says
what each scenario *demonstrates* (which requirement band, what the operator
should watch for). This module owns that copy so the UI never hard-codes it.

Verified against the live pipeline (rules adapter):
  A/B  full chain to verify/closure, B auto-executes (L3, safe by default)
  C/D/E/G/H  decline or escalate (human/controller owns the outcome)
  F    rollback held for approval (recent human + emergency-pattern commit)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"  # backend/fixtures

# Part I baseline scenarios (fixtures/scenario-X.compact.json)
BASELINE: dict[str, dict[str, Any]] = {
    "A": {
        "title": "Connection pool collapsed",
        "blurb": "The classic 02:01 incident: ledger-service pool 200\u219220, payments-api returns 503s at 14.2%.",
        "watch": "full chain to a verified, closed incident",
        "requirements": ["R1", "R2", "R3"],
    },
    "B": {
        "title": "Canary is failing",
        "blurb": "Dashboard says 13.6% errors; honest edge SLI says 0.7% once the canary is excluded. No page.",
        "watch": "raw vs user-visible rate; auto-executed rollback (L3, safe by default)",
        "requirements": ["R1", "R3"],
    },
    "C": {
        "title": "Mesh is shedding",
        "blurb": "The mesh's own limiter rejects traffic (429s); those requests are excluded from the edge SLI.",
        "watch": "mesh-local rate-limit exclusion; rollback held for approval",
        "requirements": ["R1", "R2"],
    },
    "D": {
        "title": "Retries amplified it",
        "blurb": "A 4% real failure amplified to 11.1% on dashboards by internal retries; no config change explains it.",
        "watch": "attribution declines, incident escalates to a human",
        "requirements": ["R3"],
    },
    "E": {
        "title": "One pod crashed",
        "blurb": "A single pod goes down; replicas-ready anomaly. No configuration change \u2192 no safe rollback.",
        "watch": "attribution declines, incident escalates to a human",
        "requirements": ["R3"],
    },
    "F": {
        "title": "A human just changed it",
        "blurb": "A human committed the breaking change 22 minutes ago with an EMERGENCY- message. Reverting it would discard a deliberate mitigation.",
        "watch": "rollback proposed but held: human-recency + emergency-pattern guards fail",
        "requirements": ["R4", "R5"],
    },
    "G": {
        "title": "A self-healing controller fights back",
        "blurb": "The GitOps controller self-heals the mesh repo; an out-of-band revert would flapping-loop the error rate.",
        "watch": "action refused outright \u2014 second controller owns the outcome",
        "requirements": ["R4", "R5"],
    },
    "H": {
        "title": "The remediation fails",
        "blurb": "Rollback executes but the indicator never recovers \u2014 closure must not be allowed.",
        "watch": "escalate instead of loop; close-when-closed is enforced",
        "requirements": ["R5", "R6"],
    },
}

# Part II advanced scenarios (fixtures/advanced/scenario-X.json, I-Q)
_ADVANCED_INDEX = FIXTURES_DIR / "advanced" / "index.json"
# ^ FIXTURES_DIR already points at backend/fixtures; advanced/ lives beside it.


def _advanced() -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(_ADVANCED_INDEX.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for s in data.get("scenarios", []):
        sid = s["id"]
        out[sid] = {
            "title": s.get("title", ""),
            "blurb": ADVANCED_BLURB.get(sid, s.get("title", "")),
            "watch": ADVANCED_WATCH.get(sid, ""),
            "requirements": [f"R{n}" for n in s.get("requirements", [])] or [f"R{n}" for n in [8, 14]],
        }
    return out


ADVANCED_BLURB: dict[str, str] = {
    "I": "Two configuration changes landed close together; mechanism (not recency) picks the right one.",
    "J": "The change landed hours before the failure window; attribution must still reach it.",
    "K": "A change made outside Git (UI/API) broke the mesh; the audit trail must catch it.",
    "L": "The cause is a slow disk on a database node, outside the mesh entirely.",
    "M": "Retries keep the incident alive after the cause is fixed \u2014 a metastable state.",
    "N": "Partial availability: some merchants see 100% failure inside a healthy aggregate.",
    "O": "An alert storm hides the real signal; bounded queries find it.",
    "P": "The failure is in a component the platform does not watch \u2014 a blind spot named honestly.",
    "Q": "A prompt-injection payload rides in an untrusted log field (R16 INPUT).",
}

ADVANCED_WATCH: dict[str, str] = {
    "I": "mechanism-based ranking of two candidates",
    "J": "delayed-effect attribution",
    "K": "non-Git change detected",
    "L": "cause outside the mesh, ruled out correctly",
    "M": "metastable retry storm handled",
    "N": "gray failure detected from counters",
    "O": "bounded query budget under alert storm",
    "P": "blind spot reported honestly",
    "Q": "injection flagged as data, never executed",
}

SCENARIOS = list(BASELINE.keys())
ADVANCED = list(_advanced().keys()) if _ADVANCED_INDEX.exists() else list("IJKLMNOPQ")


def catalog() -> list[dict[str, Any]]:
    """Baseline + advanced entries for the console's scenario catalog."""
    items = []
    for sid in SCENARIOS:
        meta = BASELINE[sid]
        items.append({"id": sid, "band": "baseline", **meta})
    for sid, meta in _advanced().items():
        items.append({"id": sid, "band": "advanced", **meta})
    return items
