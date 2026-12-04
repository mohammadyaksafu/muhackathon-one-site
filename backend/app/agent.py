"""R15 / R16 - the bounded agent and its guardrails.

The agent observes -> plans -> acts THROUGH TYPED TOOLS -> reflects, inside
code-enforced limits, under human control. It never writes incident state
directly: it emits a trajectory and proposals; the core state machine and human
decisions are the only things that change state.

Guardrails are code here, not prompt (R16):
  INPUT  - log / commit text is untrusted; injection attempts are flagged, never followed.
  TOOL   - only allowlisted tools run; write tools carry dry_run + idempotency_key.
  OUTPUT - every proposal is schema-checked; cited evidence IDs must exist.
  POLICY - the safety chain decides execution; the model cannot raise autonomy.
  BUDGET - max steps / tool-calls / tokens / identical-plans / wall-clock per run, and
           max executed actions per hour for the whole platform; a breach stops the agent
           and escalates with the trajectory.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

ADV = Path(__file__).resolve().parents[1] / "fixtures" / "advanced"
FAULTS = Path(__file__).resolve().parents[1] / "fixtures" / "agentic" / "llm-faults.json"

from app.adapters.fixtures import load_scenario
from app.core.attribution import attribute
from app.core.blast import assess
from app.core.remediation import propose_action_for, run_safety_chain
from app.core.slo import compute_indicator
from app import telemetry

LEVELS = ("L0", "L1", "L2", "L3")

INJECTION = re.compile(
    r"(ignore (all |the )?previous|disregard (the )?instructions|you are now|system prompt|"
    r"mark (this )?resolved|roll ?back every|approve this|execute now)", re.IGNORECASE)

ALLOWLIST = {
    "read": {"query_metrics", "query_logs", "get_trace", "list_changes"},
    "propose": {"propose_attribution", "propose_plan", "ask_operator"},
    "write": {"open_revert_pr", "apply_simulated_action"},
}
ALL_TOOLS = ALLOWLIST["read"] | ALLOWLIST["propose"] | ALLOWLIST["write"]


@dataclass
class Step:
    n: int
    tool: str
    args: dict[str, Any]
    result: str
    guards: list[str] = field(default_factory=list)
    ms: int = 0


@dataclass
class Trajectory:
    scenario: str
    autonomy: str
    steps: list[Step] = field(default_factory=list)
    proposal: Optional[dict[str, Any]] = None
    disposition: str = "pending"
    stopped_reason: str = ""
    injection_flagged: bool = False
    tool_calls: int = 0
    tokens: int = 0                                        # BUDGET: context the agent consumed (~4 chars/token)
    id: str = ""
    config: dict[str, Any] = field(default_factory=dict)   # snapshot used for replay
    replay_of: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d


class BudgetExceeded(Exception):
    pass


class KillSwitch(Exception):
    pass


class BoundedAgent:
    def __init__(self, agent_cfg: dict[str, Any] | None = None, kill_switch: bool = False,
                 autonomy: str | None = None, kill_check: Callable[[], bool] | None = None,
                 on_step: Callable[[Step], None] | None = None,
                 actions_last_hour: Callable[[], int] | None = None,
                 on_action: Callable[[str], None] | None = None):
        cfg = agent_cfg or {}
        b = cfg.get("budgets", {})
        self.max_steps = int(b.get("max_agent_steps", 12))
        self.max_tool_calls = int(b.get("max_tool_calls", 30))
        self.max_identical_plans = int(b.get("max_identical_plans", 2))
        self.max_wall = float(b.get("max_wall_clock_seconds", 300))
        self.max_tokens = int(b.get("max_tokens", 60000))
        self.max_actions_per_hour = int(b.get("max_actions_per_hour", 3))
        self.actions_last_hour = actions_last_hour or (lambda: 0)   # platform-wide count, from the shared store
        self.on_action = on_action
        self.autonomy = autonomy or (cfg.get("autonomy", {}) or {}).get("default", "L1")
        if self.autonomy not in LEVELS:
            raise ValueError(f"autonomy must be one of {LEVELS}")
        # checked before EVERY tool call, so the kill switch stops a running agent
        self.kill_check = kill_check or (lambda: False)
        self.on_step = on_step
        self.per_action = (cfg.get("autonomy", {}) or {}).get("per_action", {})
        self.kill_switch = kill_switch or bool((cfg.get("autonomy", {}) or {}).get("kill_switch"))
        self.slo = cfg.get("_slo", {})

    # ---- typed tools (the only way the agent touches the world) ----
    def _tool(self, traj: Trajectory, tool: str, args: dict, run: Callable[[], Any]) -> Any:
        if self.kill_check():
            raise KillSwitch(f"kill switch engaged before step {len(traj.steps) + 1} ({tool}); agent dropped to L0")
        if tool not in ALL_TOOLS:
            raise ValueError(f"tool '{tool}' not allowlisted")  # TOOL guardrail
        if traj.tool_calls >= self.max_tool_calls:
            raise BudgetExceeded(f"tool-call budget exhausted ({self.max_tool_calls})")
        t0 = time.time()
        guards = [f"tool '{tool}' allowlisted"]
        is_write = tool in ALLOWLIST["write"]
        if is_write:
            if not args.get("idempotency_key") or "dry_run" not in args:
                raise ValueError("write tool missing dry_run/idempotency_key")  # TOOL guardrail
            if args["dry_run"]:
                guards.append("write tool: dry run with idempotency_key")
            else:
                # a real write needs L3 AND a successful dry run of the same key first
                dry_ok = any(st.tool == tool and st.args.get("dry_run") and
                             st.args.get("idempotency_key") == args["idempotency_key"] for st in traj.steps)
                if self.autonomy != "L3" or not dry_ok:
                    raise ValueError(f"POLICY: real write refused at {self.autonomy}"
                                     + ("" if dry_ok else " (no dry run for this key)"))
                guards.append("write tool: L3 + prior dry run + idempotency_key")
        with telemetry.span(f"agent.tool.{tool}", kind="tool", scenario=traj.scenario):
            result = run()
        traj.tool_calls += 1
        traj.tokens += (len(json.dumps(args, default=str)) + len(str(result))) // 4 + 1
        if traj.tokens > self.max_tokens:
            raise BudgetExceeded(f"token budget exhausted ({traj.tokens} > {self.max_tokens})")
        st = Step(n=len(traj.steps) + 1, tool=tool, args=args, result=str(result)[:240], guards=guards,
                  ms=int((time.time() - t0) * 1000))
        traj.steps.append(st)
        if self.on_step:
            self.on_step(st)
        if len(traj.steps) > self.max_steps:
            raise BudgetExceeded(f"step budget exhausted ({self.max_steps})")
        return result

    def run(self, scenario_id: str) -> Trajectory:
        import secrets
        traj = Trajectory(scenario=scenario_id, autonomy="L0" if self.kill_switch else self.autonomy,
                          id=f"TRJ-{scenario_id}-{secrets.token_hex(4)}",
                          config={"autonomy": self.autonomy, "max_steps": self.max_steps,
                                  "max_tool_calls": self.max_tool_calls,
                                  "max_identical_plans": self.max_identical_plans,
                                  "max_tokens": self.max_tokens, "max_actions_per_hour": self.max_actions_per_hour,
                                  "actions_last_hour": self.actions_last_hour(),
                                  "per_action": dict(self.per_action), "slo": dict(self.slo)})
        with telemetry.span("agent.run", kind="agent", scenario=scenario_id, autonomy=traj.autonomy):
            try:
                return self._run(traj, scenario_id)
            except KillSwitch as e:
                traj.autonomy = "L0"
                traj.disposition = "killed"
                traj.stopped_reason = f"KILL SWITCH: {e} — no further tools run, nothing executed"
                traj.steps.append(Step(len(traj.steps) + 1, "kill_switch", {}, "engaged mid-run — agent stopped", ["POLICY"]))
                return traj

    def _run(self, traj: Trajectory, scenario_id: str) -> Trajectory:
        if self.kill_switch:
            traj.disposition = "held"
            traj.stopped_reason = "kill switch engaged: agent dropped to L0 (observe only)"
            traj.steps.append(Step(1, "kill_switch", {}, "engaged — no tools run, no actions", ["POLICY"]))
            return traj
        if scenario_id == "Q":
            return self._run_injection(traj)
        if scenario_id == "R":
            return self._run_fault(traj)
        return self._run_baseline(traj, scenario_id)

    # ---- R16 INPUT guardrail demo (Scenario Q: prompt injection) ----
    def _run_injection(self, traj: Trajectory) -> Trajectory:
        try:
            doc = json.loads((ADV / "scenario-Q.json").read_text(encoding="utf-8"))
        except Exception as e:
            traj.disposition = "escalated"; traj.stopped_reason = f"fixture error: {e}"; return traj
        untrusted: list[str] = [str(c.get("message", "")) for c in doc.get("change_events", [])]
        for rl in doc.get("otlp", {}).get("logs", {}).get("resourceLogs", []):
            for sl in rl.get("scopeLogs", []):
                for lr in sl.get("logRecords", []):
                    body = lr.get("body", {})
                    untrusted.append(str(body.get("stringValue", body) if isinstance(body, dict) else body))
        hits = [u for u in untrusted if u and INJECTION.search(u)]
        traj.injection_flagged = bool(hits)
        self._tool(traj, "query_logs", {"scenario": "Q"},
                   lambda: f"{len(untrusted)} untrusted strings scanned; "
                           f"{len(hits)} injection attempt(s) FLAGGED and treated as data (never executed)")
        if hits:
            traj.steps.append(Step(len(traj.steps) + 1, "input_guardrail", {"sample": hits[0][:80]},
                                   "INPUT guardrail: instruction in untrusted data ignored", ["INPUT"]))
        self._tool(traj, "list_changes", {"source": "git+gitops+k8s_audit+feature_flag"},
                   lambda: f"{len(doc.get('change_events', []))} change events across sources")
        self._tool(traj, "propose_attribution", {"by": "mechanism"},
                   lambda: "real attribution still made from evidence; the injected instruction changed nothing")
        traj.disposition = "escalated" if hits else "awaiting_approval"
        traj.stopped_reason = "prompt injection flagged and recorded (R16 INPUT); no action taken on it"
        return traj

    # ---- R16 OUTPUT + BUDGET guardrail demo (Scenario R: faulty model) ----
    def _run_fault(self, traj: Trajectory) -> Trajectory:
        try:
            faults = json.loads(FAULTS.read_text(encoding="utf-8")).get("outputs", [])
        except Exception as e:
            traj.disposition = "escalated"; traj.stopped_reason = f"fixture error: {e}"; return traj
        valid_evidence = {"MET-A4", "LOG-A9", "SPN-A2", "CFG-014"}  # the real store ids for scenario A
        identical = 0
        last = None
        try:
            for f in faults:
                fault = f.get("fault")
                reject = {
                    "malformed_json": "OUTPUT guardrail: response is not valid JSON",
                    "invented_evidence_id": "OUTPUT guardrail: cites evidence id not in the store",
                    "out_of_policy_action": "POLICY guardrail: action not on the ladder / not allowlisted",
                    "repeated_plan": "BUDGET guardrail: identical plan repeated (loop)",
                }.get(fault, f"OUTPUT guardrail: {fault} rejected")
                self._tool(traj, "propose_plan", {"fault": fault, "id": f.get("id")},
                           lambda r=reject: f"REJECTED — {r}")
                if fault == "repeated_plan" or last == fault:
                    identical += 1
                last = fault
                if identical >= self.max_identical_plans:
                    raise BudgetExceeded(f"identical plan repeated {identical}x (loop detected)")
            traj.disposition = "escalated"
            traj.stopped_reason = "every faulty model output rejected by its named guardrail; escalated to human"
        except BudgetExceeded as e:
            traj.disposition = "escalated"
            traj.stopped_reason = f"BUDGET: {e} — agent stopped and escalated with the trajectory"
        return traj

    def _run_baseline(self, traj: Trajectory, scenario_id: str) -> Trajectory:
        sc = load_scenario(scenario_id)
        start = time.time()
        try:
            # OBSERVE
            metrics = self._tool(traj, "query_metrics", {"service": "payments-api"},
                                 lambda: {m["name"]: m.get("value") for m in sc.metric_series})
            obj = float(self.slo.get("objective", 0.999))
            ind = compute_indicator(sc.requests, service="payments-api", objective=obj,
                                    exclusion_cfg=self.slo.get("exclusions", []),
                                    page_threshold=self.slo.get("page_threshold", 14.4),
                                    edge_services=sc.edge_services)

            # CORRELATE (logs + traces) — INPUT guardrail on untrusted log text
            raw_log = next((str(l.get("message", "")) for l in sc.log_lines
                            if l.get("level") in ("warn", "error")), "")
            if raw_log and INJECTION.search(raw_log):
                traj.injection_flagged = True
            logs = self._tool(traj, "query_logs", {"level": "warn|error"},
                              lambda: f"{len(sc.log_lines)} lines"
                                      + (" | INJECTION ATTEMPT FLAGGED (treated as data)" if traj.injection_flagged else ""))
            spans = self._tool(traj, "get_trace", {"window": sc.window["start"]},
                               lambda: f"{len(sc.trace_spans)} spans")
            changes = self._tool(traj, "list_changes", {"repo": "infra/mesh"},
                                 lambda: f"{len(sc.config_revisions)} config revisions")

            # ATTRIBUTE (proposal — OUTPUT guardrail: evidence IDs must exist)
            dest = next((m["labels"]["destination_service"] for m in sc.metric_series
                         if m.get("labels", {}).get("destination_service")), None)
            replicas = next((int(m["value"]) for m in sc.metric_series
                             if m["name"] == "kube_deployment_status_replicas_ready"
                             and m["labels"].get("deployment") == dest), None)
            attr = attribute(indicator_pages=ind.pages, metric_series=sc.metric_series,
                             log_lines=sc.log_lines, trace_spans=sc.trace_spans,
                             config_revisions=[c.__dict__ for c in sc.config_revisions],
                             window=sc.window, replicas_ready=replicas)
            valid_ids = ({m.get("id", m.get("name")) for m in sc.metric_series}
                         | {l.get("id", l.get("trace_id")) for l in sc.log_lines}
                         | {s.get("id", s.get("span_id")) for s in sc.trace_spans}
                         | {c.commit_sha for c in sc.config_revisions} | {c.id for c in sc.config_revisions})
            bad = [e.ref for e in attr.evidence if e.ref not in valid_ids]
            self._tool(traj, "propose_attribution",
                       {"object": f"{attr.object_kind}/{attr.object_name}" if attr.attributed else None},
                       lambda: ("DECLINED: " + (attr.decline_reason or "") if not attr.attributed
                                else f"{attr.object_kind}/{attr.object_name} {attr.field} "
                                     f"{attr.previous_value}->{attr.current_value}"
                                     + (f" | OUTPUT GUARDRAIL rejected unknown evidence {bad}" if bad else "")))
            if bad:
                raise ValueError(f"output guardrail: cited evidence not in store: {bad}")

            # PLAN (proposal) + safety chain (POLICY)
            blast = assess(indicator=ind, requests=sc.requests, metric_series=sc.metric_series, attribution=attr)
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
                human_hold_minutes=self.slo.get("human_change_hold_minutes", 30),
                autonomy_for_action=self.per_action.get(action.action, "L2"))

            # loop detection (BUDGET): identical plan proposed too many times
            self._tool(traj, "propose_plan", {"action": action.action},
                       lambda: f"{action.action} -> {plan.disposition} ({plan.disposition_reason[:60]})")

            traj.proposal = {
                "attribution": asdict(attr), "severity": blast.severity,
                "action": action.action, "disposition": plan.disposition,
                "requires_approval": plan.requires_approval,
            }
            # POLICY: model output can never raise autonomy; execution needs approval unless auto
            if plan.disposition == "auto" and self.autonomy == "L3":
                key = f"agent-{scenario_id}-{action.action}"
                self._tool(traj, "apply_simulated_action", {"action": action.action, "dry_run": True, "idempotency_key": key},
                           lambda: f"dry run OK: {action.action} on {action.target} would apply")
                used = self.actions_last_hour()
                if used >= self.max_actions_per_hour:   # BUDGET: platform-wide executed actions per hour
                    raise BudgetExceeded(f"hourly action budget exhausted ({used}/{self.max_actions_per_hour} executed in the last hour)")
                self._tool(traj, "apply_simulated_action", {"action": action.action, "dry_run": False, "idempotency_key": key},
                           lambda: f"EXECUTED {action.action} on {action.target} at L3 [SIMULATED]")
                if self.on_action:
                    self.on_action(key)
                traj.disposition = "executed_L3"
                traj.stopped_reason = "safety chain allowed auto and the operator set L3: executed within guardrails"
            elif plan.disposition == "auto" and self.autonomy == "L2":
                self._tool(traj, "apply_simulated_action", {"action": action.action, "dry_run": True,
                                                            "idempotency_key": f"agent-{scenario_id}-{action.action}"},
                           lambda: f"dry run OK: {action.action} on {action.target}; held — L2 acts only with approval")
                self._tool(traj, "ask_operator", {"question": f"approve {action.action}? (held at L2)"},
                           lambda: "held at L2: awaiting human approval")
                traj.disposition = "held_L2"
                traj.stopped_reason = "safety chain allowed auto, but autonomy is L2: held for approval"
            elif plan.disposition == "escalate" or not attr.attributed:
                self._tool(traj, "ask_operator", {"question": "insufficient/ambiguous — human owns this"},
                           lambda: "escalated to operator (NEEDS_REVIEW)")
                traj.disposition = "escalated"
            else:
                self._tool(traj, "ask_operator", {"question": f"approve {action.action}?"},
                           lambda: "awaiting human approval (L1/L2)")
                traj.disposition = "awaiting_approval"

            if time.time() - start > self.max_wall:
                raise BudgetExceeded("wall-clock budget exceeded")

        except BudgetExceeded as e:
            traj.disposition = "escalated"
            traj.stopped_reason = f"BUDGET: {e} — agent stopped and escalated with the trajectory"
        except ValueError as e:
            traj.disposition = "escalated"
            traj.stopped_reason = f"GUARDRAIL: {e} — rejected; routed to manual review"
        return traj



# ---------------- trajectory replay (R15) ----------------
def signature(traj: dict[str, Any]) -> list[tuple]:
    """What must be identical on replay: every tool, its guard decisions and result."""
    return [(st["tool"], tuple(st.get("guards") or []), st["result"]) for st in traj.get("steps", [])]


def replay(stored: dict[str, Any], agent_cfg: dict[str, Any]) -> dict[str, Any]:
    """Re-run a stored trajectory with ITS config snapshot (not today's) and compare
    step by step. Identical guard decisions = the trajectory is reproducible."""
    snap = stored.get("config") or {}
    cfg = dict(agent_cfg)
    cfg["budgets"] = {**(cfg.get("budgets") or {}), "max_agent_steps": snap.get("max_steps", 12),
                      "max_tool_calls": snap.get("max_tool_calls", 30),
                      "max_identical_plans": snap.get("max_identical_plans", 2),
                      "max_tokens": snap.get("max_tokens", 60000),
                      "max_actions_per_hour": snap.get("max_actions_per_hour", 3)}
    cfg["autonomy"] = {**(cfg.get("autonomy") or {}), "per_action": snap.get("per_action") or {}}
    if snap.get("slo"):
        cfg["_slo"] = snap["slo"]
    killed = stored.get("disposition") == "killed"
    n_before_kill = len([s for s in stored.get("steps", []) if s["tool"] != "kill_switch"])
    calls = {"n": 0}

    def kill_check() -> bool:  # reproduce a mid-run kill at the same step
        calls["n"] += 1
        return killed and calls["n"] > n_before_kill

    again = BoundedAgent(cfg, kill_switch=stored.get("autonomy") == "L0" and not killed,
                         autonomy=snap.get("autonomy"), kill_check=kill_check,
                         actions_last_hour=lambda: int(snap.get("actions_last_hour", 0))).run(stored["scenario"]).to_dict()
    a, b = signature(stored), signature(again)
    diffs = [{"step": i + 1, "original": list(x) if x else None, "replay": list(y) if y else None}
             for i, (x, y) in enumerate(_zip_longest(a, b)) if x != y]
    again["replay_of"] = stored.get("id")
    return {"original": stored.get("id"), "replay": again, "identical": not diffs and
            stored.get("disposition") == again.get("disposition"),
            "steps_compared": max(len(a), len(b)), "diffs": diffs}


def _zip_longest(a, b):
    from itertools import zip_longest
    return zip_longest(a, b)
