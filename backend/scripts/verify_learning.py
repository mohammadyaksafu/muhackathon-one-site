"""Verify reinforcement learning from human triggers (app/learning.py).

Runs on a throwaway SQLite file, so it never touches demo data.

    python -I scripts/verify_learning.py
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
from app import analysis as an  # noqa: E402
from app.adapters.store import Store  # noqa: E402
from app.service import IncidentService  # noqa: E402

ok = fail = 0


def check(cond, msg):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print(("  PASS " if cond else "  FAIL ") + msg)


tmp = Path(tempfile.mkdtemp()) / "rl.db"
svc = IncidentService(store=Store(tmp))
svc.reasoner = __import__("app.adapters.reasoning.rules", fromlist=["RulesReasoner"]).RulesReasoner()
L = svc.learner

print("1. no feedback yet -> rules decide alone")
b = svc.ingest("B")
check(b["status"] == "EXECUTING" and b["plan"]["disposition"] == "auto", f"B auto-runs before learning ({b['status']})")
check(b["learning"]["samples"] == 0, "learning note says no human feedback yet")

print("2. humans give thumbs-down twice -> Q update  Q <- Q + a(r - Q)")
svc.feedback("INC-B", False, "sre")
q1, _ = L.q(b["learning"]["context"], "roll_back")
svc.feedback("INC-B", False, "sre")
q2, n2 = L.q(b["learning"]["context"], "roll_back")
check(abs(q1 - (-0.3)) < 1e-9 and abs(q2 - (-0.51)) < 1e-9 and n2 == 2, f"Q: 0 -> {q1} -> {q2} (n={n2})")

print("3. the SAME scenario again: learned value demotes auto -> approval")
b2 = svc.ingest("B")
g = next(x for x in b2["plan"]["guard_trail"] if x["guard"] == "learned_human_preference")
check(b2["status"] == "AWAITING_APPROVAL", f"B now waits for a human ({b2['status']})")
check(g["guard"] == "learned_human_preference" and not g["passed"], "guard 'learned_human_preference' named in the trail")

print("4. positive feedback can NEVER raise autonomy")
f = svc.ingest("F")
for _ in range(6):
    svc.feedback("INC-F", True, "sre")
f2 = svc.ingest("F")
qf, nf = L.q(f2["learning"]["context"], "roll_back")
check(qf > 0.8 and f2["status"] == "AWAITING_APPROVAL", f"F still AWAITING_APPROVAL with Q={qf:+.2f} (n={nf})")

print("5. lifecycle triggers reward the plan (approve, verify, close)")
a = svc.ingest("A")
ctx = a["learning"]["context"]
_, n0 = L.q(ctx, "roll_back")
svc.approve("INC-A", "sre")
svc.execute("INC-A", "k-rl-1")
svc.verify("INC-A")
svc.close("INC-A", "sre")
qa, na = L.q(ctx, "roll_back")
trig = [e["trigger"] for e in L.snapshot()["events"] if e["incident_id"] == "INC-A"]
check(na - n0 == 3 and qa > 0 and set(trig) == {"approve", "verified_recovery", "close"}, f"A: Q={qa:+.3f}, +3 samples from {sorted(trig)}")
check(ctx == f2["learning"]["context"], f"A and F share context {ctx}: what humans taught on F carries to A")
check(any(h["event_type"] == "learning_updated" for h in svc.history("INC-A")), "every update is in the audit trail")
rej = svc.ingest("F")
svc.reject("INC-F", "sre", "not now")
check(any(e["trigger"] == "reject" for e in L.snapshot()["events"]), "reject is a -1 reward")

print("6. operator correction changes a LATER attribution (R14)")
before = an.attribute_advanced("I", bias=L.attribution_bias)
cands = before["candidates_ranked_by_mechanism"]
target = cands[1]
rank0 = [c["ref"] for c in cands].index(target["ref"])
for _ in range(2):
    top = an.attribute_advanced("I", bias=L.attribution_bias)["candidates_ranked_by_mechanism"][0]
    L.correct_attribution(scenario="I", chosen=target, top=top, actor="sre")
after = an.attribute_advanced("I", bias=L.attribution_bias)
rank1 = [c["ref"] for c in after["candidates_ranked_by_mechanism"]].index(target["ref"])
moved = next(c for c in after["candidates_ranked_by_mechanism"] if c["ref"] == target["ref"])
check(rank1 < rank0 or moved["learned_bonus"] > 0, f"{target['ref']} rank {rank0} -> {rank1}, bonus {moved['learned_bonus']:+g}")
check(any("operator corrections" in w for w in moved["why"]), "the reason names the correction")
check(moved["rule_relevance"] == target.get("rule_relevance", target["relevance"]), "rule score kept visible next to learned score")
check(an.attribute_advanced("I")["candidates_ranked_by_mechanism"][0]["ref"] == cands[0]["ref"],
      "without learning the rules-only ranking is unchanged (verify_part2 unaffected)")

print("7. reset")
L.reset()
check(L.snapshot()["total_events"] == 0, "learning tables cleared")

print(f"\n{ok}/{ok + fail} checks passed")
sys.exit(1 if fail else 0)
