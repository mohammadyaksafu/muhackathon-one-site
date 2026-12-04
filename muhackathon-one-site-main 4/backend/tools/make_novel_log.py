"""Generate test-logs/novel-wording-db-saturation.jsonl (seed 11).

A ledger database is saturated, but the application describes it in words that
NONE of the Log Analyzer's regex rules know. Rules alone find no mechanism; the
local ML model (M2) reads the lines and proposes db_pool_exhausted, and the rule
verifier accepts it at 'medium' confidence at most.
"""
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

r = random.Random(11)
NOVEL = [
    "ledger store: every postgres session is checked out, caller waited {ms} ms for a free slot",
    "database lease queue full, unable to borrow a session for write",
    "pg session limit reached on ledger-db; request parked then dropped",
    "no spare postgres handles left for ledger writes (in use {n}/{n})",
    "ledger-db saturated: all client sessions busy, write rejected",
]
start = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)
rows = []
for i in range(2400):
    t = start + timedelta(seconds=i * 0.75)
    bad = t >= start + timedelta(minutes=14) and r.random() < 0.11
    rows.append({"ts": t.isoformat().replace("+00:00", "Z"), "level": "info", "service": "ledger-service",
                 "msg": f"POST /v1/ledger/entries", "status": 503 if bad else 200, "duration_ms": r.randint(8, 90)})
    if bad and r.random() < 0.6:
        m = r.choice(NOVEL).replace("{ms}", str(r.randint(800, 2900))).replace("{n}", str(r.randint(40, 60)))
        rows.append({"ts": t.isoformat().replace("+00:00", "Z"), "level": "error", "service": "ledger-service", "msg": m})
out = Path(__file__).resolve().parents[2] / "test-logs" / "novel-wording-db-saturation.jsonl"
out.write_text("\n".join(json.dumps(x) for x in rows) + "\n", encoding="utf-8")
print(out, len(rows), "lines")
