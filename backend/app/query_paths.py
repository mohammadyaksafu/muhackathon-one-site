"""Section 14C - telemetry is queried through two independent paths, with automatic failover.

  primary : the signal backends the Collector writes to (Prometheus / Loki / Tempo, over HTTP)
  backup  : the platform's own collected store + the replayed scenario data (no network)

Every query tries the primary first; if it is unreachable, errors, or is switched off by the
drill, the backup answers and the failover is recorded (kv 'query_paths') so the console and
/telemetry/paths can show it. Self-polling is bounded: a failed primary is not retried for
COOLDOWN seconds.
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable

from app.adapters.store import Store

PRIMARY = {
    "metrics": (os.environ.get("CHA_PROM_URL", "http://localhost:9090"), "/api/v1/query?query=" + urllib.parse.quote("up")),
    "logs": (os.environ.get("CHA_LOKI_URL", "http://localhost:3100"), "/loki/api/v1/labels"),
    "traces": (os.environ.get("CHA_TEMPO_URL", "http://localhost:3200"), "/api/search?limit=5"),
}
COOLDOWN = 20.0   # seconds a failed primary is skipped (bounded self-polling)


def _http_json(url: str, timeout: float = 2.5) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        body = r.read()
    return json.loads(body) if body else {}


class QueryPaths:
    def __init__(self, store: Store, backup: Callable[[str], dict[str, Any]] | None = None):
        self.store = store
        self.backup = backup or self._backup_default

    def _state(self) -> dict[str, Any]:
        return self.store.get_kv("query_paths") or {"failovers": 0, "signals": {}}

    def drill(self, primary_down: bool, actor: str) -> dict[str, Any]:
        st = self._state()
        st["primary_down_drill"] = primary_down
        st["drill_by"] = actor
        self.store.set_kv("query_paths", st)
        self.store.add_event("platform", "query_path_drill", actor=actor,
                             note=f"primary query path {'switched OFF (drill)' if primary_down else 'restored'}")
        return st

    def _backup_default(self, signal: str) -> dict[str, Any]:
        counts = self.store.collected_counts()
        return {"source": "local store (collected signals + replayed scenario data)",
                "result": {"collected": counts.get(signal, 0)}}

    def query(self, signal: str) -> dict[str, Any]:
        base, path = PRIMARY[signal]
        st = self._state()
        sig = st["signals"].get(signal, {})
        now = time.time()
        used, primary, err = None, {"url": base + path, "ok": False}, None
        skip = st.get("primary_down_drill") or (sig.get("primary_failed_at") and now - sig["primary_failed_at"] < COOLDOWN)
        if skip:
            err = "drill: primary switched off" if st.get("primary_down_drill") else f"cool-down after failure ({COOLDOWN:.0f}s, bounded polling)"
        else:
            t0 = time.time()
            try:
                data = _http_json(base + path)
                primary.update(ok=True, ms=int((time.time() - t0) * 1000), sample=_summ(signal, data))
                used = "primary"
                sig.pop("primary_failed_at", None)
            except Exception as e:
                err = f"{type(e).__name__}: {str(e)[:120]}"
                sig["primary_failed_at"] = now
        if used is None:
            primary["error"] = err
            back = self.backup(signal)
            used = "backup"
            if sig.get("last_used") != "backup":
                st["failovers"] = int(st.get("failovers", 0)) + 1
                sig["failover_at"] = datetime.now(timezone.utc).isoformat()
            out = {"signal": signal, "used": "backup", "failover": True, "primary": primary, "backup": {"ok": True, **back}}
        else:
            out = {"signal": signal, "used": "primary", "failover": False, "primary": primary,
                   "backup": {"ok": True, "source": "local store (standing by)"}}
        sig["last_used"] = used
        st["signals"][signal] = sig
        self.store.set_kv("query_paths", st)
        return out

    def status(self) -> dict[str, Any]:
        rows = [self.query(s) for s in PRIMARY]
        st = self._state()
        return {"paths": rows, "failovers_total": st.get("failovers", 0),
                "primary_down_drill": bool(st.get("primary_down_drill")),
                "note": "primary = Collector-fed backends (Prometheus, Loki, Tempo); backup = the platform's local store. "
                        "Failover is automatic; a failed primary is skipped for a bounded cool-down."}


def _summ(signal: str, data: Any) -> str:
    try:
        if signal == "metrics":
            res = data["data"]["result"]
            return f"{len(res)} series for up: " + ", ".join(f"{r['metric'].get('job')}={r['value'][1]}" for r in res[:4])
        if signal == "logs":
            return f"{len(data.get('data') or [])} labels"
        if signal == "traces":
            return f"{len(data.get('traces') or [])} recent traces"
    except Exception:
        pass
    return "ok"
