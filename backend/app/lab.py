"""Live mesh lab: a real failure from a real Git change, detected and fixed on live data.

docker-compose.lab.yml runs a small real mesh next to the platform:

    GitHub repo (DestinationRule) --GitOps sync--> Envoy sidecar --> ledger (200 ms)
    loadgen (payments-api, ~120 req/s) ------------^

The worker calls `tick(svc)` every LAB_INTERVAL seconds. Each tick:

  1. samples Envoy's admin counters (requests, 5xx, pool-overflow) into the shared store;
  2. DETECT: when the 5xx rate burns the error budget at or above the page threshold
     (14.4x of a 99.9% objective = 1.44%) for two samples in a row, it builds a scenario
     from what really happened - Envoy counters, the access log, the GitOps sync log and
     the repo's commit history (field-level diffs) - saves it as LAB-n, and runs the same
     pipeline as every other incident (indicator -> attribution -> safety chain) plus the
     bounded agent on that live scenario;
  3. ACT: a human change waits for approval (30-min human-change hold); a bot change at
     autonomy L3 is executed by the agent through the outbox -> a real revert PR, merged;
  4. VERIFY: after the revert syncs, it re-measures the same 5xx rate on fresh traffic and
     verifies (and closes) or records a failed recovery.

Nothing here is simulated: if the lab is off or GitHub is not configured the tick says so
and does nothing.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.adapters.fixtures import LAB_DIR
from app.adapters.remediation.github_lab import GitHub, GitHubError

ENVOY = os.environ.get("MESH_LAB_ENVOY", "http://envoy:9901")
LEDGER = os.environ.get("MESH_LAB_LEDGER", "http://ledger:8080")
ACCESS_LOG = os.environ.get("MESH_LAB_ACCESS_LOG", "/lab/logs/access.log")
SYNC_STATE = os.environ.get("MESH_LAB_SYNC_STATE", "/lab/state/sync.json")
PATH = os.environ.get("MESH_LAB_PATH", "mesh/destinationrules/ledger-service.yaml")
CLUSTER = "outbound|8080||ledger-service.lab.svc.cluster.local"
FIELDS = {"maxConnections": "trafficPolicy.connectionPool.tcp.maxConnections",
          "http1MaxPendingRequests": "trafficPolicy.connectionPool.http.http1MaxPendingRequests"}
INTERVAL = float(os.environ.get("LAB_INTERVAL", "15"))
MIN_REQUESTS = 50
VERIFY_SECONDS = 40          # fresh traffic measured after the revert is live
VERIFY_TIMEOUT = 300         # no sync / no recovery within this after the merge -> failed recovery
_agent_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _get_json(url: str, timeout: float = 3) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read())


# ---------------------------------------------------------------- observe
def envoy_counters() -> Optional[dict[str, float]]:
    """Envoy admin counters for the sidecar (None when the lab is not running)."""
    try:
        d = _get_json(f"{ENVOY}/stats?format=json&filter=(downstream_rq_total|downstream_rq_5xx|"
                      "upstream_cx_overflow|upstream_rq_pending_overflow|upstream_cx_active|cx_open|rq_pending_open)")
    except Exception:
        return None
    s = {x["name"]: x.get("value", 0) for x in d.get("stats", []) if "value" in x}

    def pick(suffix: str, scope: str = "cluster.") -> float:
        return float(next((v for k, v in s.items() if k.startswith(scope) and k.endswith(suffix)), 0))
    return {"total": float(s.get("http.ingress.downstream_rq_total", 0)),
            "err": float(s.get("http.ingress.downstream_rq_5xx", 0)),
            "cxo": pick(".upstream_cx_overflow"), "rpo": pick(".upstream_rq_pending_overflow"),
            "active": pick(".upstream_cx_active"), "cx_open": pick("default.cx_open"),
            "rq_pending_open": pick("default.rq_pending_open")}


def sync_state() -> dict[str, Any]:
    try:
        with open(SYNC_STATE) as f:
            return json.load(f)
    except Exception:
        return {}


def ledger_ready() -> int:
    try:
        return 1 if _get_json(f"{LEDGER}/healthz", 2).get("ok") else 0
    except Exception:
        return 0


def rate(samples: list[dict], since: float, until: Optional[float] = None) -> dict[str, float]:
    """5xx rate between the sample nearest `since` and the last sample at/before `until`."""
    if not samples:
        return {"total": 0, "err": 0, "rate": 0.0, "overflow": 0}
    until = until or samples[-1]["t"]
    end = [s for s in samples if s["t"] <= until + 0.1]
    start = [s for s in samples if s["t"] <= since + 0.1]
    if not end:
        return {"total": 0, "err": 0, "rate": 0.0, "overflow": 0}
    a, b = (start[-1] if start else samples[0]), end[-1]
    if b["total"] < a["total"]:            # Envoy restarted: counters reset
        a = {k: 0 for k in a}
    tot, err = b["total"] - a["total"], b["err"] - a["err"]
    return {"total": tot, "err": err, "rate": err / tot if tot else 0.0,
            "overflow": (b["cxo"] - a["cxo"]) + (b["rpo"] - a["rpo"]), "seconds": b["t"] - a["t"]}


def threshold(svc) -> float:
    from app.config import page_threshold, service_objective
    return page_threshold(svc.slo) * (1 - service_objective(svc.slo, "payments-api"))


# ---------------------------------------------------------------- the repo's history
def revisions(gh: GitHub, cache: dict) -> list[dict]:
    """Field-level config revisions from the repo's real commit history (newest first)."""
    commits = gh.commits(PATH, n=10)
    out: list[dict] = []
    texts: dict[str, Optional[str]] = {}

    def text(ref: str) -> Optional[str]:
        if ref not in texts:
            texts[ref] = gh.text_at(PATH, ref)
        return texts[ref]

    for i, c in enumerate(commits):
        sha = c["sha"]
        if sha in cache:
            out += cache[sha]
            continue
        parent = commits[i + 1]["sha"] if i + 1 < len(commits) else ((c.get("parents") or [{}])[0].get("sha"))
        new, old = text(sha) or "", (text(parent) if parent else None) or ""
        revs = []
        for key, field in FIELDS.items():
            nv, ov = _val(new, key), _val(old, key)
            if nv is not None and ov is not None and nv != ov:
                author = ((c.get("commit") or {}).get("author") or {}).get("name") or "unknown"
                revs.append({
                    "id": f"CFG-{sha[:7]}-{key[:6]}", "repository": gh.repo, "path": PATH,
                    "object_kind": "DestinationRule", "object_name": "ledger-service", "field": field,
                    "previous_value": ov, "current_value": nv, "commit_sha": sha[:12],
                    "author": author, "committed_at": c["commit"]["committer"]["date"].replace("Z", "+00:00"),
                    "message": (c["commit"]["message"] or "").splitlines()[0][:200], "is_emergency": False,
                    "url": c.get("html_url")})
        cache[sha] = revs
        out += revs
    return out


def _val(text: str, key: str) -> Optional[str]:
    m = re.search(rf"^\s*{key}:\s*(\S+)", text, re.M)
    return m.group(1) if m else None


# ---------------------------------------------------------------- build the live scenario
def _access_lines(t0: datetime, t1: datetime, max_bytes: int = 16 * 1024 * 1024) -> list[dict]:
    try:
        size = os.path.getsize(ACCESS_LOG)
        with open(ACCESS_LOG, "rb") as f:
            f.seek(max(0, size - max_bytes))
            raw = f.read().decode(errors="replace").splitlines()[1:]
    except OSError:
        return []
    out = []
    for line in raw:
        try:
            d = json.loads(line)
            ts = datetime.fromisoformat(d["start_time"].replace("Z", "+00:00"))
        except Exception:
            continue
        if t0 <= ts <= t1:
            d["_ts"] = ts
            out.append(d)
    return out


POOL_VALUES = (10, 20, 30, 50, 100, 200)
BOT_AUTHOR = {"name": "ci-bot-chaos", "email": "ci-bot-chaos@users.noreply.github.com"}


def change_pool(value: int, bot: bool, actor: str, gh: Optional[GitHub] = None) -> dict[str, Any]:
    """The console's "change it" card: commit `maxConnections: <value>` to the lab repo's main
    branch, exactly what scripts/break.sh does from a terminal. As a bot the commit author is
    ci-bot-chaos (at L3 the agent may fix it alone); otherwise the signed-in operator, so the
    human-change hold applies. The GitOps sync applies it to Envoy within ~10 s."""
    from app.adapters.remediation.github_lab import set_field
    if value not in POOL_VALUES:
        raise ValueError(f"maxConnections must be one of {POOL_VALUES}")
    gh = gh or GitHub()
    if not gh.configured:
        raise GitHubError("MESH_LAB_REPO / MESH_LAB_TOKEN are not set (mesh-lab/.env)")
    text, blob = gh.file(PATH)
    new, old = set_field(text, FIELDS["maxConnections"], str(value))
    if old is None:
        raise GitHubError(f"maxConnections not found in {PATH}")
    if old == str(value):
        return {"changed": False, "value": value, "detail": f"maxConnections is already {value}"}
    who = BOT_AUTHOR if bot else {"name": actor, "email": f"{re.sub(r'[^A-Za-z0-9._-]', '', actor) or 'operator'}@users.noreply.github.com"}
    msg = f"tune ledger pool: maxConnections {value}" if value < int(old) else f"restore ledger pool: maxConnections {value}"
    r = gh.put(PATH, new, blob, "main", msg, author=who)
    c = (r or {}).get("commit") or {}
    return {"changed": True, "before": int(old), "value": value, "author": who["name"], "bot": bot,
            "sha": c.get("sha"), "url": c.get("html_url"), "message": msg}


def build_scenario(svc, n: int, samples: list[dict], onset: float, gh: GitHub) -> dict[str, Any]:
    end = _now()
    start = min(datetime.fromtimestamp(onset - 60, timezone.utc), end - timedelta(seconds=90))
    start = max(start, end - timedelta(minutes=5))
    lines = _access_lines(start, end)
    rows = [[int((d["_ts"] - start).total_seconds()), d.get("path") or "/", "payments-api",
             "error" if str(d.get("response_code", "0")).startswith("5") else "success", 1, False,
             d.get("response_flags") == "RL", int(d.get("duration_ms") or 0)] for d in lines]
    r = rate(samples, start.timestamp())
    last = samples[-1] if samples else {}
    first = next((s for s in reversed(samples) if s["t"] <= start.timestamp()), samples[0] if samples else {})
    W = {"window_start": start.isoformat(), "window_end": end.isoformat()}
    cl = {"cluster": CLUSTER, "reporter": "source", "workload": "payments-api"}
    metrics = [
        {"id": "MET-L1", "name": "http_requests_total", "labels": {"service": "payments-api", "source": "envoy-sidecar"}, **W, "value": int(r["total"])},
        {"id": "MET-L2", "name": "http_requests_errors_total", "labels": {"service": "payments-api", "source": "envoy-sidecar"}, **W, "value": int(r["err"])},
        {"id": "MET-L3", "name": "envoy_cluster_upstream_cx_overflow", "labels": cl, **W, "value": int(last.get("cxo", 0) - first.get("cxo", 0))},
        {"id": "MET-L4", "name": "envoy_cluster_upstream_rq_pending_overflow", "labels": cl, **W, "value": int(last.get("rpo", 0) - first.get("rpo", 0))},
        {"id": "MET-L5", "name": "envoy_cluster_upstream_cx_active", "labels": {"cluster": CLUSTER, "workload": "payments-api"}, **W, "value": int(last.get("active", 0))},
        {"id": "MET-L6", "name": "envoy_cluster_circuit_breakers_default_rq_pending_open", "labels": {"cluster": CLUSTER, "workload": "payments-api"}, **W, "value": int(last.get("rq_pending_open", 0))},
    ]
    flags: dict[tuple, int] = {}
    for d in lines:
        code = str(d.get("response_code", ""))
        if code.startswith("5"):
            k = (code, d.get("response_flags") or "-")
            flags[k] = flags.get(k, 0) + 1
    for i, ((code, flag), cnt) in enumerate(sorted(flags.items(), key=lambda x: -x[1])[:4], start=7):
        metrics.append({"id": f"MET-L{i}", "name": "istio_requests_total", "labels": {
            "reporter": "source", "source_workload": "payments-api", "destination_service": "ledger-service",
            "response_code": code, "response_flags": flag}, **W, "value": cnt})
    metrics.append({"id": "MET-L11", "name": "kube_deployment_status_replicas_ready",
                    "labels": {"deployment": "ledger-service", "source": "ledger /healthz probe"}, **W, "value": ledger_ready()})

    errs = [d for d in lines if str(d.get("response_code", "")).startswith("5")]
    step = max(1, len(errs) // 12)
    logs = [{"id": f"LOG-L{i}", "timestamp": d["_ts"].isoformat(), "service": "payments-api", "level": "warn",
             "message": json.dumps({k: v for k, v in d.items() if k != "_ts"}), "trace_id": d.get("request_id")}
            for i, d in enumerate(errs[::step][:12], start=1)]
    st = sync_state()
    for j, h in enumerate(st.get("history") or [], start=1):
        at = datetime.fromtimestamp(h["at"], timezone.utc)
        if at >= start - timedelta(minutes=30):
            logs.append({"id": f"LOG-S{j}", "timestamp": at.isoformat(), "service": "gitops-sync", "level": "info",
                         "message": f"applied {h['sha'][:12]} to the payments-api sidecar: {h['limits']} ({h.get('message', '')})"})

    revs: list[dict] = []
    note = None
    if gh.configured:
        cache = svc.store.get_kv("lab_rev_cache") or {}
        try:
            revs = revisions(gh, cache)
            svc.store.set_kv("lab_rev_cache", dict(list(cache.items())[-50:]))
        except GitHubError as e:
            note = str(e)[:200]
    else:
        note = "MESH_LAB_REPO / MESH_LAB_TOKEN not set: no change history available"
    return {
        "scenario": f"LAB-{n}",
        "title": "LIVE: payments-api -> ledger-service 503s through the Envoy sidecar",
        "window": {"start": start.isoformat(), "end": end.isoformat(),
                   "requests_per_second": round(r["total"] / max(1.0, r.get("seconds") or 1), 1)},
        "context": {
            "services": [{"id": "payments-api", "owner": "TEAM-PAYMENTS", "edge_path": True},
                         {"id": "ledger-service", "owner": "TEAM-LEDGER", "edge_path": True},
                         {"id": "gitops-sync", "owner": "TEAM-PLATFORM", "edge_path": False}],
            "edge_path": ["payments-api", ["ledger-service"]],
            "controllers": [{"name": "lab-gitops-sync", "kind": "gitops", "self_heal": False, "path": PATH,
                             "note": "applies main to the Envoy sidecar every 10 s: fix it in Git, not in the proxy"}],
            "decision_time": end.isoformat(), "declared_emergency_pattern": "^EMERGENCY-",
            "live": True, "repo": gh.repo, "history_note": note,
        },
        "request_observations": {"columns": ["timestamp", "route", "service", "outcome", "attempt_number",
                                             "is_canary", "mesh_rejected", "latency_ms"], "rows": rows},
        "metric_series": metrics, "log_lines": logs, "trace_spans": [],
        "config_revisions": revs,
        "errata": "live lab data: Envoy admin counters, the Envoy access log, the GitOps sync log and the "
                  "GitHub commit history; no distributed tracing in the lab (trace_spans empty)",
    }


# ---------------------------------------------------------------- the platform's response
def _autonomy(svc) -> str:
    from app.config import load_agent
    return (svc.store.get_kv("agent_autonomy") or {}).get("level") or \
        (load_agent().get("autonomy", {}) or {}).get("default", "L1")


def _agent(svc, tid: str, on_progress):
    from app.agent import BoundedAgent
    from app.adapters.planner import make_planner
    from app.config import load_agent
    from app.config import exclusion_cfg, page_threshold, service_objective
    cfg = dict(load_agent())
    cfg["_slo"] = {"objective": service_objective(svc.slo), "exclusions": exclusion_cfg(svc.slo),
                   "page_threshold": page_threshold(svc.slo),
                   "human_change_hold_minutes": svc.slo.get("safety", {}).get("human_change_hold_minutes", 30)}

    def used() -> int:
        cutoff = time.time() - 3600
        return sum(1 for t in (svc.store.get_kv("agent_actions") or {}).get("at", []) if t >= cutoff)

    def record(key: str) -> None:
        cutoff = time.time() - 3600
        st = svc.store.get_kv("agent_actions") or {}
        svc.store.set_kv("agent_actions", {"at": [t for t in st.get("at", []) if t >= cutoff] + [time.time()]})
        svc.store.add_event("platform", "agent_action_executed", actor="agent", note=f"L3 action {key} (live lab)")

    killed = lambda: bool((svc.store.get_kv("agent_kill") or {}).get("on"))   # noqa: E731
    planner, note = make_planner("auto")
    return BoundedAgent(cfg, kill_switch=killed(), autonomy=_autonomy(svc), kill_check=killed,
                        on_step=lambda _s: time.sleep(0.4), actions_last_hour=used, on_action=record,
                        planner=planner, on_progress=on_progress), note


def open_incident(svc, samples: list[dict], onset: float, gh: Optional[GitHub] = None) -> dict[str, Any]:
    gh = gh or GitHub()
    st = svc.store.get_kv("lab_state") or {}
    n = int(st.get("n", 0)) + 1
    sid, iid = f"LAB-{n}", f"INC-LAB-{n}"
    raw = build_scenario(svc, n, samples, onset, gh)
    LAB_DIR.mkdir(parents=True, exist_ok=True)
    (LAB_DIR / f"scenario-{sid}.compact.json").write_text(json.dumps(raw), encoding="utf-8")
    svc.store.set_kv("lab_state", {**st, "n": n, "open": iid, "opened_at": time.time()})
    r = rate(samples, onset - 1)
    svc.store.add_event(iid, "lab_detected", actor="lab-detector",
                        note=f"live: Envoy 5xx {r['rate']:.1%} of {int(r['total'])} requests since onset "
                             f"(page threshold {threshold(svc):.2%}); pool overflow +{int(r['overflow'])}")
    inc = svc.ingest(sid)
    lvl = _autonomy(svc)
    inc["lab"] = {"repo": gh.repo, "path": PATH, "detected_at": _now().isoformat(), "onset": onset,
                  "threshold": threshold(svc), "autonomy": lvl,
                  "cause_url": next((c.get("url") for c in raw["config_revisions"]
                                     if c["commit_sha"] == (inc.get("attribution") or {}).get("change_event")), None),
                  "history_note": raw["context"].get("history_note")}
    svc.store.put_incident(inc)
    # the agent investigates the same live scenario and decides whether it may act
    tid = f"TRJ-{sid}-{secrets.token_hex(4)}"
    threading.Thread(target=_run_agent, args=(svc, sid, iid, tid), name=f"lab-agent-{sid}", daemon=True).start()
    inc["lab"]["trajectory"] = tid
    svc.store.put_incident(inc)
    return inc


def _run_agent(svc, sid: str, iid: str, tid: str) -> None:
    with _agent_lock:
        note_box: dict[str, Any] = {}

        def save(t) -> None:
            d = t.to_dict()
            d["updated"] = time.time()
            d["started_by"] = "lab-detector"
            if note_box.get("note") and not d.get("planner_fallback"):
                d["planner_fallback"] = note_box["note"]
            svc.store.put_trajectory(tid, d)
        try:
            agent, note_box["note"] = _agent(svc, tid, save)
            traj = agent.run(sid, tid=tid).to_dict()
        except Exception as e:
            traj = {"id": tid, "scenario": sid, "status": "done", "disposition": "escalated",
                    "stopped_reason": f"agent crashed: {e}", "steps": []}
            svc.store.put_trajectory(tid, traj)
        traj["incident"] = iid
        p = traj.get("proposal") or {}
        inc = svc.get(iid) or {}
        svc.store.set_kv(f"agent_proposal:{iid}", {
            "trajectory": tid, "planner": traj.get("planner"), "model": traj.get("model"),
            "disposition": traj.get("disposition"), "action": p.get("action"), "severity": p.get("severity"),
            "reason": traj.get("stopped_reason"), "steps": len(traj.get("steps") or []),
            "refused": sum(1 for s in traj.get("steps") or [] if s.get("status") == "refused"),
            "incident_status": inc.get("status"), "at": traj.get("finished_at")})
        svc.store.add_event(iid, "agent_proposal", actor="agent",
                            note=f"{tid} ({traj.get('planner')}): {p.get('action') or 'no action'} -> {traj.get('disposition')}")
        if inc.get("status") == "EXECUTING":
            if traj.get("disposition") == "executed_L3":
                svc.store.add_event(iid, "lab_agent_acts", actor="agent",
                                    note="L3 + the safety chain said auto (bot change): the agent opens and merges the revert PR")
                try:
                    svc.execute(iid, f"lab-{iid}-{tid[-8:]}", actor="agent")
                except Exception as e:
                    svc.store.add_event(iid, "action_retry", actor="agent", note=f"execute failed: {e}")
            else:   # the agent did not act (L1/L2, kill switch, or it asked): a human approves
                inc["status"] = "AWAITING_APPROVAL"
                inc["approval"] = svc._approval_window()
                inc["plan"]["requires_approval"], inc["plan"]["auto_executable"] = True, False
                why = f"the agent ran at {traj.get('autonomy')} and did not act ({traj.get('disposition')}); a human approves the revert PR"
                inc["plan"]["disposition_reason"] = why
                svc.store.put_incident(inc)
                svc.store.add_event(iid, "approval_requested", actor="agent", note=why)


def _verify(svc, inc: dict[str, Any], samples: list[dict]) -> None:
    iid, lab, rem = inc["id"], inc["lab"], inc.get("remediation") or {}
    now = time.time()
    lab.setdefault("merged_seen_at", now)
    st = sync_state()
    want = str((inc.get("attribution") or {}).get("previous_value"))
    key = (inc.get("attribution") or {}).get("field", "").rsplit(".", 1)[-1]
    live = str((st.get("limits") or {}).get(key)) == want
    if live and not lab.get("synced_at"):
        lab["synced_at"] = max(float(st.get("synced_at") or now), lab["merged_seen_at"] - 15)
        svc.store.add_event(iid, "lab_synced", actor="gitops-sync",
                            note=f"the revert is live on the sidecar: {key}={want} (commit {str(st.get('synced_sha'))[:12]})")
    timeout = now - lab["merged_seen_at"] > VERIFY_TIMEOUT
    since = float(lab.get("synced_at") or 0) + 5
    if not timeout and (not lab.get("synced_at") or now - since < VERIFY_SECONDS):
        svc.store.put_incident(inc)
        return
    r = rate(samples, since) if lab.get("synced_at") else {"total": 0, "err": 0, "rate": 1.0, "overflow": 0}
    ok = bool(lab.get("synced_at")) and r["total"] >= MIN_REQUESTS and r["rate"] < threshold(svc)
    lab["verification"] = {"at": _now().isoformat(), "seconds": round(r.get("seconds") or 0), "requests": int(r["total"]),
                           "errors": int(r["err"]), "rate": r["rate"], "overflow": int(r["overflow"]),
                           "threshold": threshold(svc), "synced": bool(lab.get("synced_at")), "recovered": ok}
    inc["simulated_recovered"] = ok
    svc.store.put_incident(inc)
    out = svc.verify(iid)
    if ok and out.get("status") == "VERIFYING":
        svc.close(iid, "lab-verifier")
    st2 = svc.store.get_kv("lab_state") or {}
    if st2.get("open") == iid:
        svc.store.set_kv("lab_state", {**st2, "open": None})


def tick(svc) -> dict[str, Any]:
    c = envoy_counters()
    if c is None:
        return {"lab": "off"}
    now = time.time()
    samples = (svc.store.get_kv("lab_samples") or {}).get("s", [])
    samples = [s for s in samples if now - s["t"] < 3600] + [{"t": now, **c}]
    samples = samples[-300:]
    svc.store.set_kv("lab_samples", {"s": samples})
    th = threshold(svc)
    st = svc.store.get_kv("lab_state") or {}
    # verification of an applied revert
    if st.get("open"):
        inc = svc.get(st["open"]) or {}
        if inc.get("status") == "VERIFYING" and inc.get("lab") and (inc.get("remediation") or {}).get("applied"):
            _verify(svc, inc, samples)
            return {"lab": "verifying", "incident": inc["id"]}
        if inc.get("status") in (None, "RESOLVED") or (inc.get("recovery") or {}).get("verified"):
            svc.store.set_kv("lab_state", {**st, "open": None})
        elif inc.get("status") in ("ESCALATED", "NEEDS_REVIEW") and len(samples) >= 3 and                 rate(samples, samples[-3]["t"])["rate"] < th:
            # a human owns it and the mesh is healthy again: the next failure gets a new incident
            svc.store.set_kv("lab_state", {**st, "open": None})
            svc.store.add_event(inc["id"], "lab_cleared", actor="lab-detector",
                                note="the live 5xx rate is back under the page threshold; the detector re-arms")
        return {"lab": "incident open", "incident": st["open"]}
    # detection: two consecutive intervals at or above the page threshold
    if len(samples) < 3:
        return {"lab": "warming up"}
    last = rate(samples, samples[-2]["t"])
    prev = rate(samples[:-1], samples[-3]["t"])
    hot = lambda r: r["total"] >= MIN_REQUESTS / 4 and r["rate"] >= th   # noqa: E731
    if hot(last) and hot(prev):
        onset = samples[-3]["t"]
        for i in range(len(samples) - 3, 0, -1):          # walk back to the first bad interval
            if hot(rate(samples[:i + 1], samples[i - 1]["t"])):
                onset = samples[i - 1]["t"]
            else:
                break
        inc = open_incident(svc, samples, onset)
        return {"lab": "incident opened", "incident": inc["id"]}
    return {"lab": "healthy", "rate": last["rate"]}


def status(svc) -> dict[str, Any]:
    """What the console's Live Lab card shows."""
    samples = (svc.store.get_kv("lab_samples") or {}).get("s", [])
    st = svc.store.get_kv("lab_state") or {}
    sync = sync_state()
    now = time.time()
    series = []
    for a, b in zip(samples, samples[1:]):
        if now - b["t"] > 900:
            continue
        tot = b["total"] - a["total"]
        if tot < 0:
            continue
        series.append({"t": b["t"], "rps": round(tot / max(1, b["t"] - a["t"]), 1),
                       "rate": round((b["err"] - a["err"]) / tot, 4) if tot else 0.0})
    gh = GitHub()
    on = bool(samples) and now - samples[-1]["t"] < 60
    return {"running": on, "repo": gh.repo or None, "github": gh.configured,
            "repo_url": f"https://github.com/{gh.repo}" if gh.repo else None, "path": PATH,
            "threshold": threshold(svc), "series": series, "open": st.get("open"), "count": st.get("n", 0),
            "sync": {k: sync.get(k) for k in ("synced_sha", "synced_at", "limits", "ok", "error", "checked_at")}
                    | {"history": (sync.get("history") or [])[:6]}}
