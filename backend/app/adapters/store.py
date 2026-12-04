"""Persistence adapter (SQLite). Incidents, history events and idempotency keys
survive refresh and restart (Section 9, R5). Postgres is a drop-in for production
(swap the connection); the schema is deliberately simple.

This is a driven adapter: the core never imports it.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "cha_bagan.db"


class Store:
    def __init__(self, path: Path | str = DB_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._init()

    def _conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, check_same_thread=False)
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

    def set_kv(self, k: str, v: dict) -> None:
        self._conn().execute("REPLACE INTO kv (k,v) VALUES (?,?)", (k, json.dumps(v))); self._conn().commit()

    def get_kv(self, k: str) -> Optional[dict]:
        row = self._conn().execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(row["v"]) if row else None

    def reset(self) -> None:
        c = self._conn()
        c.executescript("DELETE FROM incidents; DELETE FROM history; DELETE FROM idempotency; "
                        "DELETE FROM collected; DELETE FROM kv;")
        c.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
