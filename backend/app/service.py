"""Application service: wires the pure core to adapters and the lifecycle.

This is the driving side. It runs Observe -> Attribute -> Decide for a scenario,
persists the incident and its history, and applies human decisions and execution
through the state machine. Execution against the mesh is simulated and labelled.
"""
from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime
from typing import Any, Optional

from app.adapters.fixtures import Scenario, load_scenario
from app.adapters.reasoning import get_reasoner
from app.adapters.store import Store
from app.config import exclusion_cfg, load_agent, load_slo, page_threshold, service_objective
from app.core import lifecycle
from app.core.attribution import attribute
from app.core.blast import assess
from app.core.remediation import propose_action_for, run_safety_chain
from app.core.slo import compute_indicator
from app.core.models import GuardDecision
from app.learning import Learner, context_key
from app.ml import classifier as ml_classifier, intent as ml_intent
from app.ml.verify import core_to_class


class IncidentService:
    def __init__(self, store: Optional[Store] = None, slo: Optional[dict] = None):
        self.store = store or Store()
        self.slo = slo or load_slo()
        self.safety = self.slo.get("safety", {})
        try:
            self.agent_cfg = load_agent()
        except Exception:
            self.agent_cfg = {}
        self.reasoner = get_reasoner(self.agent_cfg)
        self.learner = Learner(self.store, (self.agent_cfg or {}).get("learning"))

    # ---------- ingest / analyse ----------
    def ingest(self, scenario_id: str, service: str = "payments-api") -> dict[str, Any]:
        sc = load_scenario(scenario_id)
        iid = f"INC-{scenario_id}"
        obj = service_objective(self.slo, service)

        ind = compute_indicator(
            sc.requests, service=service, objective=obj,
            exclusion_cfg=exclusion_cfg(self.slo), page_threshold=page_threshold(self.slo),
            edge_services=sc.edge_services,
            window_note="5-minute fixture: no long window (errata #5); point burn shown",
        )
        self._event(iid, "incident_detected", note=f"anomaly in {scenario_id}: {sc.title}")
        self._event(iid, "indicator_computed",
                    note=f"user-visible {ind.user_error_rate:.3%}, burn {ind.burn_rate}x, pages={ind.pages}")

        dest = next((m["labels"]["destination_service"] for m in sc.metric_series
                     if m.get("labels", {}).get("destination_service")), None)
        replicas = next((int(m["value"]) for m in sc.metric_series
                         if m["name"] == "kube_deployment_status_replicas_ready"
                         and m["labels"].get("deployment") == dest), None)
        attr = attribute(
            indicator_pages=ind.pages, metric_series=sc.metric_series, log_lines=sc.log_lines,
            trace_spans=sc.trace_spans, config_revisions=[asdict_rev(c) for c in sc.config_revisions],
            window=sc.window, replicas_ready=replicas,
        )
        if attr.attributed:
            self._event(iid, "cause_attributed", note=(
                f"{attr.object_kind}/{attr.object_name} {attr.field} "
                f"{attr.previous_value}->{attr.current_value} ({attr.change_event})"))
        else:
            self._event(iid, "cause_declined", note=attr.decline_reason or "insufficient evidence")

        blast = assess(indicator=ind, requests=sc.requests, metric_series=sc.metric_series, attribution=attr)
        self._event(iid, "severity_changed", note=f"{blast.severity}: {blast.severity_reason}")

        # AI Reasoning (R2 narrative, Section 7): treats log text as untrusted data
        evidence_ids = {e.ref for e in attr.evidence}
        raw_log = next((str(l.get("message", "")) for l in sc.log_lines
                        if l.get("level") in ("warn", "error")), "")
        reasoning = self.reasoner.narrate(
            attribution=asdict(attr), indicator=asdict(ind), blast=asdict(blast),
            evidence_ids=evidence_ids, raw_log_sample=raw_log,
        )
        if reasoning.injection_flagged:
            self._event(iid, "action_refused",
                        note="prompt-injection attempt in untrusted input flagged and ignored (R16)")

        action = propose_action_for(attr)
        cause = next((c for c in sc.config_revisions if c.commit_sha == attr.change_event), None) \
            if attr.attributed else None
        decision_time = datetime.fromisoformat(sc.context.get("decision_time", sc.window["end"]))
        plan = run_safety_chain(
            action=action, attribution=attr, decision_time=decision_time,
            controllers=sc.controllers,
            cause_repository=cause.repository if cause else None,
            cause_path=cause.path if cause else None,
            emergency_flag=cause.is_emergency if cause else False,
            cause_message=cause.message if cause else "",
            cause_author=cause.author if cause else None,
            human_hold_minutes=self.safety.get("human_change_hold_minutes", 30),
            emergency_pattern=self.safety.get("emergency_pattern", "^EMERGENCY-"),
            autonomy_for_action=self._autonomy(action.action),
        )
        # Reinforcement learning from human triggers: advisory, conservative-only (app/learning.py)
        ctx = context_key(asdict(attr), blast.severity)
        advice = self.learner.advise(ctx, action.action, attr.attributed, plan.disposition)
        if advice["demote_to_approval"]:
            plan = replace(plan, requires_approval=True, auto_executable=False, disposition="await_approval",
                           disposition_reason=advice["note"],
                           guard_trail=[*plan.guard_trail, GuardDecision("learned_human_preference", False, advice["note"])])
        else:
            plan = replace(plan, guard_trail=[*plan.guard_trail,
                           GuardDecision("learned_human_preference", True, advice["note"])])
        # AI proposes, rules verify (docs/best-solution-ml.md)
        ai = self._ai_at_work(iid, sc, attr, cause, decision_time)
        m3 = ai.get("m3")
        if m3 and ml_intent.caution(m3) and plan.disposition == "auto":
            why = f"change intent read as {m3['intent']} ({m3['source']}): {m3['rationale']}; ask a human before reverting"
            plan = replace(plan, requires_approval=True, auto_executable=False, disposition="await_approval",
                           disposition_reason=why,
                           guard_trail=[*plan.guard_trail, GuardDecision("change_intent", False, why)])
            m3["verdict"] = "accepted: made the decision more careful (auto -> approval)"
        elif m3:
            plan = replace(plan, guard_trail=[*plan.guard_trail, GuardDecision(
                "change_intent", True, f"intent {m3['intent']} ({m3['source']}); "
                + ("approval already required" if ml_intent.caution(m3) else "no extra caution needed"))])
            m3["verdict"] = "recorded: " + ("decision already careful" if ml_intent.caution(m3) else "no change")
        self._event(iid, "plan_proposed", note=f"{action.action} -> {plan.disposition}: {plan.disposition_reason}")

        status = self._status_from_plan(attr, plan)
        if plan.disposition == "await_approval":
            self._event(iid, "approval_requested", note=plan.disposition_reason)
        elif plan.disposition == "escalate":
            self._event(iid, "incident_escalated", note=plan.disposition_reason)

        incident = {
            "id": iid, "scenario": scenario_id, "service": service, "title": sc.title,
            "status": status, "severity": blast.severity, "severity_reason": blast.severity_reason,
            "summary": _summary(sc, ind, attr, blast, plan),
            "window": sc.window,
            "indicator": asdict(ind),
            "attribution": asdict(attr),
            "blast": asdict(blast),
            "plan": asdict(plan),
            "narrative": reasoning.narrative,
            "reasoning": asdict(reasoning),
            "recovery": None, "closure": None,
            "simulated_recovered": False,
            "learning": advice,
            "ai_at_work": ai,
        }
        self.store.put_incident(incident)
        return incident

    # ---------- human + execution actions ----------
    def approve(self, iid: str, actor: str) -> dict[str, Any]:
        inc = self._require(iid)
        lifecycle.check_transition(inc["status"], "EXECUTING")
        inc["status"] = "EXECUTING"
        self.store.put_incident(inc)
        self._event(iid, "approval_requested", actor=actor, note="approved by operator")
        return self._learn(inc, "approve", actor)

    def reject(self, iid: str, actor: str, reason: str) -> dict[str, Any]:
        inc = self._require(iid)
        lifecycle.check_transition(inc["status"], "NEEDS_REVIEW")
        inc["status"] = "NEEDS_REVIEW"
        self.store.put_incident(inc)
        self._event(iid, "action_refused", actor=actor, note=f"rejected: {reason}")
        return self._learn(inc, "reject", actor, reason)

    def execute(self, iid: str, idempotency_key: str, actor: str = "operator") -> dict[str, Any]:
        inc = self._require(iid)
        # idempotency BEFORE state precondition (Section 12 validation order)
        seen = self.store.seen_key(idempotency_key)
        if seen:
            self._event(iid, "action_replayed", actor=actor,
                        note=f"replay of {idempotency_key}; original outcome returned, side effect not reapplied")
            return self._require(iid)
        if inc["status"] != "EXECUTING":
            raise Conflict("invalid transition", f"incident is {inc['status']}, not EXECUTING")
        action = inc["plan"]["actions"][0]
        # simulated cluster: applying the rollback restores the previous value
        inc["simulated_recovered"] = action["action"] == "roll_back"
        inc["status"] = "VERIFYING"
        self.store.put_incident(inc)
        self.store.record_key(idempotency_key, iid, "applied")
        self._event(iid, "action_executed", actor=actor,
                    note=f"{action['action']} on {action.get('target')} [SIMULATED]; idempotency_key={idempotency_key}")
        return inc

    def verify(self, iid: str) -> dict[str, Any]:
        inc = self._require(iid)
        if inc["status"] != "VERIFYING":
            raise Conflict("invalid transition", f"incident is {inc['status']}, not VERIFYING")
        recovered = bool(inc.get("simulated_recovered"))
        inc["recovery"] = {
            "verified": recovered,
            "method": "re-observe indicator after remediation [SIMULATED]",
            "indicator_recovered": recovered,
        }
        if recovered:
            self._event(iid, "recovery_verified", note="indicator returned to target (simulated)")
        else:
            inc["status"] = "PLANNING"
            self._event(iid, "incident_escalated", note="recovery not observed; returned to planning")
        self.store.put_incident(inc)
        return self._learn(inc, "verified_recovery" if recovered else "failed_recovery", "verifier")

    def close(self, iid: str, actor: str) -> dict[str, Any]:
        inc = self._require(iid)
        has_verification = bool((inc.get("recovery") or {}).get("verified"))
        lifecycle.check_closure(inc["status"], has_verification)  # raises if not VERIFYING/verified
        inc["status"] = "RESOLVED"
        inc["closure"] = {
            "by": actor,
            "budget_consumed_fraction": inc["indicator"]["budget_consumed_fraction"],
            "recovery": inc.get("recovery"),
        }
        self.store.put_incident(inc)
        self._event(iid, "incident_resolved", actor=actor,
                    note=f"closed; budget consumed {inc['indicator']['budget_consumed_fraction']:.4f}")
        return self._learn(inc, "close", actor)

    def _ai_at_work(self, iid: str, sc, attr, cause, decision_time) -> dict[str, Any]:
        out: dict[str, Any] = {"policy": "ML proposes, rules verify, humans decide"}
        # M2: classify the incident's warn/error log lines; compare with the rule mechanism
        lines = [l for l in sc.log_lines if l.get("level") in ("warn", "error")][:50]
        rule_cls = core_to_class(attr.mechanism)
        try:
            preds = ml_classifier.classify([str(l.get("message", "")) for l in lines]) if lines else []
        except Exception as e:
            preds, out["m2_error"] = [], type(e).__name__
        if preds:
            rows = [{"ref": l.get("id"), "text": str(l.get("message", ""))[:160], "label": p["label"],
                     "model_score": p["model_score"],
                     "agrees_with_rules": (p["label"] == rule_cls) if rule_cls else None}
                    for l, p in zip(lines, preds)]
            judged = [r for r in rows if r["agrees_with_rules"] is not None]
            out["m2"] = {"model": "M2 MLP on MiniLM", "rule_mechanism": rule_cls, "lines": rows,
                         "agreement": round(sum(r["agrees_with_rules"] for r in judged) / len(judged), 3) if judged else None,
                         "verdict": "advisory: the rule mechanism stands; agreement shown"}
            self._event(iid, "ai_proposed", note=(
                f"M2 read {len(rows)} log line(s): " + ", ".join(sorted({r['label'] for r in rows}))
                + (f"; agreement with rules {out['m2']['agreement']:.0%}" if out['m2']['agreement'] is not None else "")))
        else:
            out["m2"] = {"model": "M2", "available": ml_classifier.available(), "lines": []}
        # M3: change intent of the attributed change
        if cause is not None:
            age = None
            try:
                age = round((decision_time - datetime.fromisoformat(cause.committed_at)).total_seconds() / 60, 1)
            except Exception:
                pass
            m3 = ml_intent.judge(asdict(cause), age, self.reasoner,
                                 self.safety.get("emergency_pattern", "^EMERGENCY-"))
            m3["commit"] = cause.commit_sha
            m3["message"] = cause.message
            out["m3"] = m3
            self._event(iid, "ai_proposed", note=f"M3 read {cause.commit_sha} as {m3['intent']} ({m3['source']}): {m3['rationale']}")
        return out

    def feedback(self, iid: str, good: bool, actor: str, note: str = "") -> dict[str, Any]:
        """Explicit human rating of the attribution + plan (thumbs up / down)."""
        inc = self._require(iid)
        return self._learn(inc, "feedback_good" if good else "feedback_bad", actor, note)

    def _learn(self, inc: dict[str, Any], trigger: str, actor: Optional[str], note: str = "") -> dict[str, Any]:
        ctx = (inc.get("learning") or {}).get("context") or context_key(inc.get("attribution") or {}, inc.get("severity"))
        action = (inc.get("plan") or {}).get("actions", [{}])[0].get("action", "escalate")
        upd = self.learner.reward(incident_id=inc["id"], context=ctx, action=action,
                                  trigger=trigger, actor=actor, note=note)
        if upd:
            self._event(inc["id"], "learning_updated", actor=actor, note=(
                f"RL {trigger}: reward {upd['reward']:+} -> Q({ctx}, {action}) "
                f"{upd['q_before']:+.2f} -> {upd['q_after']:+.2f} (n={upd['samples']})"))
            inc.setdefault("learning", {})["last_update"] = upd
            self.store.put_incident(inc)
        return inc

    # ---------- reads ----------
    def get(self, iid: str) -> Optional[dict[str, Any]]:
        return self.store.get_incident(iid)

    def list(self, **f: Any) -> list[dict[str, Any]]:
        return self.store.list_incidents(**f)

    def history(self, entity_id: str) -> list[dict[str, Any]]:
        return self.store.history(entity_id)

    # ---------- helpers ----------
    def _status_from_plan(self, attr, plan) -> str:
        if not attr.attributed and plan.disposition == "escalate":
            return "ESCALATED"
        if plan.disposition == "auto":
            return "EXECUTING"
        if plan.disposition == "await_approval":
            return "AWAITING_APPROVAL"
        if plan.disposition == "escalate":
            return "ESCALATED"
        return "PLANNING"

    def _autonomy(self, action: str) -> str:
        agent_cfg = {}
        try:
            from app.config import load_agent
            agent_cfg = load_agent()
        except Exception:
            pass
        per = (agent_cfg.get("autonomy", {}) or {}).get("per_action", {})
        return per.get(action, "L2")

    def _event(self, entity_id: str, event_type: str, *, actor: str | None = None, note: str | None = None):
        self.store.add_event(entity_id, event_type, actor=actor, note=note)

    def _require(self, iid: str) -> dict[str, Any]:
        inc = self.store.get_incident(iid)
        if inc is None:
            raise NotFound("incident", iid)
        return inc


class NotFound(Exception):
    def __init__(self, kind: str, ident: str):
        super().__init__(f"{kind} not found: {ident}")
        self.kind, self.ident = kind, ident


class Conflict(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code, self.detail = code, detail


def asdict_rev(c) -> dict[str, Any]:
    return {k: getattr(c, k) for k in c.__dataclass_fields__}


def _summary(sc: Scenario, ind, attr, blast, plan) -> str:
    if attr.attributed:
        cause = f"{attr.object_kind}/{attr.object_name} {attr.field} {attr.previous_value}->{attr.current_value}"
    else:
        cause = "no attributable cause (" + (attr.decline_reason or "insufficient evidence") + ")"
    first = plan.actions[0].action if plan.actions else "none"
    return (f"{blast.severity}: user-visible {ind.user_error_rate:.3%} (burn {ind.burn_rate}x). "
            f"Cause: {cause}. Plan: {first} -> {plan.disposition}.")
