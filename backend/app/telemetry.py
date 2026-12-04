"""R13 - the platform observes itself.

Spans for every pipeline stage, tool call, LLM call and worker job; counters and
histograms for the platform's own metrics. Kept dependency-free on purpose:

  * finished traces are written to the shared store (table `spans`), so the
    console shows the platform's own traces from every API instance + the worker;
  * the same spans are exported as OTLP/HTTP JSON to the Collector
    (CHA_COLLECTOR_URL) on a background thread — a no-op when no Collector runs,
    and never on the request path;
  * `GET /metrics` serves Prometheus text: cha_stage_duration_seconds,
    cha_llm_calls_total, cha_llm_failures_total, cha_outbox_age_seconds,
    cha_worker_heartbeat_age_seconds, cha_http_requests_total.
"""
from __future__ import annotations

import contextvars
import json
import os
import queue
import secrets
import threading
import time
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Optional

SERVICE = os.environ.get("INSTANCE") or "cha-bagan"
COLLECTOR_URL = os.environ.get("CHA_COLLECTOR_URL", "http://localhost:4318")
EXPORT = os.environ.get("CHA_OTLP_EXPORT", "1") != "0"

_current: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("cha_span", default=None)
_lock = threading.Lock()
_store = None
_pending: dict[str, list[dict]] = {}          # trace_id -> finished spans waiting for the root
_export_q: "queue.Queue[list[dict]]" = queue.Queue(maxsize=200)
_exporter_started = False
_export_state = {"exported": 0, "dropped": 0, "last_error": None, "collector_reachable": None}

# ---- metrics (per process; Prometheus scrapes each instance) ----
_counters: dict[tuple[str, tuple], float] = {}
_hist: dict[tuple[str, tuple], list[float]] = {}
BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)


def init(store, service: str | None = None) -> None:
    global _store, SERVICE
    _store = store
    if service:
        SERVICE = service


def inc(name: str, value: float = 1.0, **labels: str) -> None:
    key = (name, tuple(sorted(labels.items())))
    with _lock:
        _counters[key] = _counters.get(key, 0.0) + value


def observe(name: str, seconds: float, **labels: str) -> None:
    key = (name, tuple(sorted(labels.items())))
    with _lock:
        _hist.setdefault(key, []).append(seconds)
        if len(_hist[key]) > 5000:
            _hist[key] = _hist[key][-5000:]


@contextmanager
def span(name: str, kind: str = "stage", **attrs: Any) -> Iterator[dict]:
    parent = _current.get()
    sp = {"trace_id": parent["trace_id"] if parent else secrets.token_hex(16),
          "span_id": secrets.token_hex(8), "parent_id": parent["span_id"] if parent else None,
          "name": name, "service": SERVICE, "kind": kind,
          "start": datetime.now(timezone.utc).isoformat(), "attrs": {k: _attr(v) for k, v in attrs.items()},
          "status": "ok"}
    t0 = time.perf_counter()
    token = _current.set(sp)
    try:
        yield sp
    except Exception as e:
        sp["status"] = "error"
        sp["attrs"]["error"] = f"{type(e).__name__}: {str(e)[:160]}"
        raise
    finally:
        _current.reset(token)
        dur = time.perf_counter() - t0
        sp["duration_ms"] = round(dur * 1000, 2)
        observe("cha_stage_duration_seconds", dur, stage=name, kind=kind)
        _finish(sp, is_root=parent is None)


def set_attr(**attrs: Any) -> None:
    sp = _current.get()
    if sp is not None:
        sp["attrs"].update({k: _attr(v) for k, v in attrs.items()})


def _attr(v: Any) -> Any:
    return v if isinstance(v, (int, float, bool)) or v is None else str(v)[:200]


def _finish(sp: dict, is_root: bool) -> None:
    with _lock:
        _pending.setdefault(sp["trace_id"], []).append(sp)
        batch = _pending.pop(sp["trace_id"]) if is_root else None
        if len(_pending) > 500:  # orphaned children (root never finished): drop oldest
            _pending.pop(next(iter(_pending)))
    if not batch:
        return
    if _store is not None:
        try:
            _store.add_spans(batch)
        except Exception:
            pass
    if EXPORT:
        _ensure_exporter()
        try:
            _export_q.put_nowait(batch)
        except queue.Full:
            _export_state["dropped"] += len(batch)


def _ensure_exporter() -> None:
    global _exporter_started
    if _exporter_started:
        return
    _exporter_started = True
    threading.Thread(target=_export_loop, name="otlp-exporter", daemon=True).start()


def _iso_ns(iso: str) -> str:
    return str(int(datetime.fromisoformat(iso).timestamp() * 1e9))


def to_otlp(spans: list[dict]) -> dict:
    out = []
    for s in spans:
        start = int(_iso_ns(s["start"]))
        out.append({"traceId": s["trace_id"], "spanId": s["span_id"], "parentSpanId": s.get("parent_id") or "",
                    "name": s["name"], "kind": 1, "startTimeUnixNano": str(start),
                    "endTimeUnixNano": str(start + int(s["duration_ms"] * 1e6)),
                    "status": {"code": 2 if s.get("status") == "error" else 1},
                    "attributes": [{"key": k, "value": {"stringValue": str(v)}} for k, v in s.get("attrs", {}).items()]
                    + [{"key": "cha.kind", "value": {"stringValue": s.get("kind", "stage")}}]})
    return {"resourceSpans": [{"resource": {"attributes": [
        {"key": "service.name", "value": {"stringValue": "cha-bagan-ops"}},
        {"key": "service.instance.id", "value": {"stringValue": SERVICE}}]},
        "scopeSpans": [{"scope": {"name": "cha-bagan.self"}, "spans": out}]}]}


def _export_loop() -> None:
    backoff_until = 0.0
    while True:
        batch = _export_q.get()
        if time.time() < backoff_until:          # collector down: count and drop, retry later
            _export_state["dropped"] += len(batch)
            continue
        try:
            req = urllib.request.Request(f"{COLLECTOR_URL}/v1/traces", data=json.dumps(to_otlp(batch)).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=2.0):
                pass
            _export_state["exported"] += len(batch)
            _export_state["collector_reachable"] = True
        except Exception as e:
            _export_state["dropped"] += len(batch)
            _export_state["collector_reachable"] = False
            _export_state["last_error"] = type(e).__name__
            backoff_until = time.time() + 30


def export_state() -> dict[str, Any]:
    return {"enabled": EXPORT, "collector_url": COLLECTOR_URL, **_export_state}


def snapshot() -> dict[str, Any]:
    with _lock:
        counters = [{"name": n, "labels": dict(l), "value": v} for (n, l), v in _counters.items()]
        hist = []
        for (n, l), vals in _hist.items():
            s = sorted(vals)
            hist.append({"name": n, "labels": dict(l), "count": len(s), "sum": round(sum(s), 4),
                         "p50_ms": round(s[len(s) // 2] * 1000, 2), "p95_ms": round(s[int(len(s) * 0.95) - 1 if len(s) > 1 else 0] * 1000, 2)})
    return {"instance": SERVICE, "counters": counters, "histograms": sorted(hist, key=lambda h: -h["count"])}


def prometheus(extra_gauges: dict[str, float] | None = None) -> str:
    lines: list[str] = []
    lbl = lambda d: "{" + ",".join(f'{k}="{v}"' for k, v in [("instance", SERVICE), *d]) + "}"
    with _lock:
        names = sorted({n for n, _ in _counters})
        for n in names:
            lines.append(f"# TYPE {n} counter")
            for (cn, l), v in _counters.items():
                if cn == n:
                    lines.append(f"{n}{lbl(l)} {v}")
        hnames = sorted({n for n, _ in _hist})
        for n in hnames:
            lines.append(f"# TYPE {n} histogram")
            for (hn, l), vals in _hist.items():
                if hn != n:
                    continue
                for b in BUCKETS:
                    lines.append(f"{n}_bucket{lbl((*l, ('le', str(b))))} {sum(1 for x in vals if x <= b)}")
                lines.append(f"{n}_bucket{lbl((*l, ('le', '+Inf')))} {len(vals)}")
                lines.append(f"{n}_sum{lbl(l)} {round(sum(vals), 6)}")
                lines.append(f"{n}_count{lbl(l)} {len(vals)}")
    for n, v in (extra_gauges or {}).items():
        lines.append(f"# TYPE {n} gauge")
        lines.append(f"{n}{lbl(())} {v}")
    return "\n".join(lines) + "\n"


def traces(store, limit_spans: int = 300) -> list[dict[str, Any]]:
    """Group the newest spans from the shared store into traces (root first)."""
    spans = store.recent_spans(limit_spans)
    by: dict[str, list[dict]] = {}
    for s in spans:
        by.setdefault(s["trace_id"], []).append(s)
    out = []
    for tid, ss in by.items():
        ss.sort(key=lambda s: s["start"])
        root = next((s for s in ss if not s.get("parent_id")), ss[0])
        out.append({"trace_id": tid, "root": root["name"], "service": root.get("service"),
                    "start": root["start"], "duration_ms": root["duration_ms"],
                    "status": "error" if any(s["status"] == "error" for s in ss) else "ok",
                    "spans": [{k: s[k] for k in ("trace_id", "span_id", "parent_id", "name", "service", "start", "duration_ms", "status", "attrs")}
                              for s in ss]})
    out.sort(key=lambda t: t["start"], reverse=True)
    return out
