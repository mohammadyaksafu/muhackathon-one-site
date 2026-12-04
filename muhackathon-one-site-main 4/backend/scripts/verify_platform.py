"""Platform checks: R17 worker + outbox, swap-live adapters, R11 real Git saga,
R7 Collector faults, R13 the platform's own telemetry.

Runs on a throw-away store and Git repo; starts the REAL worker as a separate
process (python -m app.worker) to prove the queue drains outside the API.

    python -I scripts/verify_platform.py     (exit code 1 if any check fails)
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="cha-platform-"))
os.environ["CHA_DB"] = str(TMP / "platform.db")
os.environ["CHA_MESH_REPO"] = str(TMP / "mesh-repo")
os.environ["CHA_OTLP_EXPORT"] = "0"
os.environ.pop("CHA_REASONING", None)
os.environ.pop("CHA_REMEDIATION", None)
sys.path.insert(0, str(ROOT))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from app import analysis as an, collect_faults as cf, telemetry  # noqa: E402
from app import worker as wk  # noqa: E402
from app.adapters.store import Store  # noqa: E402
from app.service import IncidentService  # noqa: E402

results: list[tuple[str, str, bool, str]] = []


def check(group: str, what: str, ok, detail: str = "") -> None:
    results.append((group, what, bool(ok), detail))


def wait_for(fn, timeout: float = 20.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.25)
    return False


def r17_worker_outbox() -> None:
    store = Store(os.environ["CHA_DB"])
    telemetry.init(store, "verify")
    api = IncidentService(store=store, worker_mode="external")
    api.worker_cfg.update(request_wait_seconds=0, queue_age_alert_seconds=1, stall_seconds=3)
    api.ingest("A")
    api.approve("INC-A", actor="sre")
    t0 = time.time()
    inc = api.execute("INC-A", "k-outbox-1", actor="sre")
    row = store.outbox_by_key("k-outbox-1")
    check("R17", "Execute with the worker stopped: request returns at once, action waits in the outbox",
          inc["status"] == "EXECUTING" and row["status"] == "pending" and time.time() - t0 < 2,
          f"status {inc['status']}, outbox {row['status']}, {time.time() - t0:.2f}s")
    hist = [h["event_type"] for h in api.history("INC-A")]
    check("R17", "outbox row + incident change + history written in one transaction",
          "action_queued" in hist and (api.get("INC-A").get("outbox") or {}).get("id") is None
          or (api.get("INC-A").get("outbox") or {}).get("key") == "k-outbox-1", f"history tail {hist[-2:]}")
    time.sleep(1.3)
    st = wk.status(api)
    mh = an.meta_health(api.list(), worker_ok=not st["stalled"], worker=st)
    alert = next(a for a in mh["alerts"] if a["id"] == "worker_stall_or_queue_age")
    check("R17/R13", "worker stall / queue age alert FIRES while the worker is down", alert["firing"], alert["detail"])

    env = dict(os.environ, CHA_WORKER="external", INSTANCE="worker-verify", PYTHONPATH=str(ROOT))
    proc = subprocess.Popen([sys.executable, "-m", "app.worker"], cwd=ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        drained = wait_for(lambda: (store.outbox_by_key("k-outbox-1") or {}).get("status") == "done")
        inc = api.get("INC-A")
        check("R17", "separate worker process drains the queue and applies the action",
              drained and inc["status"] == "VERIFYING" and inc["outbox"]["worker"].startswith("worker:"),
              f"status {inc['status']}, by {(inc.get('outbox') or {}).get('worker')}")
        cleared = wait_for(lambda: not wk.status(api)["stalled"], 10)
        st = wk.status(api)
        check("R17/R13", "alert CLEARS once the worker is back (fresh heartbeat, empty queue)",
              cleared, f"heartbeat {st['heartbeat_age_seconds']}s, queue {st['queue']['pending']}")
        api.execute("INC-A", "k-outbox-1", actor="sre")      # replay through the other API instance
        n = sum(1 for h in api.history("INC-A") if h["event_type"] == "action_executed")
        check("R17", "replayed action applied once (idempotency key)", n == 1, f"action_executed x{n}")

        # a worker that dies mid-job: its lease expires and the live worker re-claims the row
        api.ingest("B")
        b = api.get("INC-B")
        b["status"] = "EXECUTING"
        store.put_incident(b)
        proc.terminate(); proc.wait(10)
        api.execute("INC-B", "k-lease-1", actor="sre")
        dead = store.outbox_claim("worker:dead", lease_seconds=0.5)
        check("R17", "a dead worker's claimed row is held by its lease", dead and dead["status"] == "running",
              f"claimed by {dead and dead['claimed_by']}")
        proc = subprocess.Popen([sys.executable, "-m", "app.worker"], cwd=ROOT, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        ok = wait_for(lambda: (store.outbox_by_key("k-lease-1") or {}).get("status") == "done")
        row = store.outbox_by_key("k-lease-1")
        check("R17", "after the lease expires another worker re-claims it and applies it once",
              ok and row["attempts"] == 2 and api.get("INC-B")["status"] == "VERIFYING", f"attempts {row['attempts']}")
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except Exception:
            proc.kill()

    # transactional: a failed enqueue leaves no trace
    before = (api.get("INC-A")["status"], len(api.history("INC-A")))
    doc = dict(api.get("INC-A")); doc["status"] = "BOGUS"
    try:
        store.enqueue_action(doc, action="x", payload={}, idempotency_key="k-outbox-1",
                             event=("action_queued", "t", "dup"))
        raised = False
    except Exception:
        raised = True
    after = (api.get("INC-A")["status"], len(api.history("INC-A")))
    check("R17", "a failed outbox write rolls back the incident change and the history event",
          raised and before == after, f"{before} -> {after}")


def adapters_live() -> None:
    store = Store(os.environ["CHA_DB"])
    api1 = IncidentService(store=store, worker_mode="inline")
    api2 = IncidentService(store=store, worker_mode="inline")   # a second instance, same store
    api1.adapters.set("reasoning", "rules")
    a = api2.reasoner.name
    api1.adapters.set("reasoning", "fault")
    b = api2.reasoner.name
    inc = api2.ingest("A")
    check("adapters", "reasoning switched live (rules -> fault) and the OTHER instance follows, no restart",
          a == "rules" and b == "fault" and inc["reasoning"]["adapter"] == "fault" and inc["reasoning"]["abstain"],
          f"{a} -> {b}; narrative by {inc['reasoning']['adapter']}")
    api1.adapters.set("reasoning", "rules")
    check("adapters", "switch back to rules", api2.reasoner.name == "rules")
    try:
        api1.adapters.set("remediation", "kubectl_yolo")
        ok = False
    except ValueError:
        ok = True
    check("adapters", "an unknown adapter is refused", ok)


def git_remediation() -> None:
    from app.adapters.remediation.git_pr import REPO, _git
    store = Store(os.environ["CHA_DB"])
    svc = IncidentService(store=store, worker_mode="inline")
    svc.adapters.set("remediation", "git_pr")
    svc.ingest("A")
    svc.approve("INC-A", actor="sre")
    inc = svc.execute("INC-A", "k-git-1", actor="sre")
    rem = inc.get("remediation") or {}
    changed = [ln for ln in (rem.get("diff") or "").splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    check("R11", "git_pr adapter: real branch + field-level revert commit + merge in a Git repo",
          rem.get("adapter") == "git_pr" and rem.get("merge_sha") and len(changed) == 2
          and _git("cat-file", "-t", rem["merge_sha"]) == "commit",
          f"merge {str(rem.get('merge_sha'))[:12]}, diff {changed}")
    inc = svc.verify("INC-A")
    check("R11/R12", "verification re-reads the field on main", inc["recovery"]["verified"], inc["recovery"]["method"][:70])
    at = inc["attribution"]
    inc = svc.compensate("INC-A", actor="sre")
    comp = (inc.get("remediation") or {}).get("compensation") or {}
    content = (REPO / rem["file"]).read_text(encoding="utf-8")
    check("R11", "saga compensation reverts the merge for real (field back to the broken value)",
          comp.get("compensated") and f"{at['field']}: {at['current_value']}" in content and inc["status"] == "PLANNING",
          comp.get("detail", ""))
    svc.adapters.set("remediation", "simulated")

    d = an.load_adv("variant:gitops-revert-conflict")
    from app.adapters.remediation.git_pr import run_fixture_saga
    tgt = an.attribute_advanced("variant:gitops-revert-conflict")["candidates_ranked_by_mechanism"][0]["ref"]
    r = run_fixture_saga("verify-conflict", d, tgt, None)
    check("R11", "revert conflict: a whole-commit revert is detected as unsafe and refused",
          r["naive_revert"]["result"] != "clean", r["naive_revert"]["detail"][:90])
    check("R11", "field-level revert merged; the later EMERGENCY commit on the same object is kept",
          r["merge_sha"] and any(s["step"] == "verify_on_main" and s["ok"] for s in r["steps"])
          and r["later_commits_same_file"], next(s["detail"] for s in r["steps"] if s["step"] == "verify_on_main"))
    check("R11", "compensation of the merge tested in the real repo", (r.get("compensation") or {}).get("ok"))
    d = an.load_adv("variant:gitops-sync-window")
    sw = an.sync_window_state(d["context"], d["window"]["end"])
    r = run_fixture_saga("verify-window", d, tgt, sw)
    check("R11", "deny sync window detected: the merge is held, not forced", sw and sw["active"] and r["merge_held"]
          and not r["merge_sha"], f"window {sw and sw['window_start']} -> {sw and sw['window_end']}")


def r7_faults() -> None:
    for s in ("I", "K"):
        b = cf.run(s, "broken_traceparent")
        check("R7", f"{s}: broken traceparent detected, quarantined, traces labelled partial",
              b["numbers"]["invalid_context"] > 0 and b["detected"] and b["labelled_degraded"], str(b["numbers"]))
        t = cf.run(s, "split_tail_sampler")
        n = t["numbers"]
        check("R7", f"{s}: split tail sampler loses error traces; trace-id routing fixes it",
              n["naive_partial_traces"] > 0 and n["fixed_partial_traces"] == 0
              and n["fixed_complete_error_traces"] == n["error_traces"], str(n))
        e = cf.run(s, "dropped_exemplars")
        n = e["numbers"]
        check("R7", f"{s}: dropped exemplars fall back to a labelled correlated join",
              n["dropped"] > 0 and n["linked"] + n["fallback_correlated"] == n["exemplars"], str(n))
        o = cf.run(s, "collector_outage_90s")
        n = o["numbers"]
        check("R7", f"{s}: 90 s outage buffered + retried, duplicates skipped, nothing double-counted",
              n["duplicates_skipped"] > 0 and n["double_counted"] == 0 and n["records_stored"] == n["records"], str(n))


def r13_self_telemetry() -> None:
    store = Store(os.environ["CHA_DB"])
    traces = telemetry.traces(store, 2000)
    ingest = next((t for t in traces if t["root"] == "pipeline.ingest"), None)
    names = {s["name"] for s in (ingest or {}).get("spans", [])}
    check("R13", "every pipeline stage of an ingest is a span in one trace",
          ingest and {"observe.indicator", "attribute.rules", "reason.narrate", "decide.safety_chain"} <= names,
          ", ".join(sorted(names))[:120])
    check("R13", "the worker's jobs and remediation tool calls are traced",
          any(t["root"] == "worker.apply" and any(s["name"] == "remediate.apply" for s in t["spans"]) for t in traces))
    prom = telemetry.prometheus({"cha_outbox_age_seconds": 0.0})
    check("R13", "Prometheus metrics: stage durations + outbox age",
          "cha_stage_duration_seconds_bucket" in prom and "cha_outbox_age_seconds" in prom)
    otlp = telemetry.to_otlp(ingest["spans"] if ingest else [])
    sp = otlp["resourceSpans"][0]["scopeSpans"][0]["spans"]
    check("R13", "spans export as valid OTLP/JSON (32-hex trace id, parent links)",
          sp and all(len(x["traceId"]) == 32 and len(x["spanId"]) == 16 for x in sp)
          and sum(1 for x in sp if not x["parentSpanId"]) == 1)


def main() -> int:
    for fn in (r17_worker_outbox, adapters_live, git_remediation, r7_faults, r13_self_telemetry):
        try:
            fn()
        except Exception as e:
            import traceback
            traceback.print_exc()
            check(fn.__name__, "ran without error", False, repr(e))
    cur = None
    for g, what, ok, detail in results:
        if g != cur:
            cur = g
            print(f"\n== {g}")
        print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  — {detail}" if detail else ""))
    failed = [r for r in results if not r[2]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks pass" + (f"; FAILING: {[r[1] for r in failed]}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
