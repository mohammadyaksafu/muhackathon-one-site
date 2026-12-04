"""Data sources behind Part II, shown as they arrive (for /mywork and the API docs).

  change history : the four change sources R10 attributes against
                   (Git, GitOps controller, Kubernetes audit, feature flags)
  OpenTelemetry  : the OTLP traces and logs a scenario sends through the Collector (R7)

Read-only views over the scenario fixtures; the analysis itself lives in app/analysis.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

BST = timezone(timedelta(hours=6))   # the project displays Bangladesh Standard Time
from typing import Any

SOURCES = {
    "git": "Git (infra/mesh config repo)",
    "gitops": "GitOps controller (Argo CD syncs)",
    "k8s_audit": "Kubernetes audit log",
    "feature_flag": "Feature flags (flagd)",
}


def _who(c: dict[str, Any]) -> dict[str, Any]:
    src = c["source"]
    if src == "git":
        return {"actor": c.get("author"), "merged_by": c.get("merged_by"), "signed": c.get("signed"),
                "kind": "bot" if "bot" in str(c.get("author", "")) else "human"}
    if src == "gitops":
        by = c.get("initiated_by") or ""
        return {"actor": by, "kind": "controller" if by in ("auto-sync", "self-heal") or "auto" in by else "human"}
    if src == "k8s_audit":
        u = c.get("user") or ""
        return {"actor": u, "kind": "service account" if u.startswith("system:serviceaccount:") else "human"}
    return {"actor": c.get("actor"), "kind": "team" if str(c.get("actor", "")).startswith("TEAM-") else "human"}


def _what(c: dict[str, Any]) -> str:
    src = c["source"]
    if src == "git":
        return f"{c.get('path')}: {c.get('field')} {c.get('previous')} → {c.get('current')}"
    if src == "gitops":
        tgt = c.get("image") or (f"revision {c['revision']}" if c.get("revision") else "")
        return f"{c.get('controller')} {c.get('event')} of app '{c.get('app')}'" + (f" → {tgt}" if tgt else "") + (f" ({c['result']})" if c.get("result") else "")
    if src == "k8s_audit":
        return f"{c.get('verb')} {c.get('resource')}" + (f" · {c['note']}" if c.get("note") else "")
    return f"{c.get('provider')} flag {c.get('flag')}: {c.get('previous')} → {c.get('current')}"


def change_history(doc: dict[str, Any], attribution: dict[str, Any] | None = None) -> dict[str, Any]:
    ranked = (attribution or {}).get("candidates_ranked_by_mechanism") or []
    rank = {(r.get("source"), r.get("at")): (k + 1, r) for k, r in enumerate(ranked)}
    win = doc.get("window") or {}
    rows = []
    for c in sorted(doc.get("change_events", []), key=lambda x: x.get("at", "")):
        rk = rank.get((c["source"], c.get("at")))
        rows.append({
            "at": c.get("at"), "source": c["source"], "source_label": SOURCES.get(c["source"], c["source"]),
            "ref": c.get("sha") or c.get("revision") or c.get("flag") or c.get("resource"),
            "what": _what(c), "message": c.get("message"), "who": _who(c),
            "attribution_rank": rk[0] if rk else None,
            "relevance": rk[1].get("relevance") if rk else None,
            "why": rk[1].get("why") if rk else None,
            "raw": c,
        })
    verdict = (attribution or {}).get("verdict")
    top = rows and min((r for r in rows if r["attribution_rank"]), key=lambda r: r["attribution_rank"], default=None)
    return {
        "scenario": doc.get("scenario"), "title": doc.get("title"), "window": win,
        "counts": dict(Counter(r["source"] for r in rows)), "sources": SOURCES,
        "events": rows,
        "attribution": {"verdict": verdict, "mechanism": (attribution or {}).get("mechanism_text"),
                        "top_candidate": top and {k: top[k] for k in ("at", "source", "ref", "what")},
                        "note": "ranked by mechanism, not recency; author / merger / bot / service account kept apart"},
    }


def _attr(attrs: list[dict[str, Any]]) -> dict[str, Any]:
    out = {}
    for a in attrs or []:
        v = a.get("value") or {}
        out[a.get("key")] = next(iter(v.values()), None) if v else None
    return out


def _ts(nano: Any) -> str | None:
    try:
        return datetime.fromtimestamp(int(nano) / 1e9, BST).isoformat(timespec="seconds")
    except Exception:
        return None


def otel_view(doc: dict[str, Any], sample: int = 8) -> dict[str, Any]:
    o = doc.get("otlp") or {}
    spans, logs, services = [], [], Counter()
    for rs in (o.get("traces") or {}).get("resourceSpans", []):
        res = _attr((rs.get("resource") or {}).get("attributes"))
        for ss in rs.get("scopeSpans", []):
            for s in ss.get("spans", []):
                services[res.get("service.name")] += 1
                a = _attr(s.get("attributes"))
                spans.append({"service": res.get("service.name"), "name": s.get("name"), "trace_id": s.get("traceId"),
                              "span_id": s.get("spanId"), "parent": s.get("parentSpanId") or None,
                              "kind": {1: "INTERNAL", 2: "SERVER", 3: "CLIENT", 4: "PRODUCER", 5: "CONSUMER"}.get(s.get("kind"), s.get("kind")),
                              "error": (s.get("status") or {}).get("code") == 2,
                              "ms": round((int(s.get("endTimeUnixNano", 0)) - int(s.get("startTimeUnixNano", 0))) / 1e6, 1),
                              "start": _ts(s.get("startTimeUnixNano")), "attributes": a})
    for rl in (o.get("logs") or {}).get("resourceLogs", []):
        res = _attr((rl.get("resource") or {}).get("attributes"))
        for sl in rl.get("scopeLogs", []):
            for r in sl.get("logRecords", []):
                logs.append({"service": res.get("service.name"), "time": _ts(r.get("timeUnixNano")),
                             "severity": r.get("severityText"), "body": (r.get("body") or {}).get("stringValue"),
                             "trace_id": r.get("traceId"), "attributes": _attr(r.get("attributes"))})
    traces = {s["trace_id"] for s in spans}
    orphans = [s for s in spans if s["parent"] and s["parent"] not in {x["span_id"] for x in spans}]
    errs = [s for s in spans if s["error"]]
    return {
        "scenario": doc.get("scenario"), "title": doc.get("title"),
        "pipeline": ["receiver: otlp (http :4318, grpc :4317)", "processor: memory_limiter", "processor: resource",
                     "processor: transform", "processor: tail_sampling (keep every error trace)", "processor: batch",
                     "exporters: Tempo (traces) · Loki (logs) · Prometheus (metrics)"],
        "counts": {"spans": len(spans), "traces": len(traces), "error_spans": len(errs), "logs": len(logs),
                   "orphan_spans": len(orphans), "services": dict(services)},
        "sample_spans": (errs[: sample // 2] + [s for s in spans if not s["error"]][: sample // 2]),
        "sample_logs": logs[:sample],
        "note": "these are the OTLP payloads POST /collect/replay/{scenario} sends through the Collector",
    }
