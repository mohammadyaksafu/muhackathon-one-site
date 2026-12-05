"""Scores and decision trace: every number the platform used, with the rule it fed.

The point of this module is EXPLAINABILITY. Decisions are still made by the rules
in core/ and analysis.py; this module re-states them as (score, threshold, rule,
result) rows, and adds two supporting signals that operators asked to see:

* cosine similarity  - bag-of-words cosine between the failure signature (what
  the telemetry says broke) and each candidate change / past incident.
      cos(a, b) = sum(a_i * b_i) / (|a| * |b|)      in [0, 1] for term counts
  It is SUPPORTING evidence only: text similarity never names a cause on its own
  (that would fall for the fx-rates-service / fx-rates-cache naming trap).

* correlation       - how strongly failures move with a factor:
      phi(X, fail) for binary request attributes (canary, mesh-rejected, retry,
                   after-the-change) over the 5-minute request rows (A-H);
      Pearson r   between per-minute error series and a candidate signal or a
                   change step-function over 72 h of counters (I-Q, uploaded logs).

Neither score is a probability; both are shown with what they were computed on.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime
from typing import Any, Iterable, Optional

STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "at", "by", "with", "from",
        "yaml", "spec", "v1", "io", "http", "https", "com", "example", "kolapata", "this", "that", "be",
        "it", "as", "was", "are", "not", "no"}
DAYS_30_S = 30 * 86400


def sem(a: str, b: str) -> Optional[float]:
    """M1 semantic cosine (MiniLM embeddings); None when the local model is unavailable."""
    try:
        from app.ml.embed import semantic_cosine
        return semantic_cosine(a, b)
    except Exception:
        return None


# ---------------- primitives ----------------
def tokens(text: str) -> list[str]:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(text or ""))          # camelCase -> camel Case
    out = []
    for t in re.split(r"[^A-Za-z0-9]+", text.lower()):
        if len(t) >= 2 and t not in STOP and not t.isdigit():
            out.append(t)
    return out


def cosine(a: str | Iterable[str], b: str | Iterable[str]) -> float:
    va = Counter(tokens(a) if isinstance(a, str) else a)
    vb = Counter(tokens(b) if isinstance(b, str) else b)
    if not va or not vb:
        return 0.0
    dot = sum(va[k] * vb[k] for k in va.keys() & vb.keys())
    na = math.sqrt(sum(v * v for v in va.values()))
    nb = math.sqrt(sum(v * v for v in vb.values()))
    return round(dot / (na * nb), 3) if na and nb else 0.0


def shared_terms(a: str, b: str, k: int = 6) -> list[str]:
    ta, tb = Counter(tokens(a)), Counter(tokens(b))
    return [t for t, _ in (ta & tb).most_common(k)]


def pearson(x: list[float], y: list[float]) -> Optional[float]:
    n = min(len(x), len(y))
    if n < 3:
        return None
    x, y = x[:n], y[:n]
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sx = math.sqrt(sum((a - mx) ** 2 for a in x))
    sy = math.sqrt(sum((b - my) ** 2 for b in y))
    return round(sxy / (sx * sy), 3) if sx and sy else None


def phi(pairs: list[tuple[bool, bool]]) -> Optional[float]:
    """phi coefficient between a binary factor X and failure Y."""
    n11 = sum(1 for x, y in pairs if x and y); n10 = sum(1 for x, y in pairs if x and not y)
    n01 = sum(1 for x, y in pairs if not x and y); n00 = sum(1 for x, y in pairs if not x and not y)
    den = math.sqrt((n11 + n10) * (n01 + n00) * (n11 + n01) * (n10 + n00))
    return round((n11 * n00 - n10 * n01) / den, 3) if den else None


def strength(v: Optional[float]) -> str:
    if v is None:
        return "n/a"
    a = abs(v)
    return "strong" if a >= 0.7 else "moderate" if a >= 0.4 else "weak" if a >= 0.15 else "none"


def budget_block(objective: float, user_rate: Optional[float], user_errors: Optional[int],
                 rps: Optional[float], burn: Optional[float], page_threshold: float) -> dict[str, Any]:
    allowed = 1 - objective
    budget_30d = rps * DAYS_30_S * allowed if rps else None
    consumed = (user_errors / budget_30d) if (budget_30d and user_errors is not None) else None
    return {
        "sli": None if user_rate is None else round(1 - user_rate, 6),
        "slo": objective,
        "error_budget_rate": round(allowed, 6),
        "error_budget_30d_requests": int(budget_30d) if budget_30d else None,
        "budget_consumed_in_window": round(consumed, 5) if consumed is not None else None,
        "budget_remaining": round(max(0.0, 1 - consumed), 5) if consumed is not None else None,
        "burn_rate": burn,
        "page_threshold": page_threshold,
        "pages": burn is not None and burn >= page_threshold,
        "days_to_exhaust": round(30 / burn, 2) if burn else None,
        "formulas": {
            "sli": "SLI = 1 - user-visible failed / user-visible total",
            "error_budget": "allowed failure rate = 1 - SLO",
            "burn_rate": "burn = user-visible error rate / (1 - SLO)",
            "budget_consumed": "failed in window / (rps x 30 days x (1 - SLO))",
            "days_to_exhaust": "30 days / burn",
        },
    }


def _row(stage, decision, score, threshold, rule, result, why):
    return {"stage": stage, "decision": decision, "score": score, "threshold": threshold,
            "rule": rule, "result": result, "why": why}


# ---------------- incidents A-H ----------------
def _failure_signature(sc, attr: dict) -> str:
    parts = [attr.get("mechanism") or ""]
    for l in sc.log_lines:
        if l.get("level") in ("warn", "error"):
            parts.append(str(l.get("message", "")))
    for m in sc.metric_series:
        if "overflow" in m.get("name", "") and (m.get("value") or 0) > 0:
            parts.append(m["name"] + " " + " ".join(str(v) for v in m.get("labels", {}).values()))
    for s in sc.trace_spans:
        if s.get("status_code") == "ERROR":
            parts.append(" ".join(f"{k} {v}" for k, v in (s.get("attributes") or {}).items()))
    return " ".join(parts)


def _rev_text(c) -> str:
    return f"{c.object_kind} {c.object_name} {c.field} {c.path} {c.message}"


def incident_scores(inc: dict[str, Any], sc, others: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    ind, at, bl, pl = inc["indicator"], inc["attribution"], inc["blast"], inc["plan"]
    win_s = (datetime.fromisoformat(sc.window["end"]) - datetime.fromisoformat(sc.window["start"])).total_seconds()
    rps = sc.window.get("requests_per_second") or (len(sc.requests) / win_s if win_s else None)
    budget = budget_block(ind["objective"], ind["user_error_rate"], ind["user_errors"], rps,
                          ind["burn_rate"], ind["page_threshold"])
    budget["dashboard_error_rate"] = ind["raw_error_rate"]

    # --- correlation: which population carries the failures (phi) ---
    edge = sc.edge_services
    reqs = [r for r in sc.requests if not edge or r.service in edge]
    fail = [r.outcome == "error" for r in reqs]
    factors = {
        "canary route": [r.is_canary for r in reqs],
        "mesh rate-limited": [r.mesh_rejected for r in reqs],
        "retried attempt": [r.attempt_number > 1 for r in reqs],
    }
    change_at = at.get("committed_at")
    if change_at:
        try:
            t = datetime.fromisoformat(change_at)
            if datetime.fromisoformat(sc.window["start"]) <= t <= datetime.fromisoformat(sc.window["end"]):
                factors["after the change"] = [datetime.fromisoformat(r.timestamp) >= t for r in reqs]
        except ValueError:
            pass
    for route, _ in Counter(r.route for r in reqs).most_common(3):
        factors[f"route {route}"] = [r.route == route for r in reqs]
    corr = []
    for name, xs in factors.items():
        if any(xs) and not all(xs):
            v = phi(list(zip(xs, fail)))
            corr.append({"factor": name, "phi": v, "strength": strength(v),
                         "n_with_factor": sum(xs), "failures_with_factor": sum(1 for x, y in zip(xs, fail) if x and y)})
    corr.sort(key=lambda c: -abs(c["phi"] or 0))
    err_logs = [l for l in sc.log_lines if l.get("level") in ("warn", "error")]
    err_traces = {s.get("trace_id") for s in sc.trace_spans if s.get("status_code") == "ERROR"}
    joined = [l for l in err_logs if l.get("trace_id") in err_traces]
    join_rate = round(len(joined) / len(err_logs), 3) if err_logs else None
    kinds = {e["kind"] for e in at.get("evidence", [])}
    coverage = round(len(kinds & {"metric", "log", "trace", "config"}) / 4, 2)

    # --- cosine: failure signature vs every config revision ---
    sig = _failure_signature(sc, at)
    cands = []
    for c in sc.config_revisions:
        txt = _rev_text(c)
        cands.append({"ref": c.commit_sha, "object": f"{c.object_kind}/{c.object_name}", "field": c.field,
                      "committed_at": c.committed_at, "cosine": cosine(sig, txt), "semantic_cosine": sem(sig, txt),
                      "shared_terms": shared_terms(sig, txt),
                      "chosen_by_rules": bool(at.get("attributed") and c.commit_sha == at.get("change_event"))})
    cands.sort(key=lambda c: -c["cosine"])
    chosen_cos = next((c["cosine"] for c in cands if c["chosen_by_rules"]), None)
    chosen_sem = next((c["semantic_cosine"] for c in cands if c["chosen_by_rules"]), None)

    # --- cosine: similar past incidents ---
    def isig(i):
        a = i.get("attribution", {})
        return " ".join(str(x) for x in (a.get("mechanism"), a.get("object_kind"), a.get("object_name"), a.get("field"),
                                         i.get("severity"), a.get("decline_reason"), " ".join(a.get("missing_evidence", []))) if x)
    similar = []
    for o in others or []:
        if o.get("id") != inc.get("id"):
            similar.append({"id": o["id"], "title": o.get("title"), "severity": o.get("severity"),
                            "cosine": cosine(isig(inc), isig(o)), "semantic_cosine": sem(isig(inc), isig(o))})
    similar = sorted(similar, key=lambda s: -(s["semantic_cosine"] if s["semantic_cosine"] is not None else s["cosine"]))[:4]

    # --- safety + learning ---
    trail = pl.get("guard_trail", [])
    failed = [g for g in trail if not g["passed"]]
    learn = inc.get("learning") or {}

    trace = [
        _row("Observe", "SLI (honest, user-visible)", f"{budget['sli']:.4%}", f"SLO {ind['objective']:.3%}",
             "SLI = 1 - failed/total after exclusions (canary, mesh rate-limit, retried attempts)",
             "below SLO" if ind["user_error_rate"] > 1 - ind["objective"] else "meets SLO",
             f"dashboard said {ind['raw_error_rate']:.2%} errors; after exclusions users saw {ind['user_error_rate']:.2%}"),
        _row("Observe", "Burn rate / page", f"{ind['burn_rate']}x", f">= {ind['page_threshold']}x pages",
             "burn = error rate / (1 - SLO)", "PAGE" if ind["pages"] else "no page",
             f"at {ind['burn_rate']}x the 30-day budget lasts {budget['days_to_exhaust']} days" if ind["burn_rate"] else "no burn"),
        _row("Observe", "Error budget consumed (this window)",
             f"{(budget['budget_consumed_in_window'] or 0):.2%}", "of the 30-day budget",
             "failed in window / (rps x 30d x (1 - SLO))", f"{(budget['budget_remaining'] or 0):.2%} remaining",
             f"{ind['user_errors']} user-visible failures vs a 30-day allowance of {budget['error_budget_30d_requests']}"),
        _row("Correlate", "Strongest failure factor", f"phi {corr[0]['phi']}" if corr else "n/a",
             "|phi| >= 0.4 moderate, >= 0.7 strong", "phi(factor, failed) over request rows",
             f"{corr[0]['factor']} ({corr[0]['strength']})" if corr else "n/a",
             "the population that carries the failures; feeds the exclusions and the severity scope"),
        _row("Correlate", "Evidence join rate", join_rate, "error logs whose trace_id matches an error span",
             "join by trace_id", f"{len(joined)}/{len(err_logs)} joined", "linked log+trace evidence makes a cause defensible"),
        _row("Attribute", "Failure mechanism", at.get("mechanism") or "none", "dominant response flag / overflow counter",
             "flag -> mechanism -> object/field (UO/UC pool, UH ejection, UT timeout, URX retries, RL shedding)",
             at.get("mechanism") or "no application mechanism", (at.get("decline_reason") or "mechanism found")),
        _row("Attribute", "Cause confidence", at.get("confidence"),
             "high = change inside window on the mechanism's field + metric, log and span evidence",
             "rules decide; the LLM may lower but never raise it", "attributed" if at.get("attributed") else "declined",
             f"evidence kinds {sorted(kinds)}; coverage {coverage:.0%}"),
        _row("Attribute", "Semantic similarity of the chosen cause (M1)", chosen_sem,
             "supporting only", "cos(MiniLM(failure signature), MiniLM(revision text))",
             "model available" if chosen_sem is not None else "model unavailable",
             "meaning-level agreement; catches same meaning in different words"),
        _row("Attribute", "Cosine similarity of the chosen cause", chosen_cos,
             "supporting only (names can be a trap)", "cos(failure signature, revision text)",
             f"rank {[c['ref'] for c in cands].index(at.get('change_event')) + 1} of {len(cands)} by text"
             if at.get("attributed") and at.get("change_event") in [c['ref'] for c in cands] else "n/a",
             "text agreement between what broke and what changed"),
        _row("Attribute", "Missing evidence", len(at.get("missing_evidence", [])), "any missing -> decline",
             "decline rather than guess", "none missing" if not at.get("missing_evidence") else "declined",
             "; ".join(at.get("missing_evidence", [])) or "all required evidence present"),
        _row("Decide", "Severity", inc.get("severity"), "SEV-1 needs page + user-visible failures",
             "impact and burn, never report count", inc.get("severity"), inc.get("severity_reason")),
        _row("Decide", "Safety chain", f"{len(trail) - len(failed)}/{len(trail)} guards passed",
             "first failing guard decides", "kill switch, human recency, emergency, self-heal, idempotency, reversibility, autonomy",
             pl.get("disposition"), (f"first refusal: {failed[0]['guard']} - {failed[0]['reason']}" if failed else pl.get("disposition_reason"))),
    ]
    if learn:
        trace.append(_row("Learn", "Learned human preference (RL)", f"Q {learn.get('q', 0):+.2f} (n={learn.get('samples', 0)})",
                          "Q <= -0.3 over >= 2 decisions demotes auto -> approval", "Q <- Q + 0.3 (reward - Q)",
                          "demoted" if learn.get("demote_to_approval") else "advisory", learn.get("note")))
    return {
        "incident": inc["id"], "budget": budget,
        "correlation": {"factors": corr, "evidence_join_rate": join_rate, "evidence_coverage": coverage,
                        "method": "phi coefficient between each binary factor and request failure"},
        "cosine": {"signature_terms": [t for t, _ in Counter(tokens(sig)).most_common(10)],
                   "candidates": cands, "chosen_cause_cosine": chosen_cos, "chosen_cause_semantic": chosen_sem,
                   "similar_incidents": similar,
                   "method": "word cosine (bag-of-words) and semantic cosine (MiniLM embeddings, M1); supporting signals only, rules decide"},
        "mechanism": at.get("mechanism"), "confidence": at.get("confidence"),
        "missing_evidence": at.get("missing_evidence", []),
        "safety": {"passed": len(trail) - len(failed), "total": len(trail),
                   "first_failed": failed[0]["guard"] if failed else None, "disposition": pl.get("disposition")},
        "decision_trace": trace,
    }


# ---------------- advanced scenarios I-Q ----------------
def advanced_scores(scenario: str, bias=None) -> dict[str, Any]:
    from app import analysis as an
    d = an.load_adv(scenario)
    ob, co = an.observe(scenario), an.correlate(scenario)
    at = an.attribute_advanced(scenario, bias=bias)
    pts = d["window"]["points"]; step = d["window"].get("step_seconds", 60)
    start = an._ts(d["window"]["start"])

    def delta(vals):
        cum, *_ = an._reconstruct(vals)
        return [max(0.0, cum[i] - cum[i - 1]) for i in range(1, len(cum))]

    n = pts - 1
    tot = [0.0] * n; err = [0.0] * n      # payments-api user-visible traffic (SLI)
    incident = [0.0] * n                  # every non-baseline 5xx in the mesh (the incident signal)
    series = {}
    for c in d["counters"]:
        lb = c["labels"]; dl = delta(c["values"])[:n]
        if c["name"] == "istio_requests_total":
            code = str(lb.get("response_code", ""))
            if lb.get("reporter") == "destination" and lb.get("destination_service") == "payments-api":
                for i, v in enumerate(dl):
                    tot[i] += v
                    if code.startswith("5"):
                        err[i] += v
            if code.startswith("5") and code != "500":
                k = f"{code} {lb.get('response_flags') or '-'} @{lb.get('reporter')} -> {str(lb.get('destination_service', '')).split('.')[0]}"
                series[k] = [a + b for a, b in zip(series.get(k, [0.0] * n), dl)]
                incident = [a + b for a, b in zip(incident, dl)]
        elif c["name"].startswith("envoy_cluster_"):
            k = c["name"].replace("envoy_cluster_", "")
            series[k] = [a + b for a, b in zip(series.get(k, [0.0] * n), dl)]
    if not any(incident):  # no mesh 5xx at all: fall back to the overflow counters
        for k, v in series.items():
            incident = [a + b for a, b in zip(incident, v)]
    t1 = ob["tiers"][0]
    tot_1h, err_1h = sum(tot[-60:]), sum(err[-60:])
    rps = sum(tot) / (len(tot) * step) if tot else None
    budget = budget_block(an.objective(), t1["error_rate"], int(sum(err)), rps, t1["burn"], t1["factor"])
    budget["window"] = "SLI and burn over the last 1 h; budget consumed over the full 72 h of counters"
    budget["tiers"] = ob["tiers"]

    corr = []
    for k, sv in series.items():
        if sum(sv) > 0:
            r = pearson(incident, sv)
            corr.append({"signal": k, "pearson_r": r, "strength": strength(r), "total": int(sum(sv))})
    corr.sort(key=lambda c: -abs(c["pearson_r"] or 0))
    err = incident  # change-onset correlation is measured against the incident signal

    sig = " ".join(str(x) for x in (at.get("mechanism_text"), at.get("mechanism_field"), at.get("upstream"),
                                    (at.get("dependency") or {}).get("service") if isinstance(at.get("dependency"), dict) else at.get("dependency"),
                                    at.get("dominant_flag")) if x)
    cands = []
    for c in at["candidates_ranked_by_mechanism"]:
        ts = an._ts(c.get("at"))
        onset_r = None
        if ts and start:
            idx = int((ts - start).total_seconds() // step)
            if 0 < idx < len(err):
                onset_r = pearson([1.0 if i >= idx else 0.0 for i in range(len(err))], err)
        txt = f"{c.get('change')} {c.get('source')} {c.get('ref')}"
        cands.append({"ref": c["ref"], "source": c["source"], "change": c.get("change"), "relevance": c["relevance"],
                      "rule_relevance": c.get("rule_relevance", c["relevance"]), "learned_bonus": c.get("learned_bonus", 0),
                      "cosine": cosine(sig, txt), "semantic_cosine": sem(sig, txt), "shared_terms": shared_terms(sig, txt),
                      "change_onset_r": onset_r, "minutes_before": c.get("minutes_before")})
    top = cands[0] if cands else None
    trace = [
        _row("Observe", "SLI (1 h)", f"{budget['sli']:.4%}", f"SLO {an.objective():.3%}", "SLI = 1 - 5xx/total at payments-api",
             "below SLO" if t1["error_rate"] > 1 - an.objective() else "meets SLO", f"{int(err_1h)} failed of {int(tot_1h)} in the last hour"),
        _row("Observe", "Burn-rate ladder", ", ".join(f"T{t['tier']} {t['burn']}x" for t in ob["tiers"]),
             "14.4x / 6x / 3x / 1x", "multi-window ladder over 72 h of 1-minute counters",
             "fires: " + (", ".join(f"T{t['tier']}" for t in ob["tiers"] if t["fires"]) or "none"),
             "counter resets and scrape gaps handled" if ob["counter_reset_detected"] or ob["scrape_gap_detected"] else "clean counters"),
        _row("Observe", "Error budget consumed (72 h)", f"{(budget['budget_consumed_in_window'] or 0):.2%}", "of the 30-day budget",
             "failed / (rps x 30d x (1 - SLO))", f"{(budget['budget_remaining'] or 0):.2%} remaining", ""),
        _row("Correlate", "Strongest signal vs incident errors", corr[0]["pearson_r"] if corr else None,
             "|r| >= 0.4 moderate, >= 0.7 strong", "Pearson r over per-minute deltas (72 h)",
             corr[0]["signal"] if corr else "no error series in the counters", "which counter moves together with the incident's 5xx"),
        _row("Correlate", "Trace/log join", f"{co['joined_trace_ids']} joined, {co['join_gap_count']} gaps",
             "gaps reported, never hidden", "join by trace_id", f"{len(co['orphan_client_spans'])} orphan CLIENT spans",
             "a CLIENT span with no SERVER span is evidence the callee never answered"),
        _row("Attribute", "Failure mechanism", at.get("mechanism"), "flag x reporter matrix",
             "mesh flag at reporter=source -> proxy; plain 503 at both reporters -> application", at.get("dominant_flag") or "-",
             at.get("discriminator") or at.get("mechanism_text")),
        _row("Attribute", "Top candidate (by mechanism)", top and f"rel {top['relevance']}", "relevance >= 3 = strong",
             "rank by mechanism, never by recency", top and top["ref"], top and f"cosine {top['cosine']}, semantic {top['semantic_cosine']}, change-onset r {top['change_onset_r']}"),
        _row("Attribute", "Missing evidence", len(at.get("missing_evidence", [])), ">= 2 gaps -> insufficient evidence",
             "abstain rather than guess", at.get("verdict"), "; ".join(at.get("missing_evidence", [])) or "nothing missing"),
    ]
    return {"scenario": scenario, "title": d.get("title"), "budget": budget,
            "correlation": {"signals": corr[:8], "joined_trace_ids": co["joined_trace_ids"], "join_gaps": co["join_gap_count"],
                            "method": "Pearson r between the incident signal (all non-baseline 5xx, per minute, 72 h) and each 5xx / envoy overflow series; "
                                      "change-onset r = Pearson between a step at the change time and the error series"},
            "cosine": {"signature": sig, "candidates": cands,
                       "method": "word cosine + semantic cosine (MiniLM, M1); supporting signals only, rules decide"},
            "mechanism": at.get("mechanism"), "mechanism_text": at.get("mechanism_text"), "verdict": at.get("verdict"),
            "missing_evidence": at.get("missing_evidence", []), "ruled_out": at.get("ruled_out", []),
            "decision_trace": trace}


# ---------------- uploaded logs ----------------
def log_scores(recs: list[dict], findings: list[dict], hit_lines: dict[str, set], timeline: list[dict],
               slo: dict, mechanisms: dict) -> dict[str, Any]:
    by_n = {r["n"]: r for r in recs}
    errs_series = [b["errors"] for b in timeline]
    step = timeline[0]["step_min"] if timeline else 1
    t0 = datetime.fromisoformat(timeline[0]["t"]) if timeline else None
    out = []
    for f in findings:
        lines = sorted(hit_lines.get(f["mechanism"], set()))
        text = " ".join(by_n[n]["msg"] or by_n[n]["raw"] for n in lines[:200] if n in by_n)
        spec = mechanisms.get(f["mechanism"], {})
        fingerprint = f"{spec.get('title', '')} {re.sub(r'[^A-Za-z]+', ' ', getattr(spec.get('re'), 'pattern', ''))}"
        r = None
        if t0 and lines:
            hits = [0.0] * len(timeline)
            for n in lines:
                ts = by_n.get(n, {}).get("ts")
                if ts:
                    k = int((ts - t0).total_seconds() // (60 * step))
                    if 0 <= k < len(hits):
                        hits[k] += 1
            r = pearson([float(x) for x in errs_series], hits)
        out.append({"mechanism": f["mechanism"], "title": f["title"], "rule_score": f["score"], "confidence": f["confidence"],
                    "cosine": cosine(fingerprint, text), "shared_terms": shared_terms(fingerprint, text),
                    "pearson_r_with_errors": r, "strength": strength(r), "lines_matched": len(lines)})
    rps = None
    tr = [b for b in timeline if b["total"]]
    if tr:
        rps = sum(b["total"] for b in tr) / (len(timeline) * step * 60)
    ur = slo.get("user_error_rate")
    user_err = round(ur * slo["user_requests"]) if ur is not None else None
    budget = budget_block(slo["objective"], ur, user_err, rps if slo.get("requests") else None,
                          slo.get("burn_rate"), slo["page_threshold"])
    budget["note"] = "budget consumed assumes the log's request rate is the service's real rate" if rps else "no request rate in this log"
    return {"budget": budget, "mechanisms": out,
            "method": {"cosine": "bag-of-words cosine between the mechanism's fingerprint (title + pattern words) and the matched lines",
                       "pearson": "Pearson r between the per-bucket error timeline and the mechanism's per-bucket hits"}}
