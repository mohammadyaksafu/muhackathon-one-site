"""R3 - Blast radius, internal-vs-user-visible amplification, and severity.

Severity comes from measured user-visible impact and the burn rate, never from
how loudly a service logged. A single failing edge path outranks a loud internal
batch job. Report count alone must not determine severity.
"""
from __future__ import annotations

from typing import Optional

from .models import Attribution, BlastRadius, Indicator, RequestObs


def _pod_failure(metric_series: list[dict]) -> Optional[dict]:
    """Detect a single-replica failure: a pod not ready / restarting while the
    deployment is only partly degraded."""
    ready = next((m for m in metric_series if m["name"] == "kube_deployment_status_replicas_ready"), None)
    spec = next((m for m in metric_series if m["name"] == "kube_deployment_spec_replicas"), None)
    pod_ready = [m for m in metric_series if m["name"] == "kube_pod_status_ready"]
    restarts = [m for m in metric_series if m["name"] == "kube_pod_container_status_restarts_total"]
    degraded = ready and spec and ready["value"] < spec["value"]
    bad_pod = None
    for m in pod_ready:
        if m["value"] == 0:
            bad_pod = m["labels"].get("pod")
    if not bad_pod:
        for m in restarts:
            if m["value"] and m["value"] > 0:
                bad_pod = m["labels"].get("pod")
    if degraded or bad_pod:
        return {
            "pod": bad_pod,
            "ready": ready["value"] if ready else None,
            "spec": spec["value"] if spec else None,
        }
    return None


def assess(
    *,
    indicator: Indicator,
    requests: list[RequestObs],
    metric_series: list[dict],
    attribution: Attribution,
) -> BlastRadius:
    # affected set from edge-path error requests (after exclusions already applied in indicator)
    edge_err = [r for r in requests
                if r.outcome == "error" and not r.is_canary and not r.mesh_rejected and r.attempt_number == 1]
    affected_services = sorted({r.service for r in edge_err})
    affected_routes = sorted({r.route for r in edge_err})

    # internal vs user-visible amplification: failed *retried* attempts per unique
    # failed request. Only the retried-attempt exclusion counts here — a canary or
    # rate-limit gap is NOT retry amplification.
    amp: Optional[float] = None
    counters: dict[str, int] = {}
    internal_rate: Optional[float] = None
    retried_failed = next((e.removed_errors for e in indicator.exclusions if e.id == "retried-attempt"), 0)
    if indicator.user_errors > 0 and retried_failed > 0:
        failed_attempts = indicator.user_errors + retried_failed
        amp = round(failed_attempts / indicator.user_errors, 2)
        counters = {
            "failed_attempts": failed_attempts,
            "user_visible_failed_requests": indicator.user_errors,
            "retried_failed_attempts": retried_failed,
        }
        # internal attempt-level error rate includes retries in the denominator
        internal_rate = round(failed_attempts / (indicator.user_total + retried_failed), 6)

    pod = _pod_failure(metric_series)

    # severity decision (impact + burn, not loudness)
    if indicator.pages and indicator.user_errors > 0:
        sev, reason = "SEV-1", (
            f"user-visible failures burning {indicator.burn_rate}x, above the "
            f"{indicator.page_threshold}x page threshold"
        )
    elif pod and pod.get("pod"):
        sev, reason = "SEV-2", (
            f"degradation confined to one replica ({pod['pod']}); "
            f"{pod.get('ready')} of {pod.get('spec')} ready; no budget burn "
            f"(user-visible {indicator.user_error_rate:.3%})"
        )
    elif not indicator.pages and any(e.removed_errors for e in indicator.exclusions):
        subset = ", ".join(f"{e.id} ({e.removed_errors} errors)"
                           for e in indicator.exclusions if e.removed_errors)
        sev, reason = "SEV-2", (
            f"degradation confined to an excluded subset [{subset}]; "
            f"user-visible rate {indicator.user_error_rate:.3%} is within objective"
        )
    elif attribution.attributed and indicator.user_errors == 0:
        sev, reason = "SEV-3", "configuration/health anomaly with no measured user-visible impact"
    elif not attribution.attributed:
        sev, reason = "UNATTRIBUTED", "an anomaly was detected but the evidence does not support a specific cause"
    else:
        sev, reason = "SEV-3", "anomaly with limited measured user-visible impact"

    return BlastRadius(
        affected_services=affected_services,
        affected_routes=affected_routes,
        user_visible_count=indicator.user_total,
        user_visible_error_rate=indicator.user_error_rate,
        internal_error_rate=internal_rate,
        amplification_factor=amp,
        amplification_counters=counters,
        severity=sev,
        severity_reason=reason,
    )
