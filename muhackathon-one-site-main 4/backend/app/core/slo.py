"""R1 - Compute the service level indicator honestly, and say what was excluded.

The indicator is the ratio of successful user-visible requests to total
user-visible requests at the edge, with three configurable exclusions applied:
canary routes, mesh local-rate-limit rejections, and retried attempts of an
already-failed request. Exclusion rules come from configuration (Strategy +
Specification), never from constants in code.
"""
from __future__ import annotations

from typing import Callable

from .models import ExclusionResult, Indicator, RequestObs

# A matcher is a predicate over a request. Built from config at the boundary.
Matcher = Callable[[RequestObs], bool]


def build_matchers(exclusion_cfg: list[dict]) -> dict[str, Matcher]:
    """Translate the config's exclusion specs into predicates.

    Supported match keys (extend here, not in callers):
      is_canary: true            -> request flagged canary
      mesh_rejected: true        -> rejected by the mesh local rate limiter
      attempt_number_gt: 1       -> a retried attempt
    """
    matchers: dict[str, Matcher] = {}
    for rule in exclusion_cfg:
        if not rule.get("enabled", True):
            continue
        spec = rule.get("match", {})
        matchers[rule["id"]] = _spec_to_matcher(spec)
    return matchers


def _spec_to_matcher(spec: dict) -> Matcher:
    def match(r: RequestObs) -> bool:
        if spec.get("is_canary") and not r.is_canary:
            return False
        if spec.get("mesh_rejected") and not r.mesh_rejected:
            return False
        if "attempt_number_gt" in spec and not (r.attempt_number > spec["attempt_number_gt"]):
            return False
        # all declared conditions held
        return True
    return match


def _is_error(r: RequestObs) -> bool:
    return r.outcome == "error"


def compute_indicator(
    requests: list[RequestObs],
    *,
    service: str,
    objective: float,
    exclusion_cfg: list[dict],
    page_threshold: float,
    edge_services: set[str] | None = None,
    window_note: str = "",
) -> Indicator:
    """Compute the honest edge indicator with exclusions shown.

    Only requests on the edge request path count toward the user-visible
    indicator (settlement-service / notification-service are off it).
    """
    if edge_services is not None:
        edge_reqs = [r for r in requests if r.service in edge_services]
    else:
        edge_reqs = list(requests)

    raw_total = len(edge_reqs)
    raw_errors = sum(1 for r in edge_reqs if _is_error(r))

    matchers = build_matchers(exclusion_cfg)

    # A request is excluded if ANY enabled rule matches it.
    def excluded_by(r: RequestObs) -> list[str]:
        return [rid for rid, m in matchers.items() if m(r)]

    kept: list[RequestObs] = []
    excl_counts: dict[str, int] = {rid: 0 for rid in matchers}
    excl_err_counts: dict[str, int] = {rid: 0 for rid in matchers}
    for r in edge_reqs:
        hits = excluded_by(r)
        if hits:
            for rid in hits:
                excl_counts[rid] += 1
                if _is_error(r):
                    excl_err_counts[rid] += 1
        else:
            kept.append(r)

    user_total = len(kept)
    user_errors = sum(1 for r in kept if _is_error(r))
    user_rate = user_errors / user_total if user_total else 0.0
    raw_rate = raw_errors / raw_total if raw_total else 0.0

    burn = user_rate / (1 - objective) if objective < 1 else 0.0
    budget_consumed = user_rate / (1 - objective) if objective < 1 else 0.0  # fraction-of-correct-rate

    # Indicator WITHOUT each exclusion (apply all the others), so a reviewer
    # can see the consequence of disagreeing with one rule.
    without: dict[str, float] = {}
    for rid in matchers:
        others = {k: m for k, m in matchers.items() if k != rid}
        sub = [r for r in edge_reqs if not any(m(r) for m in others.values())]
        if sub:
            without[rid] = sum(1 for r in sub if _is_error(r)) / len(sub)
        else:
            without[rid] = 0.0

    exclusions = [
        ExclusionResult(id=rid, removed=excl_counts[rid], removed_errors=excl_err_counts[rid])
        for rid in matchers
    ]

    return Indicator(
        service=service,
        objective=objective,
        raw_total=raw_total,
        raw_errors=raw_errors,
        raw_error_rate=round(raw_rate, 6),
        user_total=user_total,
        user_errors=user_errors,
        user_error_rate=round(user_rate, 6),
        burn_rate=round(burn, 3),
        budget_consumed_fraction=round(budget_consumed, 6),
        exclusions=exclusions,
        without_exclusion={k: round(v, 6) for k, v in without.items()},
        page_threshold=page_threshold,
        pages=burn >= page_threshold,
        window_note=window_note,
    )
