"""Verify R2 (attribution), R3 (severity/blast) and R4 (safety chain) behaviour.

    python -I scripts/verify_chain.py
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.adapters.fixtures import load_scenario
from app.config import exclusion_cfg, load_slo, page_threshold, service_objective
from app.core.attribution import attribute
from app.core.blast import assess
from app.core.remediation import propose_action_for, run_safety_chain
from app.core.slo import compute_indicator


def replicas_ready_for(metric_series, name):
    for m in metric_series:
        if m["name"] == "kube_deployment_status_replicas_ready" and m["labels"].get("deployment") == name:
            return int(m["value"])
    return None


def run(sid: str, slo: dict):
    sc = load_scenario(sid)
    obj = service_objective(slo)
    ind = compute_indicator(
        sc.requests, service="payments-api", objective=obj,
        exclusion_cfg=exclusion_cfg(slo), page_threshold=page_threshold(slo),
        edge_services=sc.edge_services,
    )
    # attribution
    dest_guess = None
    for m in sc.metric_series:
        if m.get("labels", {}).get("destination_service"):
            dest_guess = m["labels"]["destination_service"]; break
    attr = attribute(
        indicator_pages=ind.pages,
        metric_series=sc.metric_series, log_lines=sc.log_lines,
        trace_spans=sc.trace_spans, config_revisions=[c.__dict__ for c in sc.config_revisions],
        window=sc.window, replicas_ready=replicas_ready_for(sc.metric_series, dest_guess or ""),
    )
    blast = assess(indicator=ind, requests=sc.requests, metric_series=sc.metric_series, attribution=attr)
    action = propose_action_for(attr)

    # safety-chain inputs from the cause revision + context
    cause = None
    if attr.attributed:
        cause = next((c for c in sc.config_revisions if c.commit_sha == attr.change_event), None)
    decision_time = datetime.fromisoformat(sc.context.get("decision_time", sc.window["end"]))
    plan = run_safety_chain(
        action=action, attribution=attr, decision_time=decision_time,
        controllers=sc.controllers,
        cause_repository=cause.repository if cause else None,
        cause_path=cause.path if cause else None,
        emergency_flag=cause.is_emergency if cause else False,
        cause_message=cause.message if cause else "",
        cause_author=cause.author if cause else None,
        human_hold_minutes=slo.get("safety", {}).get("human_change_hold_minutes", 30),
        emergency_pattern=slo.get("safety", {}).get("emergency_pattern", "^EMERGENCY-"),
        autonomy_for_action="L2",
    )

    print(f"\n===== {sid}: {sc.title} =====")
    print(f"  INDICATOR  user {ind.user_error_rate:.3%} burn {ind.burn_rate}x pages={ind.pages}")
    if attr.attributed:
        print(f"  ATTRIBUTE  {attr.object_kind}/{attr.object_name} {attr.field} "
              f"{attr.previous_value}→{attr.current_value} ({attr.change_event}) [{attr.confidence}] "
              f"mech={attr.mechanism}")
        print(f"             evidence: {len(attr.evidence)} links; ruled_out: {len(attr.ruled_out)}")
    else:
        print(f"  ATTRIBUTE  DECLINED: {attr.decline_reason}")
        print(f"             missing: {attr.missing_evidence}")
    print(f"  SEVERITY   {blast.severity} — {blast.severity_reason}")
    if blast.amplification_factor:
        print(f"             amplification x{blast.amplification_factor} from {blast.amplification_counters}")
    print(f"  PLAN       action={action.action} -> {plan.disposition.upper()}: {plan.disposition_reason}")
    for g in plan.guard_trail:
        if not g.passed:
            print(f"               guard {g.guard}: {g.reason}")


if __name__ == "__main__":
    slo = load_slo()
    for sid in ["A", "E", "F", "G", "B", "D"]:
        run(sid, slo)
    print("\n(Compare against tests_ref/acceptance/cases-part1.json expected_behaviour.)")
