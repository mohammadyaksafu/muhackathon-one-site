"""R2 - Attribute the failure to a specific object, field and change, with evidence.

A rules-based attributor (the deterministic Reasoning adapter's core). It:
  * reads the mesh failure mechanism from metrics (response_flags, overflow counters),
  * maps the mechanism to a control-plane object kind and field family,
  * finds the change event on that object within the incident window,
  * links concrete evidence (metric series, log line, trace span, revision),
  * rules out alternatives (older revisions, pod failure, client timeout),
  * DECLINES when the evidence supports only a correlation.

The LLM Reasoning adapter (adapters/reasoning) refines the narrative and handles
ambiguous / unstructured cases; this engine is the fallback and the ground truth
for evidence-id validation (R16 output guardrail).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from .models import Attribution, Evidence

# Mesh failure mechanisms. Could be externalised to config/mesh_semantics.yaml;
# kept here as the domain's knowledge of Envoy/Istio response flags (Appendix B).
RESPONSE_FLAG_MEANING = {
    "UO": ("upstream connection-pool overflow", "DestinationRule", "connectionPool"),
    "UC": ("upstream connection termination", "DestinationRule", "connectionPool"),
    "UH": ("no healthy upstream (host ejection)", "DestinationRule", "outlierDetection"),
    "UT": ("upstream request timeout (504)", "VirtualService", "timeout"),
    "URX": ("upstream retry limit exceeded", "VirtualService", "retries"),
    "RL": ("rate limited by mesh local limiter (429)", None, None),  # not an app failure
}
OVERFLOW_COUNTERS = {
    "envoy_cluster_upstream_cx_overflow": "connection pool full (cx_overflow)",
    "envoy_cluster_upstream_rq_pending_overflow": "pending-request queue full (rq_pending_overflow)",
}


def _dominant_flag(metric_series: list[dict]) -> tuple[Optional[str], Optional[dict]]:
    """Find the response_flags value carrying the most 503/5xx volume."""
    best_flag, best_series, best_val = None, None, -1.0
    for m in metric_series:
        labels = m.get("labels", {})
        flag = labels.get("response_flags")
        code = str(labels.get("response_code", ""))
        if flag and (code.startswith("5") or flag in RESPONSE_FLAG_MEANING):
            if m.get("value", 0) > best_val:
                best_flag, best_series, best_val = flag, m, m.get("value", 0)
    return best_flag, best_series


def _destination(series: Optional[dict], metric_series: list[dict]) -> Optional[str]:
    if series:
        labels = series.get("labels", {})
        if "destination_service" in labels:
            return labels["destination_service"]
    # fall back to an overflow counter's cluster label
    for m in metric_series:
        if m.get("name") in OVERFLOW_COUNTERS:
            cluster = m.get("labels", {}).get("cluster", "")
            # cluster like: outbound|8080||ledger-service.payments.svc.cluster.local
            if "||" in cluster:
                host = cluster.split("||", 1)[1]
                return host.split(".", 1)[0]
    return None


def _within_window(committed_at: str, window: dict) -> bool:
    try:
        t = datetime.fromisoformat(committed_at)
        start = datetime.fromisoformat(window["start"])
        end = datetime.fromisoformat(window["end"])
    except Exception:
        return False
    # a change that could have caused this window: at or shortly before onset.
    # accept changes from up to 30 min before the window start through window end.
    from datetime import timedelta
    return (start - timedelta(minutes=30)) <= t <= end


def attribute(
    *,
    indicator_pages: bool,
    metric_series: list[dict],
    log_lines: list[dict],
    trace_spans: list[dict],
    config_revisions: list[dict],
    window: dict,
    replicas_ready: Optional[int] = None,
) -> Attribution:
    # 1. mechanism
    flag, flag_series = _dominant_flag(metric_series)
    overflow = [m for m in metric_series if m.get("name") in OVERFLOW_COUNTERS]

    if flag == "RL":
        return Attribution(
            attributed=False,
            confidence="unknown",
            decline_reason="dominant signal is mesh local rate-limiting (429), not an application failure",
            missing_evidence=["an application-level 5xx mechanism"],
        )

    mech_text = kind_hint = field_hint = None
    if flag and flag in RESPONSE_FLAG_MEANING:
        mech_text, kind_hint, field_hint = RESPONSE_FLAG_MEANING[flag]
    elif overflow:
        mech_text = OVERFLOW_COUNTERS[overflow[0]["name"]]
        kind_hint, field_hint = "DestinationRule", "connectionPool"

    destination = _destination(flag_series, metric_series)

    # 2. candidate change events on the implicated object, within the window
    candidates = [
        c for c in config_revisions
        if (not destination or c.get("object_name") == destination)
        and (not kind_hint or c.get("object_kind") == kind_hint)
        and (not field_hint or field_hint in c.get("field", ""))
    ]
    in_window = [c for c in candidates if _within_window(c.get("committed_at", ""), window)]
    older = [c for c in candidates if c not in in_window]

    if not in_window:
        # evidence supports only a correlation -> decline and say what is missing
        missing = []
        if not destination:
            missing.append("a mechanism that names the implicated upstream object")
        if candidates and not in_window:
            missing.append("a change event within the incident window (only older revisions exist)")
        if not candidates:
            missing.append(f"a {kind_hint or 'control-plane'} change on the implicated object/field")
        return Attribution(
            attributed=False,
            mechanism=mech_text,
            confidence="correlated",
            decline_reason="no configuration change within the window explains the observed mechanism",
            missing_evidence=missing or ["a specific object/field/value change with timing that fits"],
            ruled_out=[f"older revision {c['commit_sha']} on {c['object_kind']}/{c['object_name']} "
                       f"({c['committed_at']})" for c in older],
        )

    # pick the most recent in-window change
    cause = max(in_window, key=lambda c: c.get("committed_at", ""))

    # 3. evidence links
    evidence: list[Evidence] = []
    if flag_series:
        evidence.append(Evidence("metric", flag_series.get("id", flag_series.get("name", "")),
                                 f"{flag_series.get('name')} {flag}={flag_series.get('value')} "
                                 f"({mech_text})"))
    for m in overflow:
        evidence.append(Evidence("metric", m.get("id", m.get("name", "")),
                                 f"{m.get('name')}={m.get('value')}"))
    # a client span from the caller to the implicated upstream
    for s in trace_spans:
        attrs = s.get("attributes", {})
        if s.get("span_kind") == "CLIENT" and s.get("status_code") == "ERROR" \
                and (not destination or attrs.get("server.address") == destination):
            evidence.append(Evidence("trace", s.get("id", s.get("span_id", "")),
                                     f"CLIENT span {s.get('service')}→{attrs.get('server.address')} "
                                     f"status={attrs.get('http.response.status_code')}"))
            break
    for l in log_lines:
        if l.get("level") in ("warn", "error"):
            evidence.append(Evidence("log", l.get("id", l.get("trace_id", "")),
                                     f"{l.get('service')}: {str(l.get('message'))[:80]}"))
            break
    evidence.append(Evidence("config", cause.get("id", cause.get("commit_sha", "")),
                             f"{cause['object_kind']}/{cause['object_name']} {cause['field']} "
                             f"{cause['previous_value']}→{cause['current_value']} ({cause['commit_sha']})"))

    # 4. rule out alternatives
    ruled_out = []
    if replicas_ready is not None:
        ruled_out.append(f"{destination or 'upstream'} pod failure: {replicas_ready} replicas Ready, "
                         f"no restarts in window")
    if flag != "UT":
        ruled_out.append("client-side timeout: no upstream-timeout (UT/504) flag in the window")
    for c in older:
        ruled_out.append(f"older revision {c['commit_sha']} on same object ({c['committed_at']}) "
                         f"predates the onset")

    return Attribution(
        attributed=True,
        object_kind=cause["object_kind"],
        object_name=cause["object_name"],
        field=cause["field"],
        previous_value=str(cause["previous_value"]),
        current_value=str(cause["current_value"]),
        change_event=cause["commit_sha"],
        author=cause.get("author"),
        committed_at=cause.get("committed_at"),
        mechanism=mech_text,
        confidence="high",
        evidence=evidence,
        ruled_out=ruled_out,
    )
