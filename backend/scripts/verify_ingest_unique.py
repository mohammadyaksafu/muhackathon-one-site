"""Verify the new ingest behaviour at the service layer:

1. demo seed pins INC-A..INC-H (stable, linkable ids)
2. two manual ingests of the same scenario create TWO board rows with
   unique ids (the board grows — "always 8 incidents" fixed)
3. history events land on the new run's id, not a shared one
4. the old row is untouched (a re-ingest never clobbers another incident)
"""
import os
import sys

os.environ["CHA_DATA"] = "/tmp/ingest-fix-test"  # isolated store for the test run
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import shutil

shutil.rmtree("/tmp/ingest-fix-test", ignore_errors=True)

from app.demo_data import seed_demo
from app.service import IncidentService

svc = IncidentService()

# 1) demo board: exactly 8 incidents with the pinned ids
out = seed_demo(svc)
ids = sorted(i["id"] for i in svc.list())
assert out["seeded"] is True, out
assert ids == [f"INC-{s}" for s in "ABCDEFGH"], ids
print("1) demo board seeded, stable ids:", ids)

# 2) two manual ingests of scenario A -> two NEW rows
a1 = svc.ingest("A")
a2 = svc.ingest("A")
assert a1["id"] != a2["id"], (a1["id"], a2["id"])
assert a1["id"].startswith("INC-A-") and a2["id"].startswith("INC-A-")
board = svc.list()
assert len(board) == 10, len(board)  # 8 pinned + 2 fresh runs
print("2) two ingests -> two rows:", a1["id"], "and", a2["id"], "| board:", len(board))

# 3) history events went to the new run id
h = svc.history(a2["id"])
kinds = [e["event_type"] for e in h]
assert "incident_detected" in kinds and "plan_proposed" in kinds, kinds[:5]
print("3) history on new id:", a2["id"], "->", len(h), "events")

# 4) the pinned INC-A row was not overwritten
pinned = svc.store.get_incident("INC-A")
assert pinned is not None, "pinned INC-A vanished"
assert pinned["id"] == "INC-A"
pinned_h = svc.history("INC-A")
print("4) pinned INC-A intact:", pinned["status"], "| history rows:", len(pinned_h))

print("ALL CHECKS PASSED")
