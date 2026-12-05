"""Verify ingest ids and the demo board at the service layer:

1. the demo seed pins INC-A..INC-H (stable, linkable ids) and walks INC-A/INC-B to RESOLVED
2. a second seed is a no-op (the marker is claimed atomically)
3. a plain re-ingest keeps the stable id (INC-A), as the docs, the agent and the API walk-through expect
4. new_run=True records each replay as its own incident with a unique id: the board grows
5. history lands on the new run's id; the pinned INC-A row is not overwritten
"""
import os
import sys
import tempfile

_tmp = tempfile.mkdtemp(prefix="ingest-unique-")
os.environ.update({"CHA_DB": os.path.join(_tmp, "t.db"), "CHA_MESH_REPO": os.path.join(_tmp, "repo"),
                   "CHA_REASONING": "rules", "CHA_OTLP_EXPORT": "0", "CHA_WORKER": "inline"})
os.environ.pop("CHA_REMEDIATION", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.demo_data import seed_demo  # noqa: E402
from app.service import IncidentService  # noqa: E402

svc = IncidentService()

out = seed_demo(svc)
ids = sorted(i["id"] for i in svc.list())
assert out["seeded"] is True, out
assert ids == [f"INC-{s}" for s in "ABCDEFGH"], ids
assert svc.get("INC-A")["status"] == "RESOLVED", svc.get("INC-A")["status"]
print("1) demo board seeded:", ids, "| INC-A", svc.get("INC-A")["status"], "| INC-B", svc.get("INC-B")["status"])

again = seed_demo(svc)
assert again["seeded"] is False, again
print("2) second seed is a no-op")

d = svc.ingest("D")
assert d["id"] == "INC-D" and len(svc.list()) == 8
print("3) plain re-ingest keeps the stable id:", d["id"], "| board:", len(svc.list()))

a1 = svc.ingest("A", new_run=True)
a2 = svc.ingest("A", new_run=True)
assert a1["id"] != a2["id"], (a1["id"], a2["id"])
assert a1["id"].startswith("INC-A-") and a2["id"].startswith("INC-A-")
assert len(svc.list()) == 10, len(svc.list())
print("4) two new runs -> two rows:", a1["id"], a2["id"], "| board:", len(svc.list()))

kinds = [e["event_type"] for e in svc.history(a2["id"])]
assert "incident_detected" in kinds and "plan_proposed" in kinds, kinds[:5]
assert svc.get("INC-A")["status"] == "RESOLVED"
print("5) history on", a2["id"], "| pinned INC-A still", svc.get("INC-A")["status"])

print("ALL CHECKS PASSED")
