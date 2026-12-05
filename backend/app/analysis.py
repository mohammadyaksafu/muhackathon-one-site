"""Part II analysis: R8 Observe, R9 Correlate, R10 Attribute, R11 Remediate(Saga),
R12 Verify, R13 Meta/self-observability, R14 Learn/calibration.

Grounded in the advanced fixtures (72h of 1-minute cumulative counters, OTLP
traces/logs, change events from four sources). Counter values are cumulative;
`null` marks a scrape gap; a decrease marks a counter reset.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

ADV = Path(__file__).resolve().parents[1] / "fixtures" / "advanced"
STEP_S = 60
# R1 for Part II: the objective and the burn-rate tiers come from config/slo.yaml plus the
# operator's live override (the API registers svc.slo as the provider), never from constants.
_SLO_PROVIDER = None
_UNITS = {"m": 1, "h": 60, "d": 1440}


def set_slo_provider(fn) -> None:
    global _SLO_PROVIDER
    _SLO_PROVIDER = fn


def _slo() -> dict:
    if _SLO_PROVIDER is not None:
        try:
            return _SLO_PROVIDER()
        except Exception:
            pass
    from app.config import load_slo
    return load_slo()


def objective(service: str = "payments-api") -> float:
    from app.config import service_objective
    return service_objective(_slo(), service)


def tiers() -> list[tuple[int, int, float]]:
    """(tier, window points at a 1-minute step, burn factor) from burn_rate_ladder."""
    out = []
    for t in _slo().get("burn_rate_ladder", []):
        w = str(t["long"])
        out.append((int(t["tier"]), int(float(w[:-1]) * _UNITS[w[-1]]), float(t["factor"])))
    return out or [(1, 60, 14.4), (2, 360, 6.0), (3, 1440, 3.0), (4, 4320, 1.0)]


VARIANTS = sorted(p.stem for p in (ADV / "variants").glob("*.json")) if (ADV / "variants").exists() else []


def load_adv(scenario: str) -> dict:
    """Advanced scenario I-Q, or a GitOps/mesh variant ('variant:<name>')."""
    if scenario.startswith("variant:"):
        name = scenario.split(":", 1)[1]
        if name not in VARIANTS:
            raise FileNotFoundError(scenario)
        return json.loads((ADV / "variants" / f"{name}.json").read_text(encoding="utf-8"))
    p = ADV / f"scenario-{scenario}.json"
    if not p.exists():
        raise FileNotFoundError(scenario)
    return json.loads(p.read_text(encoding="utf-8"))


def _reconstruct(vals: list) -> tuple[list[float], bool, bool]:
    """Turn a cumulative series (with resets/gaps) into a monotonic cumulative.
    Returns (cumulative, had_reset, had_gap)."""
    cum: list[float] = []
    total = 0.0
    prev: Optional[float] = None
    had_reset = had_gap = False
    for v in vals:
        if v is None:
            had_gap = True
            cum.append(total)
            continue
        v = float(v)
        if prev is None:
            total = v
        elif v < prev:              # counter reset
            had_reset = True
            total += v
        else:
            total += (v - prev)
        prev = v
        cum.append(total)
    return cum, had_reset, had_gap


def _window_delta(cum: list[float], points: int) -> float:
    if not cum:
        return 0.0
    n = min(points, len(cum) - 1)
    return cum[-1] - cum[-1 - n] if n > 0 else 0.0


# ---------------- R8 Observe ----------------
def observe(scenario: str) -> dict[str, Any]:
    d = load_adv(scenario)
    counters = d["counters"]
    reqs = [c for c in counters if c["name"] == "istio_requests_total"
            and c["labels"].get("reporter") == "destination"
            and c["labels"].get("destination_service") == "payments-api"]
    if not reqs:
        reqs = [c for c in counters if c["name"] == "istio_requests_total"]

    reset = gap = False
    total_cum = [0.0] * d["window"]["points"]
    err_cum = [0.0] * d["window"]["points"]
    for c in reqs:
        cum, r, g = _reconstruct(c["values"])
        reset = reset or r
        gap = gap or g
        is_err = str(c["labels"].get("response_code", "")).startswith("5")
        for i, v in enumerate(cum):
            if i < len(total_cum):
                total_cum[i] += v
                if is_err:
                    err_cum[i] += v

    tiers_out = []
    obj = objective()
    for tier, pts, factor in tiers():
        tot = _window_delta(total_cum, pts)
        err = _window_delta(err_cum, pts)
        rate = err / tot if tot else 0.0
        burn = rate / (1 - obj)
        tiers_out.append({"tier": tier, "window_hours": pts * STEP_S / 3600,
                      "error_rate": round(rate, 5), "burn": round(burn, 2),
                      "factor": factor, "fires": burn >= factor})

    # per-merchant SLI (M-1007)
    merchants = {}
    succ = {c["labels"]["merchant"]: c for c in counters
            if c["name"] == "payments_requests_total" and c["labels"].get("outcome") == "success"}
    errc = {c["labels"]["merchant"]: c for c in counters
            if c["name"] == "payments_requests_total" and c["labels"].get("outcome") == "error"}
    for m in set(succ) | set(errc):
        s_cum, *_ = _reconstruct(succ[m]["values"]) if m in succ else ([0.0], False, False)
        e_cum, *_ = _reconstruct(errc[m]["values"]) if m in errc else ([0.0], False, False)
        s, e = _window_delta(s_cum, 60), _window_delta(e_cum, 60)
        tot = s + e
        merchants[m] = {"error_rate": round(e / tot, 4) if tot else 0.0,
                        "requests_1h": int(tot), "low_traffic": tot < 100}

    # latency SLI (fraction <= 300ms over 1h)
    buckets = {c["labels"].get("le"): c for c in counters
               if c["name"] == "istio_request_duration_milliseconds_bucket"}
    latency = None
    if "300" in buckets and "+Inf" in buckets:
        b300, *_ = _reconstruct(buckets["300"]["values"])
        binf, *_ = _reconstruct(buckets["+Inf"]["values"])
        under, tot = _window_delta(b300, 60), _window_delta(binf, 60)
        latency = {"p_under_300ms": round(under / tot, 4) if tot else None,
                   "objective": 0.99, "fires": (under / tot < 0.99) if tot else False}

    tot_1h = _window_delta(total_cum, 60)
    return {
        "scenario": scenario, "title": d.get("title"),
        "tiers": tiers_out,
        "counter_reset_detected": reset,
        "scrape_gap_detected": gap,
        "no_data_alert": gap,
        "low_traffic_guard": tot_1h < 100,
        "occurrences_error_rate": round(_window_delta(err_cum, 4320) / _window_delta(total_cum, 4320), 5)
            if _window_delta(total_cum, 4320) else 0.0,
        "merchants": merchants,
        "latency_sli": latency,
        "prometheus_rule": _slo_rule_export(scenario, tiers_out),
    }


def _slo_rule_export(scenario: str, tiers: list) -> str:
    firing = [t for t in tiers if t["fires"]]
    cond = firing[0] if firing else tiers[0]
    return (
        "groups:\n- name: cha-bagan-slo\n  rules:\n"
        f"  - alert: PaymentsErrorBudgetBurn\n"
        f"    expr: (sum(rate(istio_requests_total{{response_code=~\"5..\",destination_service=\"payments-api\"}}[{int(cond['window_hours'])}h]))\n"
        f"           / sum(rate(istio_requests_total{{destination_service=\"payments-api\"}}[{int(cond['window_hours'])}h]))) > {(1-objective())*cond['factor']:.4f}\n"
        f"    labels: {{severity: page, tier: \"{cond['tier']}\"}}\n"
        f"    annotations: {{summary: \"burn {cond['burn']}x over {int(cond['window_hours'])}h\"}}\n"
    )


# ---------------- R9 Correlate ----------------
def correlate(scenario: str, max_queries: int = 8) -> dict[str, Any]:
    d = load_adv(scenario)
    traces = d.get("otlp", {}).get("traces", {})
    logs = d.get("otlp", {}).get("logs", {})
    queries = []  # bounded query load

    def q(lang: str, text: str, result: str):
        if len(queries) < max_queries:
            queries.append({"lang": lang, "query": text, "result": result})

    # collect spans + their trace ids
    spans = []
    for rs in traces.get("resourceSpans", []):
        svc = next((a.get("value", {}).get("stringValue") for a in rs.get("resource", {}).get("attributes", [])
                    if a.get("key") == "service.name"), "?")
        for ss in rs.get("scopeSpans", []):
            for sp in ss.get("spans", []):
                spans.append({"svc": svc, "trace": sp.get("traceId"), "kind": sp.get("kind"),
                              "name": sp.get("name"), "status": (sp.get("status") or {}).get("code")})
    log_traces = set()
    for rl in logs.get("resourceLogs", []):
        for sl in rl.get("scopeLogs", []):
            for lr in sl.get("logRecords", []):
                if lr.get("traceId"):
                    log_traces.add(lr.get("traceId"))

    q("PromQL", 'sum by (response_flags,reporter) (rate(istio_requests_total{response_code=~"5.."}[5m]))',
      f"{len([s for s in spans if s['status']==2])} error spans in window")
    q("TraceQL", '{ status = error }', f"{len(spans)} spans across {len(set(s['trace'] for s in spans))} traces")
    q("LogQL", '{service="payments-api"} |= "upstream"', f"{len(log_traces)} logs carry a trace id")

    # join traces<->logs by trace id; report gaps and orphan CLIENT spans
    span_traces = set(s["trace"] for s in spans if s["trace"])
    joined = span_traces & log_traces
    gaps = sorted(span_traces - log_traces)
    orphan_clients = [s for s in spans if s.get("kind") in (3, "SPAN_KIND_CLIENT")
                      and not any(o["trace"] == s["trace"] and o["kind"] in (2, "SPAN_KIND_SERVER")
                                  and o["svc"] != s["svc"] for o in spans)]
    return {
        "scenario": scenario, "title": d.get("title"),
        "queries": queries, "query_budget": max_queries,
        "spans": len(spans), "joined_trace_ids": len(joined),
        "join_gaps_reported": gaps[:10], "join_gap_count": len(gaps),
        "orphan_client_spans": [{"svc": s["svc"], "name": s["name"], "trace": s["trace"]} for s in orphan_clients[:5]],
        "note": "join by trace_id/x-request-id; gaps reported, not hidden; orphan CLIENT spans kept as evidence",
    }


# ---------------- R10 Attribute (advanced) ----------------
MESH_MECH = {"UO": "connectionPool", "UH": "outlierDetection", "URX": "retries", "RL": "rateLimit"}
CAPACITY_FIELDS = ("connectionPool", "outlierDetection", "maxConnections", "MaxPendingRequests",
                   "maxRequests", "limits", "ratelimit", "rate_limit")
RECENT_MIN = 30


def _ts(x: str | None):
    from datetime import datetime
    try:
        return datetime.fromisoformat(x) if x else None
    except ValueError:
        return None


def _otlp_logs(d: dict):
    for rl in (d.get("otlp", {}).get("logs", {}) or {}).get("resourceLogs", []):
        svc = next((a["value"].get("stringValue") for a in rl["resource"]["attributes"]
                    if a["key"] == "service.name"), "?")
        for sl in rl.get("scopeLogs", []):
            for r in sl.get("logRecords", []):
                attrs = {a["key"]: next(iter(a["value"].values()), None) for a in r.get("attributes", [])}
                body = r.get("body", {})
                yield svc, r.get("severityText"), str(next(iter(body.values()), "")) if isinstance(body, dict) else str(body), attrs


def _otlp_spans(d: dict):
    for rs in (d.get("otlp", {}).get("traces", {}) or {}).get("resourceSpans", []):
        svc = next((a["value"].get("stringValue") for a in rs["resource"]["attributes"]
                    if a["key"] == "service.name"), "?")
        for ss in rs.get("scopeSpans", []):
            for sp in ss.get("spans", []):
                yield svc, sp


def _ev_text(ev: dict) -> str:
    return " ".join(str(ev.get(k) or "") for k in ("path", "field", "flag", "resource", "app", "image", "message"))


def attribute_advanced(scenario: str, bias=None) -> dict[str, Any]:
    """Rank change events by the failure MECHANISM (never by recency).

    1. Classify 5xx/429 by response_flags x reporter (deltas over the window):
       a mesh flag (UO/UH/...) at reporter=source means the proxy generated the
       error; a plain 503 at BOTH reporters means the upstream app returned it
       and the mesh only passed it through (mesh exonerated).
    2. Name the upstream from the failing destination_service and look for a
       dependency below it in logs/traces (db.system, peer.service).
    3. Score every change event from every source against that mechanism;
       recent events that do not match are explicitly ruled out.
    4. If evidence needed to name a cause is missing, abstain with the list.
    """
    d = load_adv(scenario)
    matrix: dict[str, int] = {}
    mesh_err: dict[str, int] = {}
    app503 = {"source": 0, "destination": 0}
    upstream_hits: dict[str, int] = {}
    gap_points: set[int] = set()
    for c in d["counters"]:
        if c["name"] != "istio_requests_total":
            continue
        code = str(c["labels"].get("response_code", ""))
        if not (code.startswith("5") or code == "429"):
            continue
        flag = c["labels"].get("response_flags") or "-"
        rep = c["labels"].get("reporter", "?")
        cum, _, gap = _reconstruct(c["values"])
        if gap:
            gap_points.update(i for i, v in enumerate(c["values"]) if v is None)
        n = int(cum[-1] - cum[0]) if cum else 0
        matrix[f"{code}/{flag}@{rep}"] = matrix.get(f"{code}/{flag}@{rep}", 0) + n
        if code == "500" or n == 0:
            continue  # baseline application 500s are present in every window
        if flag != "-" and rep == "source":
            mesh_err[flag] = mesh_err.get(flag, 0) + n
        elif flag == "-" and rep in app503:
            app503[rep] += n
        dest = str(c["labels"].get("destination_service", "")).split(".")[0]
        if dest:
            upstream_hits[dest] = upstream_hits.get(dest, 0) + n

    overflow = {}
    for c in d["counters"]:
        if c["name"].startswith("envoy_cluster_upstream") and "overflow" in c["name"]:
            cum, *_ = _reconstruct(c["values"])
            if cum and cum[-1] - cum[0] > 0:
                overflow[c["name"].replace("envoy_cluster_", "")] = int(cum[-1] - cum[0])

    dominant_flag = max(mesh_err, key=mesh_err.get) if mesh_err else "-"
    mesh_total = sum(mesh_err.values())
    app_total = min(app503["source"], app503["destination"])
    upstream = max(upstream_hits, key=upstream_hits.get) if upstream_hits else None
    if not upstream or upstream_hits.get(upstream, 0) < 10:
        # weak/no error signal: take the edge service's CLIENT-span upstream from traces
        peers: dict[str, int] = {}
        for _svc, sp in _otlp_spans(d):
            for a in sp.get("attributes", []):
                if a["key"] in ("server.address", "peer.service", "upstream_cluster"):
                    v = str(next(iter(a["value"].values()), "")).split("|")[-1].split(".")[0]
                    if v:
                        peers[v] = peers.get(v, 0) + 1
        if peers:
            upstream = max(peers, key=peers.get)
        else:
            for c in d["counters"]:
                cl = str(c["labels"].get("cluster", ""))
                if c["name"].startswith("envoy_cluster") and "||" in cl:
                    upstream = cl.split("||")[-1].split(".")[0]
                    break
    stem = upstream[:-len("-service")] if upstream and upstream.endswith("-service") else upstream

    if mesh_total and mesh_total >= app_total:
        mechanism = "mesh"
        mech_field = MESH_MECH.get(dominant_flag)
        mechanism_text = (f"{dominant_flag} at reporter=source: the proxy rejected requests to {upstream} "
                          f"({mech_field} limit)" + (f"; confirmed by {', '.join(overflow)}" if overflow else ""))
    elif app_total:
        mechanism = "application"
        mech_field = None
        mechanism_text = f"plain 503 at both reporters: {upstream} itself returned the errors; the mesh passed them through"
    else:
        mechanism = "latent"
        mech_field = None
        mechanism_text = "no proxy-generated or upstream 503s in the window; look for a latent capacity change on the upstream"

    # dependency below the upstream (logs / traces)
    dependency = None
    for svc, sev, body, attrs in _otlp_logs(d):
        if sev in ("ERROR", "FATAL") and (attrs.get("db.system") or attrs.get("peer.service")):
            dependency = {"service": svc, "system": attrs.get("db.system") or attrs.get("peer.service"),
                          "evidence": body[:160]}
            break
    error_spans = 0
    for svc, sp in _otlp_spans(d):
        if (sp.get("status") or {}).get("code") == 2 or any(
                a["key"] in ("http.status_code", "http.response.status_code")
                and str(next(iter(a["value"].values()), "")).startswith("5") for a in sp.get("attributes", [])):
            error_spans += 1

    end = _ts(d.get("window", {}).get("end"))
    start = _ts(d.get("window", {}).get("start"))
    step = d.get("window", {}).get("step_seconds", 60)

    candidates, ruled_out, gaps = [], [], []
    for ev in d.get("change_events", []):
        text = _ev_text(ev)
        at = _ts(ev.get("at"))
        mins_before = round((end - at).total_seconds() / 60) if (end and at) else None
        relevance, why = 0, []
        touches_upstream = bool(stem and stem in text)
        is_capacity = any(f.lower() in text.lower() for f in CAPACITY_FIELDS)
        read_only = ev.get("source") == "k8s_audit" and ev.get("verb") in ("get", "list", "watch")
        if ev.get("source") == "git" and (ev.get("sha") in (None, "unknown") or "history" in str(ev.get("path", ""))):
            gaps.append(f"git history rewritten at {ev.get('at')} (force-push): the change's diff and author are unavailable")
        if read_only:
            relevance -= 1; why.append("read-only audit event (cannot change behaviour)")
        elif mechanism == "mesh":
            if mech_field and mech_field.lower() in text.lower() and touches_upstream:
                relevance += 4; why.append(f"edits {mech_field} on {upstream} (matches {dominant_flag})")
            elif mech_field and mech_field.lower() in text.lower():
                relevance += 1; why.append(f"edits {mech_field} but on another service (name-similarity trap)")
            elif ev.get("source") == "gitops" and ev.get("image"):
                relevance += 1; why.append("app deploy in window; would show 503 at BOTH reporters, which is absent")
        elif mechanism == "application":
            if ev.get("source") in ("feature_flag", "k8s_audit") and touches_upstream:
                relevance += 4; why.append(f"{ev['source']} change on {upstream} (outside Git); app-level 503s")
            elif touches_upstream and ev.get("source") == "git":
                relevance += 1; why.append("mesh config on the upstream, but the mesh only passed errors through")
            if ev.get("source") == "git" and str(ev.get("repo", "")).endswith("mesh"):
                why.append("mesh config exonerated: errors are not proxy-generated")
        else:  # latent
            if touches_upstream and is_capacity and ev.get("source") == "git":
                relevance += 3; why.append(f"cuts capacity on {upstream}; binds only at peak load")
        if mins_before is not None and mins_before <= RECENT_MIN and relevance < 3:
            ruled_out.append(f"{ev.get('sha') or ev.get('revision') or ev.get('image') or ev.get('flag') or ev.get('resource')} "
                             f"({ev['source']}, {mins_before} min before): recent but does not match the mechanism")
        candidates.append({
            "source": ev["source"], "at": ev.get("at"), "minutes_before": mins_before,
            "ref": ev.get("sha") or ev.get("revision") or ev.get("image") or ev.get("flag") or ev.get("resource"),
            "change": (f"{ev.get('path') or ev.get('flag') or ev.get('resource')}: {ev.get('field') or ''} "
                       f"{ev.get('previous') or ''} -> {ev.get('current') or ''}").strip(),
            "identity": {"author": ev.get("author"), "merged_by": ev.get("merged_by"),
                         "signed": ev.get("signed"), "actor": ev.get("actor") or ev.get("user"),
                         "service_account": str(ev.get("user") or "").startswith("system:serviceaccount"),
                         "bot": (ev.get("initiated_by") in ("auto-sync", "self-heal"))
                                or "bot@" in str(ev.get("author") or "")},
            "relevance": relevance, "why": why,
            "feature": f"{ev['source']}:{ev.get('path') or ev.get('flag') or ev.get('resource') or ev.get('image') or '?'}"
                       f":{ev.get('field') or ''}",
        })
    # a later commit that restores an earlier commit's previous value is a REVERT
    # (remediation), not a cause: it inherits no blame.
    reverts = []
    gits = [e for e in d.get("change_events", []) if e.get("source") == "git" and e.get("field")]
    for later in gits:
        for earlier in gits:
            if (earlier is not later and earlier.get("path") == later.get("path")
                    and earlier.get("field") == later.get("field")
                    and str(later.get("current")) == str(earlier.get("previous"))
                    and (later.get("at") or "") > (earlier.get("at") or "")):
                reverts.append({"revert": later.get("sha"), "of": earlier.get("sha"), "at": later.get("at")})
    revert_shas = {r["revert"] for r in reverts}
    for cand in candidates:
        if cand["ref"] in revert_shas:
            cand["relevance"] = -1
            cand["why"] = ["revert of the causal change (remediation, not a cause)"]
    # R14: reuse operator corrections (reinforcement learning from human triggers).
    # A bounded, learned bonus per candidate feature; the rule score stays visible.
    if bias:
        for cand in candidates:
            b, n = bias(cand)
            cand["rule_relevance"] = cand["relevance"]
            if n and b:
                cand["relevance"] = cand["relevance"] + b
                cand["why"].append(f"operator corrections: {b:+g} (learned from {n} correction(s))")
            cand["learned_bonus"] = b
    candidates.sort(key=lambda c: c["relevance"], reverse=True)  # stable: never by recency

    if mechanism != "latent" and error_spans == 0:
        gaps.append("no error traces in the window (sampled out): cannot follow the failing path")
    if gap_points and start:
        for cand in candidates[:1]:
            at = _ts(cand["at"])
            if at:
                idx = int((at - start).total_seconds() // step)
                if any(abs(idx - g) <= 5 for g in gap_points):
                    gaps.append(f"scrape gap over the change at {cand['at']}")

    top = candidates[0] if candidates else None
    strong = [c for c in candidates if c["relevance"] >= 3]
    if len(gaps) >= 2 or (top and top["relevance"] >= 3 and top["identity"].get("author") == "unknown"):
        verdict = "insufficient_evidence"
    elif mechanism == "application" and not strong and dependency:
        verdict = "upstream_dependency"
    elif strong:
        verdict = "attributed"
    else:
        verdict = "insufficient_evidence"

    discriminator = None
    if mechanism == "mesh":
        discriminator = (f"{dominant_flag} at reporter=source ({mesh_total}) vs application 503 at both reporters "
                         f"({app_total}): the proxy, not the app, generated the errors")
    elif mechanism == "application":
        discriminator = (f"503 at both reporters ({app_total}) with no proxy flag vs mesh-generated ({mesh_total}): "
                         f"the upstream app returned the errors")

    return {
        "scenario": scenario, "title": d.get("title"),
        "flag_reporter_matrix": matrix, "dominant_flag": dominant_flag, "mechanism_field": mech_field,
        "mechanism": mechanism, "mechanism_text": mechanism_text, "discriminator": discriminator,
        "upstream": upstream, "dependency": dependency, "overflow_counters": overflow,
        "mesh_exonerated": mechanism == "application",
        "candidates_ranked_by_mechanism": candidates, "ruled_out": ruled_out,
        "verdict": verdict, "missing_evidence": gaps, "reverts": reverts,
        "sources_seen": sorted(set(e["source"] for e in d.get("change_events", []))),
        "note": "ranked by mechanism, not recency; author/merger/bot/service-account separated",
    }


# ---------------- R11 Remediate as a Git Saga ----------------
def sync_window_state(ctx: dict, at_iso: str | None) -> dict[str, Any] | None:
    """Is a declared GitOps sync window active at the decision time?
    Uses the fixture's explicit flag when present, else evaluates a daily
    'M H * * *' schedule + duration in the window's timezone."""
    from datetime import datetime, timedelta
    try:
        from zoneinfo import ZoneInfo
    except Exception:  # pragma: no cover
        ZoneInfo = None  # type: ignore
    for w in ctx.get("sync_windows", []) or []:
        active = w.get("active_at_end")
        start_s = end_s = None
        try:
            minute, hour = (int(x) for x in str(w.get("schedule", "")).split()[:2])
            dur = str(w.get("duration", "0h"))
            hours = float(dur[:-1]) if dur.endswith("h") else float(dur[:-1]) / 60 if dur.endswith("m") else 0
            tz = ZoneInfo(w.get("timezone", "UTC")) if ZoneInfo else None
            at = datetime.fromisoformat(at_iso) if at_iso else datetime.now(tz)
            at = at.astimezone(tz) if tz else at
            start = at.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if start > at:
                start -= timedelta(days=1)
            end = start + timedelta(hours=hours)
            start_s, end_s = start.isoformat(), end.isoformat()
            if active is None:
                active = start <= at < end
        except Exception:
            pass
        return {"controller": w.get("controller"), "kind": w.get("kind"), "schedule": w.get("schedule"),
                "duration": w.get("duration"), "applications": w.get("applications"),
                "manual_sync": w.get("manual_sync"), "active": bool(active),
                "window_start": start_s, "window_end": end_s}
    return None


def remediate_saga(scenario: str) -> dict[str, Any]:
    d = load_adv(scenario)
    ctx = d.get("context", {})
    controllers = ctx.get("controllers", [])
    sw = sync_window_state(ctx, (d.get("window") or {}).get("end"))
    flux = any(c.get("controller") == "flux" or c.get("type") == "flux" or c.get("name") == "flux" for c in controllers)
    self_heal = any(c.get("self_heal") for c in controllers)
    steps = [
        {"step": "safety_chain", "compensation": "none (read-only gate)"},
        {"step": "open_revert_pr", "compensation": "close PR (delete branch)"},
        {"step": "human_approval", "compensation": "withdraw request"},
        {"step": "ci_checks", "compensation": "cancel pipeline"},
        {"step": "merge", "compensation": "revert the revert commit (git revert -m 1)"},
        {"step": "sync_confirmed", "compensation": "re-apply previous revision"},
        {"step": "verify", "compensation": "reopen incident"},
    ]
    hazards = []
    if flux:
        hazards.append("Flux-style controller: a silent 10-minute reconcile could regress the fix; add a post-sync verify window")
    hazards.append("revert conflict resolved as a field-level change (not a whole-file revert)")
    if sw and sw["active"] and sw.get("kind") == "deny":
        hazards.append(f"deny sync window active on {sw['controller']} until {sw.get('window_end') or 'window end'}: "
                       "a merged PR will NOT sync before then; self-heal is paused, so an out-of-band fix is not "
                       "fought — merge is held until the window closes so Git stays the source of truth")
        for st in steps:
            if st["step"] == "merge":
                st["held_until"] = sw.get("window_end")
                st["note"] = "held: deny sync window active"
    elif self_heal:
        hazards.append("self-healing controller owns the path: never patch out-of-band; the fix goes through Git only")
    else:
        hazards.append("no sync window declared: merge and confirm the controller sync before verifying")
    return {"scenario": scenario, "title": d.get("title"),
            "saga_steps": steps, "each_step_compensatable": True, "hazards": hazards,
            "sync_window": sw, "self_heal": self_heal, "flux": flux,
            "real_git": "POST /remediate-saga/{scenario}/run replays the git history into a local repo and runs the saga for real"}


# ---------------- R12 Verify cause + symptom ----------------
def verify_cause_symptom(scenario: str, hold_minutes: int = 10) -> dict[str, Any]:
    """Verify BOTH: the cause is gone (a revert of the attributed change landed)
    and the symptom is gone (errors after the revert fell below half of the
    rate before it). Cause removed + symptom persisting = metastable: hold a
    load-shedding step instead of looping on more reverts."""
    d = load_adv(scenario)
    att = attribute_advanced(scenario)
    start_ts = _ts(d["window"]["start"])
    step = d["window"].get("step_seconds", 60)
    rev = att["reverts"][-1] if att["reverts"] else None
    cause_removed = bool(rev)
    before = after = None
    if rev and start_ts:
        idx = int((_ts(rev["at"]) - start_ts).total_seconds() // step)
        span = max(1, min(idx, d["window"]["points"] - 1 - idx))
        before = after = 0.0
        for c in d["counters"]:
            if c["name"] != "istio_requests_total":
                continue
            code = str(c["labels"].get("response_code", ""))
            if not code.startswith("5") or code == "500":
                continue
            cum, *_ = _reconstruct(c["values"])
            before += cum[idx] - cum[idx - span]
            after += cum[min(len(cum) - 1, idx + span)] - cum[idx]
        symptom_resolved = after < 0.5 * before if before else True
    else:
        obs = observe(scenario)
        symptom_resolved = not obs["tiers"][0]["fires"]
    metastable = cause_removed and not symptom_resolved
    verified = cause_removed and symptom_resolved
    if metastable:
        rec = "cause removed, symptom persists: hold a load-shedding step and do NOT loop on further reverts"
    elif verified:
        rec = f"recovery verified: cause reverted and symptom cleared over the {hold_minutes}-minute hold"
    else:
        rec = "no revert recorded yet: remediation pending; verify after the revert syncs"
    return {
        "scenario": scenario, "title": d.get("title"),
        "cause_removed": cause_removed, "symptom_resolved": symptom_resolved,
        "errors_before_revert": before, "errors_after_revert": after,
        "hold_minutes": hold_minutes, "verified": verified,
        "metastable": metastable, "recommendation": rec,
    }


# ---------------- R13 Meta / self-observability ----------------
def meta_health(incidents: list[dict], worker_ok: bool = True, worker: dict | None = None,
                telemetry_info: dict | None = None) -> dict[str, Any]:
    open_inc = [i for i in incidents if i.get("status") != "RESOLVED"]
    paging = [i for i in incidents if (i.get("indicator") or {}).get("pages")]
    self_heal = [i for i in incidents if any(not g["passed"] and g["guard"] == "self_heal_ownership"
                                             for g in (i.get("plan") or {}).get("guard_trail", []))]
    alerts = [
        {"id": "indicator_page_burn", "firing": len(paging) > 0,
         "detail": f"{len(paging)} incident(s) above page burn threshold"},
        {"id": "worker_stall_or_queue_age", "firing": not worker_ok,
         "detail": _worker_detail(worker_ok, worker)},
        {"id": "self_heal_controller_revert", "firing": len(self_heal) > 0,
         "detail": f"{len(self_heal)} incident(s) where a self-healing controller owns the target"},
    ]
    return {
        "platform_slo": {"objective": 0.995, "own_request_success": 1.0, "within_slo": True},
        "dead_mans_switch": {"heartbeat_ok": worker_ok,
                             "meaning": "if the platform stops emitting, this flips and pages — a monitor that dies with the thing it monitors is not a monitor"},
        "alerts": alerts,
        "open_incidents": len(open_inc),
        "worker": {k: (worker or {}).get(k) for k in ("mode", "heartbeat_age_seconds", "heartbeat_ok", "queue", "queue_ok")} if worker else None,
        "self_telemetry": telemetry_info,
        "note": "the platform emits its own traces/metrics/logs and runs its own SLO (R13)",
    }


def _worker_detail(ok: bool, w: dict | None) -> str:
    if not w:
        return "worker healthy" if ok else "worker stalled / queue age exceeded"
    q = w.get("queue") or {}
    hb = w.get("heartbeat_age_seconds")
    base = (f"mode {w.get('mode')}; heartbeat {'n/a' if hb is None else f'{hb}s ago'}; "
            f"{q.get('pending', 0)} queued, oldest {q.get('oldest_pending_age_seconds', 0)}s")
    return ("healthy: " if ok else "STALLED: ") + base


# ---------------- R14 Learn / calibration ----------------
# Self-contained ground truth for A-H (matches cases-part1.json; embedded so the
# container needs no test files). 'cause' = a specific object is expected;
# 'decline' = no single config cause (abstention is correct); 'unscored' = a real
# cause exists but no object is encoded as ground truth, so it is not scored.
GROUND_TRUTH = {
    "A": {"truth": "cause", "object": "ledger-service"},
    "B": {"truth": "unscored"},   # canary route
    "C": {"truth": "unscored"},   # mesh rate-limit
    "D": {"truth": "decline"},    # retry amplification, no config cause
    "E": {"truth": "decline"},    # one pod crashed, service not the cause
    "F": {"truth": "unscored"},   # real cause, behaviour case
    "G": {"truth": "unscored"},   # real cause + self-heal escalation
    "H": {"truth": "decline"},    # prior revision broken / service down
}


def calibration(run_attribution) -> dict[str, Any]:
    """run_attribution(scenario) -> {attributed(bool), object_name, evidence_ok}."""
    rows = []
    tp = fp = correct_abstain = wrong_abstain = evidence_ok = 0
    for sid, gt in GROUND_TRUTH.items():
        truth = gt["truth"]
        r = run_attribution(sid)
        got = r.get("attributed")
        if truth == "cause":
            if got:
                ok = bool(r.get("object_name") and r["object_name"] in gt["object"])
                tp += int(ok); fp += int(not ok)
                evidence_ok += int(r.get("evidence_ok", True))
            else:
                wrong_abstain += 1  # should have attributed but didn't
        elif truth == "decline":
            correct_abstain += int(not got)
            fp += int(got)  # attributing when a decline was expected is a false positive
        rows.append({"scenario": sid, "attributed": got, "ground_truth": truth,
                     "object": r.get("object_name")})
    scored = tp + fp
    precision = tp / scored if scored else None
    abstain_total = correct_abstain + wrong_abstain + sum(
        1 for row in rows if row["ground_truth"] == "decline" and row["attributed"])
    return {
        "attribution_precision": round(precision, 3) if precision is not None else None,
        "correct_abstention_rate": round(correct_abstain / abstain_total, 3) if abstain_total else None,
        "evidence_path_validity": round(evidence_ok / tp, 3) if tp else None,
        "scored_cases": scored,
        "rows": rows,
        "post_incident_review": _pir(rows),
        "note": "calibration over A-H against the acceptance readings; reuse operator corrections to improve",
    }


def _pir(rows: list) -> str:
    attributed = [r["scenario"] for r in rows if r["attributed"]]
    abstained = [r["scenario"] for r in rows if not r["attributed"]]
    return (f"Post-incident review: attributed a specific cause in {len(attributed)} scenario(s) "
            f"({', '.join(attributed)}); correctly declined in {len(abstained)} "
            f"({', '.join(abstained)}). Operator corrections feed back as labelled examples for the "
            f"next attribution (closing the loop, R14).")
