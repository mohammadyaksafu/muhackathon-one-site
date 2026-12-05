"""R17 - the separate worker that drains the transactional outbox.

    python -m app.worker            (docker compose service `worker`)

The API never applies a remediation itself (in CHA_WORKER=external mode): it
writes the incident change and an outbox row in one transaction and returns.
This worker:
  * claims one row at a time with claim-by-update and a lease, so a worker that
    dies mid-job releases its row after the lease and another claims it;
  * applies it through the Remediation port that is live right now
    (simulated | git_pr, switched from the console without a restart);
  * is idempotent per key: a replayed or re-claimed row is applied once;
  * writes a heartbeat to the shared store every poll. The R13 alert
    "worker stall / queue age" reads that heartbeat and the oldest pending row.

Stop it (`docker compose stop worker`) and the console keeps working, actions
queue up and the alert fires; start it and the queue drains and the alert clears.
"""
from __future__ import annotations

import os
import signal
import socket
import time
from datetime import datetime, timezone
from typing import Any

from app import telemetry

_stop = False


class Worker:
    def __init__(self, svc, worker_id: str | None = None):
        self.svc = svc
        self.store = svc.store
        self.cfg = svc.worker_cfg
        self.id = worker_id or f"worker:{socket.gethostname()}:{os.getpid()}"
        self.processed = 0

    def heartbeat(self, state: str = "running") -> None:
        self.store.set_kv("worker_heartbeat", {
            "worker": self.id, "state": state, "at": datetime.now(timezone.utc).isoformat(),
            "processed": self.processed, "adapter": self.svc.adapters.selection()["remediation"]})

    def run_once(self) -> bool:
        row = self.store.outbox_claim(self.id, float(self.cfg["lease_seconds"]), int(self.cfg["max_attempts"]))
        if not row:
            return False
        try:
            self.svc.apply_outbox(row, self.id)
        except Exception as e:  # never die on one bad row; it is retried or marked failed
            if row["attempts"] >= int(self.cfg["max_attempts"]):
                self.store.outbox_finish(row["id"], "failed", {"error": f"{type(e).__name__}: {str(e)[:200]}"})
            else:
                self.store.outbox_finish(row["id"], "pending", {"error": f"{type(e).__name__}: {str(e)[:200]}", "retry": True})
        self.processed += 1
        return True

    def loop(self) -> None:
        poll = float(self.cfg["poll_seconds"])
        print(f"[worker] {self.id} draining the outbox (poll {poll}s, lease {self.cfg['lease_seconds']}s)", flush=True)
        lab_on = os.environ.get("MESH_LAB_DETECT") == "1"
        lab_next = 0.0
        while not _stop:
            self.heartbeat()
            if lab_on and time.time() >= lab_next:   # live mesh lab: detect / verify on real Envoy data
                from app import lab
                lab_next = time.time() + lab.INTERVAL
                try:
                    r = lab.tick(self.svc)
                    if r.get("lab") not in ("healthy", "off", "warming up", "incident open"):
                        print(f"[worker] lab: {r}", flush=True)
                except Exception as e:
                    print(f"[worker] lab tick error: {type(e).__name__}: {e}", flush=True)
            try:
                while self.run_once() and not _stop:
                    self.heartbeat()
                for iid in self.svc.sweep_approvals():   # R15: an unanswered approval escalates
                    print(f"[worker] approval timed out: {iid} escalated", flush=True)
            except Exception as e:  # store briefly locked/unavailable: keep going
                print(f"[worker] error: {type(e).__name__}: {e}", flush=True)
            time.sleep(poll)
        self.heartbeat("stopped")
        print("[worker] stopped", flush=True)


def status(svc) -> dict[str, Any]:
    """Worker + queue health for the console and the R13 alert."""
    hb = svc.store.get_kv("worker_heartbeat") or {}
    q = svc.store.outbox_stats()
    cfg = svc.worker_cfg
    age = None
    if hb.get("at"):
        age = round((datetime.now(timezone.utc) - datetime.fromisoformat(hb["at"])).total_seconds(), 1)
    mode = svc.worker_mode
    if mode == "inline":
        heartbeat_ok = True  # the API applies the row in the request; there is no separate process
    else:
        heartbeat_ok = age is not None and age <= float(cfg["stall_seconds"]) and hb.get("state") != "stopped"
    queue_ok = q["oldest_pending_age_seconds"] <= float(cfg["queue_age_alert_seconds"])
    return {"mode": mode, "heartbeat": hb or None, "heartbeat_age_seconds": age,
            "heartbeat_ok": heartbeat_ok, "queue": q, "queue_ok": queue_ok,
            "stalled": not (heartbeat_ok and queue_ok),
            "thresholds": {"stall_seconds": cfg["stall_seconds"], "queue_age_alert_seconds": cfg["queue_age_alert_seconds"]},
            "outbox": svc.store.outbox_list(15)}


def _handle(*_):
    global _stop
    _stop = True


def main() -> None:
    from app.service import IncidentService
    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)
    svc = IncidentService(worker_mode="external")
    telemetry.init(svc.store, os.environ.get("INSTANCE") or "worker")
    Worker(svc).loop()


if __name__ == "__main__":
    main()
