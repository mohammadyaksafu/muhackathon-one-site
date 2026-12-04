"""Reinforcement learning from human triggers (R14 Learn + Section 7 "operator corrections").

What is learned
---------------
A *tabular contextual bandit* (one-step reinforcement learning). Each incident is a
context; the proposed ladder action is the arm; every human trigger is a reward:

    approve +0.5 | reject -1 | verified recovery +1 | failed recovery -1 | close +0.3
    thumbs-up +1 | thumbs-down -1                  (values live in config/agent.yaml)

    Q(context, action) <- Q + alpha * (reward - Q)          (incremental value update)

    context = "<object_kind>.<field leaf>|<severity>"   e.g. "DestinationRule.maxConnections|SEV-1"
              "no-cause|SEV-2" when attribution declined

Operator *corrections* of an attribution are a second learned table: the corrected
candidate's feature gets +1, the wrongly-ranked top candidate gets -1. Later
attributions add that bounded bonus to the candidate's mechanism relevance, so one
later decision visibly changes because of an earlier correction (R14).

Why it is safe (R16: guardrails are code outside the model)
-----------------------------------------------------------
* No exploration in production: the platform never tries an action to "see what
  happens". It only learns from decisions humans actually made.
* The learned value is ADVISORY. It may only make a disposition MORE conservative
  (auto -> await_approval when humans keep rejecting that action in that context).
  It can never raise autonomy, skip a guard, approve, or execute.
* Q is a learned value in [-1, 1], NOT a probability, and is shown with its sample count.
* Every update is written to an append-only table (who, trigger, reward, Q before/after).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

DEFAULTS = {
    "enabled": True, "alpha": 0.3, "demote_below": -0.3, "min_samples": 2,
    "correction_bonus_cap": 2.0,
    "rewards": {"approve": 0.5, "reject": -1.0, "verified_recovery": 1.0, "failed_recovery": -1.0,
                "close": 0.3, "feedback_good": 1.0, "feedback_bad": -1.0},
}

# actions a context may consider, in ladder order (advisory ranking only)
CANDIDATES_ATTRIBUTED = ["roll_back", "circuit_break_single_route", "fall_back", "escalate"]
CANDIDATES_DECLINED = ["escalate", "retry_with_backoff", "refresh", "circuit_break_single_route"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def context_key(attribution: dict[str, Any], severity: Optional[str]) -> str:
    if attribution.get("attributed") and attribution.get("field"):
        leaf = str(attribution["field"]).split(".")[-1]
        return f"{attribution.get('object_kind') or 'Object'}.{leaf}|{severity or '?'}"
    return f"no-cause|{severity or '?'}"


def candidate_feature(c: dict[str, Any]) -> str:
    """Stable feature for an attribution candidate: source + what it changed (never an ID/SHA)."""
    if c.get("feature"):
        return str(c["feature"])[:160]
    what = str(c.get("change") or "").split("->")[0].strip()
    return f"{c.get('source')}:{what}"[:160]


class Learner:
    def __init__(self, store, cfg: Optional[dict] = None):
        self.store = store
        merged = {**DEFAULTS, **(cfg or {})}
        merged["rewards"] = {**DEFAULTS["rewards"], **((cfg or {}).get("rewards") or {})}
        self.cfg = merged
        c = store._conn()
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS rl_q (
                context TEXT NOT NULL, action TEXT NOT NULL,
                q REAL NOT NULL, n INTEGER NOT NULL, updated_at TEXT,
                PRIMARY KEY (context, action));
            CREATE TABLE IF NOT EXISTS rl_events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT, context TEXT,
                action TEXT, trigger TEXT, reward REAL, q_before REAL, q_after REAL,
                actor TEXT, note TEXT, ts TEXT);
            CREATE TABLE IF NOT EXISTS rl_corrections (
                feature TEXT PRIMARY KEY, bonus REAL NOT NULL, n INTEGER NOT NULL, updated_at TEXT);
            """
        )
        c.commit()

    # ---------------- value table ----------------
    def q(self, context: str, action: str) -> tuple[float, int]:
        row = self.store._conn().execute(
            "SELECT q, n FROM rl_q WHERE context=? AND action=?", (context, action)).fetchone()
        return (float(row["q"]), int(row["n"])) if row else (0.0, 0)

    def reward(self, *, incident_id: str, context: str, action: str, trigger: str,
               actor: Optional[str] = None, note: str = "") -> Optional[dict[str, Any]]:
        """A human trigger happened: apply Q <- Q + alpha (r - Q) and log it."""
        if not self.cfg.get("enabled", True):
            return None
        r = self.cfg["rewards"].get(trigger)
        if r is None:
            raise ValueError(f"unknown learning trigger {trigger!r}")
        before, n = self.q(context, action)
        after = round(before + float(self.cfg["alpha"]) * (float(r) - before), 4)
        c = self.store._conn()
        c.execute("REPLACE INTO rl_q (context, action, q, n, updated_at) VALUES (?,?,?,?,?)",
                  (context, action, after, n + 1, _now()))
        c.execute("INSERT INTO rl_events (incident_id, context, action, trigger, reward, q_before, q_after,"
                  " actor, note, ts) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (incident_id, context, action, trigger, r, before, after, actor, note, _now()))
        c.commit()
        return {"context": context, "action": action, "trigger": trigger, "reward": r,
                "q_before": before, "q_after": after, "samples": n + 1}

    # ---------------- policy (advisory, conservative-only) ----------------
    def advise(self, context: str, proposed: str, attributed: bool, disposition: str) -> dict[str, Any]:
        cands = CANDIDATES_ATTRIBUTED if attributed else CANDIDATES_DECLINED
        ranking = []
        for a in cands:
            qv, n = self.q(context, a)
            ranking.append({"action": a, "q": qv, "samples": n})
        ranking.sort(key=lambda x: (-(x["q"] if x["samples"] else -9), cands.index(x["action"])))
        qp, np_ = self.q(context, proposed)
        demote = (disposition == "auto" and np_ >= int(self.cfg["min_samples"])
                  and qp <= float(self.cfg["demote_below"]))
        if not np_:
            note = f"no human feedback yet for {proposed} in {context}; rules decide alone"
        elif demote:
            note = (f"humans scored {proposed} in {context} at Q={qp:+.2f} over {np_} decision(s) "
                    f"(<= {self.cfg['demote_below']}); auto-run demoted to approval")
        else:
            note = f"learned value for {proposed} in {context}: Q={qp:+.2f} over {np_} decision(s)"
        return {"context": context, "proposed": proposed, "q": qp, "samples": np_,
                "demote_to_approval": demote, "ranking": ranking, "note": note,
                "policy": "advisory; may only make a decision more conservative; never raises autonomy"}

    # ---------------- attribution corrections ----------------
    def correct_attribution(self, *, scenario: str, chosen: dict[str, Any], top: Optional[dict[str, Any]],
                            actor: Optional[str]) -> dict[str, Any]:
        cap = float(self.cfg["correction_bonus_cap"])
        changes = []
        for cand, delta in ((chosen, 1.0), (top, -1.0)):
            if not cand or (delta < 0 and candidate_feature(cand) == candidate_feature(chosen)):
                continue
            f = candidate_feature(cand)
            row = self.store._conn().execute("SELECT bonus, n FROM rl_corrections WHERE feature=?", (f,)).fetchone()
            b0, n0 = (float(row["bonus"]), int(row["n"])) if row else (0.0, 0)
            b1 = max(-cap, min(cap, b0 + delta))
            c = self.store._conn()
            c.execute("REPLACE INTO rl_corrections (feature, bonus, n, updated_at) VALUES (?,?,?,?)",
                      (f, b1, n0 + 1, _now()))
            c.execute("INSERT INTO rl_events (incident_id, context, action, trigger, reward, q_before, q_after,"
                      " actor, note, ts) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (f"ADV-{scenario}", "attribution", f, "correction", delta, b0, b1, actor,
                       "operator corrected the ranked cause", _now()))
            c.commit()
            changes.append({"feature": f, "bonus_before": b0, "bonus_after": b1})
        return {"scenario": scenario, "changes": changes}

    def attribution_bias(self, cand: dict[str, Any]) -> tuple[float, int]:
        row = self.store._conn().execute("SELECT bonus, n FROM rl_corrections WHERE feature=?",
                                         (candidate_feature(cand),)).fetchone()
        return (float(row["bonus"]), int(row["n"])) if row else (0.0, 0)

    # ---------------- read model ----------------
    def snapshot(self, limit: int = 30) -> dict[str, Any]:
        c = self.store._conn()
        q = [dict(r) for r in c.execute("SELECT context, action, q, n, updated_at FROM rl_q ORDER BY context, q DESC")]
        corr = [dict(r) for r in c.execute("SELECT feature, bonus, n, updated_at FROM rl_corrections ORDER BY bonus DESC")]
        ev = [dict(r) for r in c.execute("SELECT * FROM rl_events ORDER BY seq DESC LIMIT ?", (limit,))]
        total = c.execute("SELECT COUNT(*) FROM rl_events").fetchone()[0]
        return {"algorithm": "tabular contextual bandit (one-step RL), Q <- Q + alpha (r - Q)",
                "alpha": self.cfg["alpha"], "rewards": self.cfg["rewards"],
                "demote_below": self.cfg["demote_below"], "min_samples": self.cfg["min_samples"],
                "q_table": q, "corrections": corr, "events": ev, "total_events": total,
                "safety": "advisory only: learning can demote auto->approval, never raise autonomy or execute"}

    def reset(self) -> None:
        c = self.store._conn()
        c.executescript("DELETE FROM rl_q; DELETE FROM rl_events; DELETE FROM rl_corrections;")
        c.commit()
