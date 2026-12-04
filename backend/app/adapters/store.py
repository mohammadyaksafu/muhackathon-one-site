"""Persistence adapter (SQLite). Incidents, history events and idempotency keys
survive refresh and restart (Section 9, R5). Postgres is a drop-in for production
(swap the connection); the schema is deliberately simple.

This is a driven adapter: the core never imports it.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import os

DB_PATH = Path(os.environ.get("CHA_DB") or Path(__file__).resolve().parents[2] / "data" / "cha_bagan.db")


class Store:
    def __init__(self, path: Path | str = DB_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._init()

    def _conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, check_same_thread=False, timeout=15, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            self._local.conn = c
        return c

    def _init(self) -> None:
        self._conn().executescript(
            """
            CREATE TABLE IF NOT EXISTS incidents (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                severity TEXT,
                summary TEXT,
                doc TEXT NOT NULL,           -- full incident JSON (CQRS read model)
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS history (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                entity_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                actor TEXT,
                timestamp TEXT NOT NULL,
                note TEXT
            );
            CREATE TABLE IF NOT EXISTS idempotency (
                key TEXT PRIMARY KEY,
                incident_id TEXT,
                outcome TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS collected (
                obs_id TEXT PRIMARY KEY,      -- dedupe: an observation is ingested once (R7)
                signal TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS kv (
                k TEXT PRIMARY KEY,
                v TEXT
            );
            -- R17 transactional outbox: written in the SAME transaction as the
            -- incident state change; a separate worker claims and applies it.
            CREATE TABLE IF NOT EXISTS outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                incident_id TEXT NOT NULL,
                action TEXT NOT NULL,
                payload TEXT,
                idempotency_key TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL,          -- pending | running | done | failed
                attempts INTEGER NOT NULL DEFAULT 0,
                lease_until TEXT,
                claimed_by TEXT,
                result TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            -- R13: the platform's own spans (shared by every API instance and the worker)
            CREATE TABLE IF NOT EXISTS spans (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                trace_id TEXT, span_id TEXT, parent_id TEXT,
                name TEXT, service TEXT, start TEXT, duration_ms REAL,
                status TEXT, attrs TEXT
            );
            -- R15: stored agent trajectories, replayable step by step
            CREATE TABLE IF NOT EXISTS trajectories (
                id TEXT PRIMARY KEY,
                scenario TEXT, autonomy TEXT, created_at TEXT, doc TEXT NOT NULL
            );
            """
        )
        self._conn().commit()

    # ---- incidents ----
    def put_incident(self, incident: dict[str, Any]) -> None:
        c = self._conn()
        c.execute(
            "REPLACE INTO incidents (id,status,severity,summary,doc,updated_at) VALUES (?,?,?,?,?,?)",
            (
                incident["id"], incident["status"], incident.get("severity"),
                incident.get("summary"), json.dumps(incident), _now(),
            ),
        )
        c.commit()

    def get_incident(self, iid: str) -> Optional[dict[str, Any]]:
        row = self._conn().execute("SELECT doc FROM incidents WHERE id=?", (iid,)).fetchone()
        return json.loads(row["doc"]) if row else None

    def list_incidents(self, *, status: str | None = None, severity: str | None = None,
                       service: str | None = None) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT doc FROM incidents ORDER BY updated_at DESC"
        ).fetchall()
        out = [json.loads(r["doc"]) for r in rows]
        if status:
            out = [i for i in out if i.get("status") == status]
        if severity:
            out = [i for i in out if i.get("severity") == severity]
        if service:
            out = [i for i in out if service in (i.get("blast", {}) or {}).get("affected_services", [])
                   or i.get("service") == service]
        return out

    # ---- history ----
    def add_event(self, entity_id: str, event_type: str, *, actor: str | None = None,
                  note: str | None = None, timestamp: str | None = None) -> None:
        c = self._conn()
        c.execute(
            "INSERT INTO history (entity_id,event_type,actor,timestamp,note) VALUES (?,?,?,?,?)",
            (entity_id, event_type, actor, timestamp or _now(), note),
        )
        c.commit()

    def history(self, entity_id: str) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT event_type,actor,timestamp,note FROM history WHERE entity_id=? ORDER BY seq", (entity_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    # ---- idempotency (R5) ----
    def seen_key(self, key: str) -> Optional[dict[str, Any]]:
        row = self._conn().execute("SELECT * FROM idempotency WHERE key=?", (key,)).fetchone()
        return dict(row) if row else None

    def record_key(self, key: str, incident_id: str, outcome: str) -> None:
        c = self._conn()
        c.execute(
            "INSERT OR IGNORE INTO idempotency (key,incident_id,outcome,created_at) VALUES (?,?,?,?)",
            (key, incident_id, outcome, _now()),
        )
        c.commit()

    # ---- collect / dedupe (R7) ----
    def mark_collected(self, ids: list[tuple[str, str]]) -> tuple[int, int]:
        """Insert (obs_id, signal) pairs; return (new, duplicates_skipped)."""
        c = self._conn()
        new = 0
        for obs_id, signal in ids:
            cur = c.execute("INSERT OR IGNORE INTO collected (obs_id,signal,created_at) VALUES (?,?,?)",
                            (obs_id, signal, _now()))
            if cur.rowcount:
                new += 1
        c.commit()
        return new, len(ids) - new

    def collected_counts(self) -> dict[str, int]:
        rows = self._conn().execute("SELECT signal, COUNT(*) c FROM collected GROUP BY signal").fetchall()
        return {r["signal"]: r["c"] for r in rows}

    def ping(self) -> None:
        """Raise if the store (and its history table, the audit trail) cannot be read."""
        self._conn().execute("SELECT 1 FROM history LIMIT 1").fetchall()

    def set_kv(self, k: str, v: dict) -> None:
        self._conn().execute("REPLACE INTO kv (k,v) VALUES (?,?)", (k, json.dumps(v))); self._conn().commit()

    def get_kv(self, k: str) -> Optional[dict]:
        row = self._conn().execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(row["v"]) if row else None

    # ---- R17 transactional outbox ----
    def enqueue_action(self, incident: dict[str, Any], *, action: str, payload: dict[str, Any],
                       idempotency_key: str, event: tuple[str, str | None, str]) -> dict[str, Any]:
        """One transaction: incident doc + outbox row + history event. Either all
        three are written or none (the Transactional Outbox pattern)."""
        c = self._conn()
        now = _now()
        try:
            c.execute("BEGIN IMMEDIATE")
            c.execute(
                "REPLACE INTO incidents (id,status,severity,summary,doc,updated_at) VALUES (?,?,?,?,?,?)",
                (incident["id"], incident["status"], incident.get("severity"),
                 incident.get("summary"), json.dumps(incident), now))
            cur = c.execute(
                "INSERT INTO outbox (incident_id,action,payload,idempotency_key,status,attempts,created_at,updated_at)"
                " VALUES (?,?,?,?, 'pending', 0, ?, ?)",
                (incident["id"], action, json.dumps(payload), idempotency_key, now, now))
            et, actor, note = event
            c.execute("INSERT INTO history (entity_id,event_type,actor,timestamp,note) VALUES (?,?,?,?,?)",
                      (incident["id"], et, actor, now, note))
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise
        return self.outbox_get(cur.lastrowid)  # type: ignore[arg-type]

    def outbox_get(self, oid: int) -> Optional[dict[str, Any]]:
        row = self._conn().execute("SELECT * FROM outbox WHERE id=?", (oid,)).fetchone()
        return _outbox_row(row) if row else None

    def outbox_by_key(self, key: str) -> Optional[dict[str, Any]]:
        row = self._conn().execute("SELECT * FROM outbox WHERE idempotency_key=?", (key,)).fetchone()
        return _outbox_row(row) if row else None

    def outbox_claim(self, worker_id: str, lease_seconds: float, max_attempts: int = 3) -> Optional[dict[str, Any]]:
        """Claim-by-update with a lease: a pending row, or a running row whose
        lease expired (its worker died). Only one claimer can win the UPDATE."""
        c = self._conn()
        now = datetime.now(timezone.utc)
        until = (now + timedelta(seconds=lease_seconds)).isoformat()
        try:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(
                "SELECT id FROM outbox WHERE attempts < ? AND (status='pending' OR (status='running' AND lease_until < ?))"
                " ORDER BY id LIMIT 1", (max_attempts, now.isoformat())).fetchone()
            if not row:
                c.execute("COMMIT")
                return None
            c.execute("UPDATE outbox SET status='running', attempts=attempts+1, lease_until=?, claimed_by=?,"
                      " updated_at=? WHERE id=?", (until, worker_id, now.isoformat(), row["id"]))
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise
        return self.outbox_get(row["id"])

    def outbox_finish(self, oid: int, status: str, result: dict[str, Any]) -> None:
        c = self._conn()
        c.execute("UPDATE outbox SET status=?, result=?, lease_until=NULL, updated_at=? WHERE id=?",
                  (status, json.dumps(result), _now(), oid))
        c.commit()

    def outbox_list(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._conn().execute("SELECT * FROM outbox ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [_outbox_row(r) for r in rows]

    def outbox_stats(self) -> dict[str, Any]:
        c = self._conn()
        counts = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) n FROM outbox GROUP BY status")}
        oldest = c.execute("SELECT MIN(created_at) t FROM outbox WHERE status IN ('pending','running')").fetchone()["t"]
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(oldest)).total_seconds() if oldest else 0.0
        return {"counts": counts, "pending": counts.get("pending", 0) + counts.get("running", 0),
                "oldest_pending_age_seconds": round(age, 1)}

    # ---- R13 own spans ----
    def add_spans(self, spans: list[dict[str, Any]], keep: int = 2000) -> None:
        if not spans:
            return
        c = self._conn()
        c.executemany(
            "INSERT INTO spans (trace_id,span_id,parent_id,name,service,start,duration_ms,status,attrs)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            [(s["trace_id"], s["span_id"], s.get("parent_id"), s["name"], s.get("service"), s["start"],
              s["duration_ms"], s.get("status", "ok"), json.dumps(s.get("attrs", {}))) for s in spans])
        c.execute("DELETE FROM spans WHERE seq <= (SELECT MAX(seq) FROM spans) - ?", (keep,))
        c.commit()

    def recent_spans(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._conn().execute("SELECT * FROM spans ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["attrs"] = json.loads(d["attrs"] or "{}")
            out.append(d)
        return out

    # ---- R15 trajectories ----
    def put_trajectory(self, tid: str, doc: dict[str, Any]) -> None:
        c = self._conn()
        c.execute("REPLACE INTO trajectories (id,scenario,autonomy,created_at,doc) VALUES (?,?,?,?,?)",
                  (tid, doc.get("scenario"), doc.get("autonomy"), _now(), json.dumps(doc)))
        c.execute("DELETE FROM trajectories WHERE id NOT IN (SELECT id FROM trajectories ORDER BY created_at DESC LIMIT 100)")
        c.commit()

    def get_trajectory(self, tid: str) -> Optional[dict[str, Any]]:
        row = self._conn().execute("SELECT doc FROM trajectories WHERE id=?", (tid,)).fetchone()
        return json.loads(row["doc"]) if row else None

    def list_trajectories(self, limit: int = 30) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT id,scenario,autonomy,created_at,doc FROM trajectories ORDER BY created_at DESC LIMIT ?",
            (limit,)).fetchall()
        out = []
        for r in rows:
            d = json.loads(r["doc"])
            out.append({"id": r["id"], "scenario": r["scenario"], "autonomy": r["autonomy"],
                        "created_at": r["created_at"], "disposition": d.get("disposition"),
                        "tool_calls": d.get("tool_calls"), "replay_of": d.get("replay_of"),
                        "planner": d.get("planner", "rules"), "status": d.get("status", "done")})
        return out

    def reset(self) -> None:
        """Clear demo data. Live adapter choices and the agent's autonomy level
        are operator settings, so they survive a reset."""
        c = self._conn()
        keep = {k: self.get_kv(k) for k in ("adapters", "agent_autonomy")}
        c.executescript("DELETE FROM incidents; DELETE FROM history; DELETE FROM idempotency; "
                        "DELETE FROM collected; DELETE FROM kv; DELETE FROM outbox; DELETE FROM spans; "
                        "DELETE FROM trajectories;")
        c.commit()
        for k, v in keep.items():
            if v is not None:
                self.set_kv(k, v)


def _outbox_row(row) -> dict[str, Any]:
    d = dict(row)
    d["payload"] = json.loads(d["payload"] or "{}")
    d["result"] = json.loads(d["result"]) if d.get("result") else None
    return d


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
