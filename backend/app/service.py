"""Application service: wires the pure core to adapters and the lifecycle.

This is the driving side. It runs Observe -> Attribute -> Decide for a scenario,
persists the incident and its history, and applies human decisions and execution
through the state machine. Execution against the mesh is simulated and labelled.
"""
from __future__ import annotations

import os
import sqlite3
import time
from dataclasses import asdict, replace
from datetime import datetime, timezone
from typing import Any, Optional

from app.adapters.fixtures import Scenario, load_scenario
from app.adapters.registry import AdapterRegistry
from app.adapters.store import Store
from app import telemetry
from app.config import exclusion_cfg, load_agent, load_slo, page_threshold, service_objective
from app.core import lifecycle
from app.core.attribution import attribute
from app.core.blast import assess
from app.core.remediation import LADDER, propose_action_for, run_safety_chain
from app.core.slo import compute_indicator
from app.core.models import GuardDecision, ProposedAction
from app.learning import Learner, context_key
from app.ml import classifier as ml_classifier, intent as ml_intent
from app.ml.verify import core_to_class


class IncidentService:
    def __init__(self, store: Optional[Store] = None, slo: Optional[dict] = None,
                 worker_mode: Optional[str] = None):
        self.store = store or Store()
        self._slo_pinned = slo          # tests may pin a config; otherwise it is re-read live (R1)
        self.safety = self.slo.get("safety", {})
        try:
            self.agent_cfg = load_agent()
        except Exception:
            self.agent_cfg = {}
        # Swap-live ports: the selection lives in the shared store (app/adapters/registry.py)
        self.adapters = AdapterRegistry(self.store, self.agent_cfg)
        self._reasoner_override = None
        self.learner = Learner(self.store, (self.agent_cfg or {}).get("learning"))
        # R17: 'inline' applies the outbox row in the request (dev, scripts);
        # 'external' leaves it to the separate worker process (python -m app.worker)
        self.worker_mode = worker_mode or os.environ.get("CHA_WORKER", "inline")
        self.worker_cfg = {"poll_seconds": 0.5, "lease_seconds": 20, "stall_seconds": 15,
                           "queue_age_alert_seconds": 30, "max_attempts": 3, "request_wait_seconds": 6,
                           **((self.agent_cfg or {}).get("worker") or {})}

    # ---------- R1: configuration, not constants (live, no restart, no re-ingest) ----------
    @property
    def slo(self) -> dict[str, Any]:
        """config/slo.yaml re-read on every use, plus the operator's live override (shared store),
        so a changed objective takes effect on every API instance without a restart."""
        import copy
        base = copy.deepcopy(self._slo_pinned) if self._slo_pinned is not None else load_slo()
        ov = self.store.get_kv("slo_override") or {}
        for svc_name, o in (ov.get("services") or {}).items():
            base.setdefault("services", {}).setdefault(svc_name, {}).update(o)
        return base

    def slo_override(self) -> dict[str, Any]:
        return self.store.get_kv("slo_override") or {}

    def set_objective(self, objective: float, actor: str, service: str = "payments-api") -> dict[str, Any]:
        if not (0.5 <= objective < 1.0):
            raise Conflict("invalid objective", "objective must be a fraction between 0.5 and 1.0, e.g. 0.99")
        before = service_objective(self.slo, service)
        ov = self.slo_override()
        ov.setdefault("services", {}).setdefault(service, {})["objective"] = objective
        ov["by"], ov["at"] = actor, _now()
        self.store.set_kv("slo_override", ov)
        self._event("platform", "slo_changed", actor=actor, note=f"{service} objective {before} -> {objective} (live, no restart)")
        return {"service": service, "before": before, "after": objective, "recomputed": self.recompute_all(actor)}

    def clear_objective(self, actor: str) -> dict[str, Any]:
        self.store.set_kv("slo_override", {})
        self._event("platform", "slo_changed", actor=actor, note="objective override cleared; config/slo.yaml applies")
        return {"cleared": True, "recomputed": self.recompute_all(actor)}

    def indicator_for(self, inc: dict[str, Any], objective: Optional[float] = None) -> dict[str, Any]:
        """Recompute an incident's indicator, budget, burn and ladder decisions from the SAME stored
        request data (the scenario fixture it was ingested from) under the current config."""
        slo = self.slo
        sc = load_scenario(inc["scenario"])
        obj = float(objective) if objective is not None else service_objective(slo, inc.get("service", "payments-api"))
        ind = asdict(compute_indicator(
            sc.requests, service=inc.get("service", "payments-api"), objective=obj,
            exclusion_cfg=exclusion_cfg(slo), page_threshold=page_threshold(slo), edge_services=sc.edge_services,
            window_note="5-minute fixture: no long window (errata #5); point burn shown"))
        ind["tiers"] = [{"tier": t.get("tier"), "long": t.get("long"), "short": t.get("short"),
                         "factor": t.get("factor"), "fires": ind["burn_rate"] >= float(t.get("factor", 0))}
                        for t in slo.get("burn_rate_ladder", [])]
        return ind

    def recompute_all(self, actor: str) -> list[dict[str, Any]]:
        out = []
        for row in self.store.list_incidents():
            inc = self._require(row["id"])
            before = inc.get("indicator") or {}
            ind = self.indicator_for(inc)
            inc["indicator"] = ind
            self.store.put_incident(inc)
            self._event(inc["id"], "indicator_computed", actor=actor, note=(
                f"recomputed from stored data at objective {ind['objective']}: burn {before.get('burn_rate')}x -> "
                f"{ind['burn_rate']}x, pages {before.get('pages')} -> {ind['pages']}"))
            out.append({"id": inc["id"], "objective": ind["objective"], "burn_before": before.get("burn_rate"),
                        "burn_after": ind["burn_rate"], "pages_before": before.get("pages"), "pages_after": ind["pages"],
                        "tiers_firing": [t["tier"] for t in ind["tiers"] if t["fires"]]})
        return out

    @property
    def reasoner(self):
        return self._reasoner_override or self.adapters.reasoner()

    @reasoner.setter
    def reasoner(self, value) -> None:  # tests pin an adapter
        self._reasoner_override = value

    # ---------- ingest / analyse ----------
    def ingest(self, scenario_id: str, service: str = "payments-api", iid: Optional[str] = None,
               new_run: bool = False) -> dict[str, Any]:
        """Run the full pipeline on a scenario and record it as an incident.

        By default the id is the stable "INC-{scenario}" (documented, linkable, used by the agent
        and the judges' walk-through); a re-ingest replaces that row. `new_run=True` records the
        replay as its own incident "INC-{scenario}-{MMDDHHMM}-{4hex}", so the board grows with
        every replay. An explicit `iid` pins the id.
        """
        if iid is None:
            iid = f"INC-{scenario_id}-{_short_run_id()}" if new_run else f"INC-{scenario_id}"
        with telemetry.span("pipeline.ingest", kind="pipeline", scenario=scenario_id):
            return self._ingest(scenario_id, service, iid)

    def _ingest(self, scenario_id: str, service: str, iid: str) -> dict[str, Any]:
        with telemetry.span("collect.load_fixture", scenario=scenario_id):
            sc = load_scenario(scenario_id)
        obj = service_objective(self.slo, service)

        with telemetry.span("observe.indicator"):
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
        with telemetry.span("attribute.rules") as _sp:
            attr = attribute(
                indicator_pages=ind.pages, metric_series=sc.metric_series, log_lines=sc.log_lines,
                trace_spans=sc.trace_spans, config_revisions=[asdict_rev(c) for c in sc.config_revisions],
                window=sc.window, replicas_ready=replicas,
            )
            _sp["attrs"]["attributed"] = attr.attributed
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
        with telemetry.span("reason.narrate", adapter=getattr(self.reasoner, "name", "?")):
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
        with telemetry.span("decide.safety_chain"):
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
        with telemetry.span("ai.at_work"):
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
            self._event(iid, "approval_requested", note=plan.disposition_reason
                        + f" (times out in {self._approval_timeout()} min -> escalate; never auto-approves)")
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
            "cause": ({"commit_sha": cause.commit_sha, "repository": cause.repository, "path": cause.path,
                       "message": cause.message, "author": cause.author} if cause else None),
            "outbox": None, "remediation": None,
            "approval": self._approval_window() if status == "AWAITING_APPROVAL" else None,
            "failed_recoveries": 0, "escalations": [], "reopens": [], "owner": None,
        }
        prev = self.store.get_incident(iid)
        if prev and prev.get("injected_fault"):
            incident["injected_fault"] = prev["injected_fault"]   # an injected fault survives a re-ingest
        self.store.put_incident(incident)
        return incident

    # ---------- human + execution actions ----------
    def approve(self, iid: str, actor: str) -> dict[str, Any]:
        self.sweep_approvals()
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
        """R17 Transactional Outbox: the request only records the intent (incident
        doc + outbox row + history, one transaction). The worker applies it through
        the Remediation port. A replayed key never re-applies the side effect."""
        inc = self._require(iid)
        # idempotency BEFORE state precondition (Section 12 validation order)
        if self.store.seen_key(idempotency_key) or self.store.outbox_by_key(idempotency_key):
            self._event(iid, "action_replayed", actor=actor,
                        note=f"replay of {idempotency_key}; original outcome returned, side effect not reapplied")
            return self._require(iid)
        if inc["status"] != "EXECUTING":
            raise Conflict("invalid transition", f"incident is {inc['status']}, not EXECUTING")
        self._fail_closed(iid, actor)
        if (inc.get("outbox") or {}).get("status") in ("pending", "running"):
            raise Conflict("already queued", f"{inc['outbox']['key']} is already {inc['outbox']['status']} in the outbox")
        action = inc["plan"]["actions"][0]
        inc["outbox"] = {"key": idempotency_key, "kind": "apply", "status": "pending", "action": action["action"],
                         "queued_at": _now(), "queued_by": actor}
        edited = (inc["plan"].get("edited") or {})
        try:
            row = self.store.enqueue_action(
                inc, action=action["action"], idempotency_key=idempotency_key,
                payload={"kind": "apply", "action": action, "actor": actor},
                event=("action_queued", actor,
                       f"{action['action']} on {action.get('target')} queued in the outbox (key {idempotency_key})"
                       + (f"; operator-edited plan (was {edited.get('from')})" if edited else "")))
        except sqlite3.IntegrityError:  # the same key raced in through the other API instance
            self._event(iid, "action_replayed", actor=actor, note=f"replay of {idempotency_key} (concurrent); applied once")
            return self._require(iid)
        inc["outbox"]["id"] = row["id"]
        self._dispatch()
        return self._wait(iid, idempotency_key)

    def compensate(self, iid: str, actor: str) -> dict[str, Any]:
        """Saga compensation of the applied remediation (e.g. revert the revert)."""
        inc = self._require(iid)
        rem = inc.get("remediation") or {}
        if not rem.get("applied"):
            raise Conflict("nothing to compensate", "no applied remediation is recorded on this incident")
        if rem.get("compensation"):
            raise Conflict("already compensated", rem["compensation"].get("detail", ""))
        if inc["status"] not in ("VERIFYING", "PLANNING", "ESCALATED"):
            raise Conflict("invalid transition", f"incident is {inc['status']}; compensate before closing")
        key = f"comp-{iid}-{rem.get('merge_sha') or rem.get('idempotency_key') or 'sim'}"[:120]
        if self.store.outbox_by_key(key):
            return self._require(iid)
        inc["outbox"] = {"key": key, "kind": "compensate", "status": "pending", "action": "compensate",
                         "queued_at": _now(), "queued_by": actor}
        self.store.enqueue_action(inc, action="compensate", idempotency_key=key,
                                  payload={"kind": "compensate", "actor": actor},
                                  event=("compensation_queued", actor, f"saga compensation queued (key {key})"))
        self._dispatch()
        return self._wait(iid, key)

    def _dispatch(self) -> None:
        if self.worker_mode == "inline":
            from app.worker import Worker
            Worker(self, worker_id=f"inline:{telemetry.SERVICE}").run_once()

    def _wait(self, iid: str, key: str) -> dict[str, Any]:
        """Give the worker a moment so the console usually sees the result; if it is
        not done (worker stopped), return the queued incident (the API answers 202)."""
        deadline = time.time() + (0 if self.worker_mode == "inline" else float(self.worker_cfg["request_wait_seconds"]))
        while True:
            row = self.store.outbox_by_key(key)
            if not row or row["status"] in ("done", "failed") or time.time() >= deadline:
                return self._require(iid)
            time.sleep(0.2)

    def apply_outbox(self, row: dict[str, Any], worker_id: str) -> None:
        """Called by the worker for a claimed outbox row. Idempotent."""
        iid, key = row["incident_id"], row["idempotency_key"]
        payload = row.get("payload") or {}
        with telemetry.span("worker.apply", kind="worker", incident=iid, key=key, kind_=payload.get("kind")):
            inc = self._require(iid)
            if payload.get("kind") == "compensate":
                return self._apply_compensation(row, inc, worker_id)
            if self.store.seen_key(key):
                self.store.outbox_finish(row["id"], "done", {"replayed": True})
                return
            if inc["status"] != "EXECUTING":
                self.store.outbox_finish(row["id"], "failed", {"error": f"incident is {inc['status']}, not EXECUTING"})
                self._set_outbox(inc, "failed")
                self._event(iid, "action_refused", actor=worker_id, note=f"outbox {key}: state changed to {inc['status']}; not applied")
                return
            action = payload.get("action") or inc["plan"]["actions"][0]
            if inc.get("lab"):   # live lab incident: the fix is a real PR on the lab's config repo
                from app.adapters.remediation import get_remediator
                remediator = get_remediator("github_lab")
            else:
                remediator = self.adapters.remediator()
            fault = inc.get("injected_fault")
            try:
                with telemetry.span("remediate.apply", kind="tool", adapter=remediator.name, action=action.get("action")):
                    if fault == "remediation_error":
                        raise RuntimeError("INJECTED FAULT: the remediation call failed (R6 failure drill)")
                    res = remediator.apply(incident=inc, action=action, idempotency_key=key, cause=inc.get("cause"))
                    if fault == "no_recovery":
                        res = {**res, "recovered": False,
                               "detail": f"{res.get('detail', '')} [INJECTED FAULT: the indicator will not recover]".strip()}
            except Exception as e:
                telemetry.inc("cha_remediation_failures_total", adapter=remediator.name)
                if row["attempts"] >= int(self.worker_cfg["max_attempts"]):
                    self.store.outbox_finish(row["id"], "failed", {"error": str(e)[:300]})
                    inc = self._require(iid)
                    inc["status"] = "ESCALATED"
                    self._set_outbox(inc, "failed")
                    self._event(iid, "incident_escalated", actor=worker_id,
                                note=f"{remediator.name} failed {row['attempts']}x: {str(e)[:160]}; human owns it now")
                else:
                    self.store.outbox_finish(row["id"], "pending", {"error": str(e)[:300], "retry": True})
                    self._event(iid, "action_retry", actor=worker_id, note=f"attempt {row['attempts']} failed: {str(e)[:160]}")
                return
            res["idempotency_key"] = key
            inc = self._require(iid)
            inc["remediation"] = res
            inc["simulated_recovered"] = bool(res.get("recovered"))
            if action.get("action") == "roll_back" and not res.get("applied"):
                inc["status"] = "ESCALATED"
            else:
                inc["status"] = "VERIFYING"
            inc["outbox"] = {**(inc.get("outbox") or {}), "status": "done", "done_at": _now(), "worker": worker_id}
            self.store.put_incident(inc)
            self.store.record_key(key, iid, "applied")
            self.store.outbox_finish(row["id"], "done", {k: res.get(k) for k in ("adapter", "applied", "recovered", "merge_sha", "detail")})
            telemetry.inc("cha_actions_applied_total", adapter=remediator.name)
            sha = f" merge {res['merge_sha'][:12]}" if res.get("merge_sha") else ""
            self._event(iid, "action_executed", actor=payload.get("actor") or worker_id,
                        note=f"{action['action']} on {action.get('target')} via {remediator.name}{sha} "
                             f"(worker {worker_id}, attempt {row['attempts']}): {res.get('detail', '')}; idempotency_key={key}")
            if inc["status"] == "ESCALATED":
                self._event(iid, "incident_escalated", actor=worker_id, note=res.get("detail", "remediation not applied"))

    def _apply_compensation(self, row: dict[str, Any], inc: dict[str, Any], worker_id: str) -> None:
        rem = inc.get("remediation") or {}
        from app.adapters.remediation import get_remediator
        remediator = get_remediator(rem.get("adapter", "simulated"))  # compensate with the adapter that applied it
        with telemetry.span("remediate.compensate", kind="tool", adapter=remediator.name):
            res = remediator.compensate(incident=inc, remediation=rem)
        inc["remediation"] = {**rem, "compensation": res}
        inc["simulated_recovered"] = False
        inc["recovery"] = None
        if inc["status"] == "VERIFYING":
            inc["status"] = "PLANNING"
        inc["outbox"] = {**(inc.get("outbox") or {}), "status": "done", "done_at": _now(), "worker": worker_id}
        self.store.put_incident(inc)
        self.store.outbox_finish(row["id"], "done", res)
        self._event(inc["id"], "action_compensated", actor=(row.get("payload") or {}).get("actor") or worker_id,
                    note=res.get("detail", "compensated"))

    def _set_outbox(self, inc: dict[str, Any], status: str) -> None:
        inc["outbox"] = {**(inc.get("outbox") or {}), "status": status, "done_at": _now()}
        self.store.put_incident(inc)

    # ---------- R15: operator edits the plan before approving ----------
    def edit_plan(self, iid: str, actor: str, action: str, note: str = "") -> dict[str, Any]:
        inc = self._require(iid)
        if inc["status"] != "AWAITING_APPROVAL":
            raise Conflict("invalid transition", f"a plan can be edited only while AWAITING_APPROVAL (is {inc['status']})")
        ladder = {name: (lvl, idem, rev) for name, lvl, idem, rev in LADDER}
        if action not in ladder:
            raise Conflict("not on the ladder", f"'{action}' is not a recovery-ladder action: {sorted(ladder)}")
        allow = set(((self.agent_cfg or {}).get("autonomy") or {}).get("per_action", {})) | {"fall_back", "escalate"}
        if action not in allow:
            raise Conflict("not allowlisted", f"'{action}' is not in config/agent.yaml autonomy.per_action")
        old = inc["plan"]["actions"][0]
        lvl, idem, rev = ladder[action]
        new = asdict(ProposedAction(action=action, ladder_level=lvl, idempotency_class=idem, reversible=rev,
                                    target=old.get("target"),
                                    rationale=f"operator edit by {actor}: {old['action']} -> {action}"
                                              + (f" ({note})" if note else "")))
        trail = [g for g in inc["plan"]["guard_trail"] if g["guard"] not in ("operator_edit", "idempotency", "reversibility")]
        trail += [{"guard": "idempotency", "passed": idem == "idempotent", "reason": idem},
                  {"guard": "reversibility", "passed": rev, "reason": "reversible" if rev else "irreversible: a human must approve"},
                  {"guard": "operator_edit", "passed": True,
                   "reason": f"{actor} edited the plan {old['action']} -> {action}; still needs approval"}]
        inc["plan"]["actions"] = [new]
        inc["plan"]["guard_trail"] = trail
        inc["plan"]["requires_approval"] = True
        inc["plan"]["auto_executable"] = False
        inc["plan"]["edited"] = {"by": actor, "from": old["action"], "to": action, "note": note[:200], "at": _now()}
        if action == "escalate":
            inc["status"] = "ESCALATED"
        self.store.put_incident(inc)
        self._event(iid, "plan_edited", actor=actor, note=f"{old['action']} -> {action}" + (f": {note[:200]}" if note else ""))
        if action == "escalate":
            self._event(iid, "incident_escalated", actor=actor, note="operator edited the plan to escalate")
        return inc

    def verify(self, iid: str) -> dict[str, Any]:
        inc = self._require(iid)
        if inc["status"] != "VERIFYING":
            raise Conflict("invalid transition", f"incident is {inc['status']}, not VERIFYING")
        recovered = bool(inc.get("simulated_recovered"))
        rem = inc.get("remediation") or {}
        lv = (inc.get("lab") or {}).get("verification")
        method = (f"live: re-measured the Envoy sidecar 5xx rate on {lv['requests']} fresh requests over "
                  f"{lv['seconds']} s after the revert synced: {lv['rate']:.2%} vs page threshold {lv['threshold']:.2%}; "
                  f"pool overflow +{lv['overflow']}" + ("" if lv["synced"] else " (the revert never reached the sidecar)")) if lv else             ("cause: re-read the field on main after the merge (local Git mirror); "
                  "symptom: re-observe indicator [SIMULATED]") if rem.get("adapter") == "git_pr" \
            else "re-observe indicator after remediation [SIMULATED]"
        inc["recovery"] = {
            "verified": recovered,
            "method": method,
            "indicator_recovered": recovered,
        }
        if recovered:
            self._event(iid, "recovery_verified", note=method if lv else "indicator returned to target (simulated)")
        else:
            inc["failed_recoveries"] = int(inc.get("failed_recoveries") or 0) + 1
            limit = int(self.safety.get("max_failed_recoveries", 2))
            if inc["failed_recoveries"] >= limit:
                # R6: a remediation that fails again ESCALATES with the evidence bundle; it never loops
                bundle = self._evidence_bundle(inc)
                inc["status"] = "ESCALATED"
                inc["escalations"] = [*(inc.get("escalations") or []), {
                    "at": _now(), "reason": f"remediation failed to restore the indicator {inc['failed_recoveries']}x; "
                                            "the platform stops retrying and hands over", "evidence_bundle": bundle}]
                self._event(iid, "incident_escalated", actor="verifier", note=(
                    f"recovery not observed after {inc['failed_recoveries']} remediation(s); escalated with evidence bundle "
                    f"({len(bundle['evidence'])} evidence refs, {len(bundle['attempts'])} attempts) - no further automatic retries"))
            else:
                inc["status"] = "PLANNING"
                self._event(iid, "recovery_failed", actor="verifier",
                            note=f"recovery not observed (attempt {inc['failed_recoveries']}/{limit}); returned to planning, reason recorded")
                inc["status"] = "AWAITING_APPROVAL"
                inc["approval"] = self._approval_window()
                self._event(iid, "approval_requested", actor="verifier",
                            note="re-plan after a failed recovery: a human must approve another attempt")
        self.store.put_incident(inc)
        return self._learn(inc, "verified_recovery" if recovered else "failed_recovery", "verifier")

    def _evidence_bundle(self, inc: dict[str, Any]) -> dict[str, Any]:
        att = inc.get("attribution") or {}
        hist = self.store.history(inc["id"])
        return {
            "cause": {k: att.get(k) for k in ("object_kind", "object_name", "field", "previous_value", "current_value", "change_event")},
            "evidence": [e.get("ref") for e in att.get("evidence") or []],
            "indicator": {k: (inc.get("indicator") or {}).get(k) for k in ("objective", "user_error_rate", "burn_rate", "pages")},
            "attempts": [h for h in hist if h["event_type"] in ("action_executed", "recovery_failed", "action_retry")],
            "remediation": inc.get("remediation"),
        }

    # ---------- R6 failure drills ----------
    FAULTS = ("no_recovery", "remediation_error")

    def inject_fault(self, iid: str, fault: Optional[str], actor: str) -> dict[str, Any]:
        inc = self._require(iid)
        if fault is not None and fault not in self.FAULTS:
            raise Conflict("unknown fault", f"fault must be one of {list(self.FAULTS)} or null to clear")
        inc["injected_fault"] = fault
        self.store.put_incident(inc)
        self._event(iid, "fault_injected" if fault else "fault_cleared", actor=actor,
                    note=(f"{fault}: the next remediation(s) of this incident will fail - the platform must escalate, not loop"
                          if fault else "injected fault cleared"))
        return inc

    # ---------- R15 approvals time out -> escalate (never auto-approve) ----------
    def _approval_timeout(self) -> float:
        live = (self.store.get_kv("approval_timeout") or {}).get("minutes")
        return float(live if live is not None else ((self.agent_cfg or {}).get("approvals") or {}).get("timeout_minutes", 10))

    def _approval_window(self) -> dict[str, Any]:
        mins = self._approval_timeout()
        now = datetime.now(timezone.utc)
        from datetime import timedelta
        return {"requested_at": now.isoformat(), "timeout_minutes": mins,
                "deadline": (now + timedelta(minutes=mins)).isoformat(), "on_timeout": "escalate"}

    def set_approval_timeout(self, minutes: float, actor: str) -> dict[str, Any]:
        if not (0.1 <= minutes <= 240):
            raise Conflict("invalid timeout", "minutes must be between 0.1 and 240")
        before = self._approval_timeout()
        self.store.set_kv("approval_timeout", {"minutes": minutes, "by": actor})
        self._event("platform", "approval_timeout_changed", actor=actor, note=f"approval timeout {before} -> {minutes} min")
        return {"minutes": minutes, "before": before}

    def sweep_approvals(self, now: Optional[datetime] = None) -> list[str]:
        """Escalate every approval whose deadline has passed. Called by the worker loop and on reads."""
        now = now or datetime.now(timezone.utc)
        out = []
        for row in self.store.list_incidents(status="AWAITING_APPROVAL"):
            inc = self.store.get_incident(row["id"])
            ap = (inc or {}).get("approval") or {}
            if not inc or not ap.get("deadline"):
                continue
            if datetime.fromisoformat(ap["deadline"]) <= now:
                inc["status"] = "ESCALATED"
                inc["approval"] = {**ap, "timed_out_at": now.isoformat()}
                reason = f"approval timed out after {ap.get('timeout_minutes')} min with no decision; escalated (never auto-approved)"
                inc["escalations"] = [*(inc.get("escalations") or []), {"at": now.isoformat(), "reason": reason}]
                self.store.put_incident(inc)
                self._event(inc["id"], "incident_escalated", actor="approval-timer", note=reason)
                out.append(inc["id"])
        return out

    # ---------- R15 human checkpoints: take over, resume, reopen ----------
    def take_over(self, iid: str, actor: str, reason: str = "") -> dict[str, Any]:
        inc = self._require(iid)
        if inc["status"] == "RESOLVED":
            raise Conflict("invalid transition", "incident is RESOLVED; reopen it first")
        if inc["status"] == "EXECUTING" and (inc.get("outbox") or {}).get("status") in ("pending", "running"):
            raise Conflict("action in flight", "an approved action is being applied; take over once it finishes")
        before = inc["status"]
        inc["owner"] = {"by": actor, "at": _now(), "reason": reason[:200], "from_status": before}
        inc["autonomy_override"] = "L0"   # the agent may only observe this incident from now on
        if before != "ESCALATED":
            inc["status"] = "ESCALATED"
            inc["escalations"] = [*(inc.get("escalations") or []), {"at": _now(), "reason": f"human take-over by {actor}: {reason[:160]}"}]
        self.store.put_incident(inc)
        self._event(iid, "human_takeover", actor=actor, note=f"took over at {before}; agent dropped to L0 for this incident"
                    + (f": {reason[:160]}" if reason else ""))
        return inc

    def resume(self, iid: str, actor: str, note: str = "") -> dict[str, Any]:
        """ESCALATED -> PLANNING (escalating reason preserved), or a reopened ATTRIBUTING incident back
        through attribution; both land in AWAITING_APPROVAL so a human approves the next action."""
        inc = self._require(iid)
        if inc["status"] == "ESCALATED":
            lifecycle.check_transition("ESCALATED", "PLANNING")
            last = (inc.get("escalations") or [{}])[-1].get("reason") or "escalated at ingest"
            inc["resumed"] = [*(inc.get("resumed") or []), {"by": actor, "at": _now(), "escalation_reason": last, "note": note[:200]}]
            self._event(iid, "incident_resumed", actor=actor, note=f"ESCALATED -> PLANNING; escalating reason kept: {last[:160]}")
        elif inc["status"] == "ATTRIBUTING":
            nxt = "ATTRIBUTED" if (inc.get("attribution") or {}).get("attributed") else "NEEDS_REVIEW"
            lifecycle.check_transition("ATTRIBUTING", nxt)
            self._event(iid, "cause_attributed" if nxt == "ATTRIBUTED" else "cause_declined", actor=actor,
                        note="re-attributed after reopen")
            if nxt == "NEEDS_REVIEW":
                inc["status"] = "NEEDS_REVIEW"
                self.store.put_incident(inc)
                return inc
        else:
            raise Conflict("invalid transition", f"resume applies to ESCALATED or reopened (ATTRIBUTING) incidents, not {inc['status']}")
        inc["status"] = "AWAITING_APPROVAL"
        inc["approval"] = self._approval_window()
        inc["owner"] = None
        inc.pop("autonomy_override", None)
        self.store.put_incident(inc)
        self._event(iid, "approval_requested", actor=actor, note="resumed: the plan needs a human approval again")
        return inc

    def reopen(self, iid: str, actor: str, reason: str) -> dict[str, Any]:
        inc = self._require(iid)
        lifecycle.check_transition(inc["status"], "ATTRIBUTING")   # only RESOLVED may be reopened
        if not reason.strip():
            raise Conflict("reason required", "a reopen must say why")
        inc["reopens"] = [*(inc.get("reopens") or []), {"by": actor, "at": _now(), "reason": reason[:200],
                                                        "original_closure": inc.get("closure")}]
        inc["status"] = "ATTRIBUTING"
        inc["recovery"], inc["remediation"], inc["outbox"] = None, None, None
        inc["simulated_recovered"], inc["failed_recoveries"] = False, 0
        self.store.put_incident(inc)
        self._event(iid, "incident_reopened", actor=actor, note=f"RESOLVED -> ATTRIBUTING; original closure preserved: {reason[:160]}")
        return inc

    # ---------- 14C fail closed: no action unless the state store and audit trail are reachable ----------
    def _fail_closed(self, iid: str, actor: str) -> None:
        drill = (self.store.get_kv("audit_drill") or {}).get("down")
        try:
            if drill:
                raise RuntimeError("audit trail unreachable (drill)")
            self.store.ping()
        except Exception as e:
            raise Conflict("fail closed", f"remediation refused: the platform cannot reach its state store / audit trail "
                                          f"({e}); analysis stays available read-only") from None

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
        try:
            self.sweep_approvals()
        except Exception:
            pass
        return self.store.get_incident(iid)

    def list(self, **f: Any) -> list[dict[str, Any]]:
        try:
            self.sweep_approvals()
        except Exception:
            pass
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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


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


def _short_run_id() -> str:
    """Short, URL-safe run suffix (UTC minute + entropy) for per-run incident ids."""
    import secrets

    return datetime.now(timezone.utc).strftime("%m%d%H%M") + "-" + secrets.token_hex(2)
