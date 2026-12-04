"""Verify the local ML layer (docs/best-solution-ml.md): ML proposes, rules verify.

    python -I scripts/verify_ml.py
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
from app.adapters.reasoning.rules import RulesReasoner  # noqa: E402
from app.adapters.store import Store  # noqa: E402
from app.logs import analyze  # noqa: E402
from app.ml import classifier, embed, intent  # noqa: E402
from app.ml.verify import verify_log_proposals  # noqa: E402
from app.service import IncidentService  # noqa: E402

ok = fail = 0


def check(cond, msg):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print(("  PASS " if cond else "  FAIL ") + msg)


print("M1 embeddings (MiniLM ONNX)")
check(embed.available(), f"model loads: {embed.status()['model']}")
near = embed.semantic_cosine("connection pool limit reached for ledger", "ledger maxConnections lowered, sockets refused")
far = embed.semantic_cosine("connection pool limit reached for ledger", "nightly report emailed to finance")
check(near > far + 0.2, f"same meaning, different words scores higher ({near} vs {far})")

print("M2 log classifier (honest metrics from the template-level split)")
st = classifier.status(); m = st["metrics"]
check(st["available"], "classifier loads")
check(m["heldout_macro_f1"] >= 0.6, f"held-out macro-F1 {m['heldout_macro_f1']} on phrasings never seen in training")
check(m["challenge_accuracy"] >= 0.8, f"hand-written challenge lines {m['challenge_accuracy']:.0%} of {m['challenge_lines']}")

print("Rule verifier")
fake = [({"n": i}, {"label": "db_pool_exhausted", "model_score": 0.9}) for i in (1, 2)]
v = verify_log_proposals(fake, {"db_pool_exhausted"}, {})
check(not v["accepted"] and v["rejected"][0]["guard"] == "min_agreeing", "fewer than 3 agreeing lines -> rejected (min_agreeing)")
fake = [({"n": i}, {"label": "upstream_timeout", "model_score": 0.9}) for i in range(5)]
v = verify_log_proposals(fake, {"upstream_timeout"}, {0: "connection_pool_overflow"})
check(any(r["guard"] == "flag_agreement" for r in v["rejected"]), "Envoy flag disagrees -> rejected (flag wins)")
fake = [({"n": i}, {"label": "upstream_timeout", "model_score": 0.3}) for i in range(5)]
check(not verify_log_proposals(fake, {"upstream_timeout"}, {})["accepted"], "low model score -> rejected")
fake = [({"n": i}, {"label": "upstream_timeout", "model_score": 0.99}) for i in range(50)]
check(verify_log_proposals(fake, {"upstream_timeout"}, {})["accepted"][0]["confidence"] == "medium", "ML alone is capped at 'medium'")

print("Log Analyzer: unseen wording")
rep = analyze((ROOT.parent / "test-logs" / "novel-wording-db-saturation.jsonl").read_text(encoding="utf-8"), "novel.jsonl")
p = rep["primary"] or {}
check(p.get("mechanism") == "db_pool_exhausted" and p.get("source") == "ml", "rules find nothing; ML reads db_pool_exhausted and the verifier accepts it")
check(p.get("confidence") in ("low", "medium"), f"confidence {p.get('confidence')} (never high from ML alone)")
for f in ["istio-envoy-pool-overflow.log", "k8s-oomkilled-crashloop.jsonl", "ledger-db-pool-exhausted.log"]:
    r = analyze((ROOT / "fixtures" / "samples" / f).read_text(encoding="utf-8"), f)
    check(r["primary"]["source"] == "rules", f"{f}: the rule finding stays primary ({r['primary']['mechanism']})")

print("M3 change intent (keyword reading, no LLM)")
check(intent.keyword_intent("hotfix: cap ledger upstream connections during freeze")["intent"] == "deliberate_mitigation", "CFG-014 'hotfix' -> deliberate_mitigation")
check(intent.keyword_intent("EMERGENCY-1142: cap ledger")["intent"] == "emergency", "EMERGENCY- pattern -> emergency")
check(intent.keyword_intent("rollout: ledger-service v42 canary at 13.6%")["intent"] == "routine", "canary rollout -> routine")
check(not intent.caution({"intent": "routine"}), "routine never relaxes or adds anything")

print("Incidents A-H: ML never changes a verdict the rules made")
svc = IncidentService(store=Store(Path(tempfile.mkdtemp()) / "m.db")); svc.reasoner = RulesReasoner()
EXPECT = {"A": "AWAITING_APPROVAL", "B": "EXECUTING", "C": "AWAITING_APPROVAL", "D": "ESCALATED",
          "E": "ESCALATED", "F": "AWAITING_APPROVAL", "G": "ESCALATED", "H": "ESCALATED"}
got = {s: svc.ingest(s) for s in EXPECT}
check(all(got[s]["status"] == e for s, e in EXPECT.items()), "statuses: " + ", ".join(f"{s}={got[s]['status']}" for s in EXPECT))
a = got["A"]["ai_at_work"]
check(a["m2"]["agreement"] == 1.0, f"A: M2 agrees with the rule mechanism ({a['m2']['rule_mechanism']})")
check(a["m3"]["intent"] == "deliberate_mitigation", "A: M3 reads the commit as a deliberate mitigation")
check(got["E"]["ai_at_work"]["m2"]["lines"][0]["label"] == "crash_loop", "E: M2 reads the pod log as crash_loop")

print(f"\n{ok}/{ok + fail} checks passed")
sys.exit(1 if fail else 0)
