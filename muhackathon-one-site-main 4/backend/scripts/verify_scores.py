"""Verify the explainability scores (app/scores.py) on a throwaway store.

    python -I scripts/verify_scores.py
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
from app import scores  # noqa: E402
from app.adapters.fixtures import load_scenario  # noqa: E402
from app.adapters.reasoning.rules import RulesReasoner  # noqa: E402
from app.adapters.store import Store  # noqa: E402
from app.service import IncidentService  # noqa: E402

ok = fail = 0


def check(cond, msg):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print(("  PASS " if cond else "  FAIL ") + msg)


print("primitives")
check(scores.cosine("pool overflow ledger", "ledger pool overflow") == 1.0, "cosine of identical bags = 1")
check(scores.cosine("timeout", "overflow") == 0.0, "cosine of disjoint bags = 0")
check(scores.pearson([1, 2, 3, 4], [2, 4, 6, 8]) == 1.0 and scores.pearson([1, 2, 3], [3, 2, 1]) == -1.0, "pearson +1 / -1")

svc = IncidentService(store=Store(Path(tempfile.mkdtemp()) / "s.db"))
svc.reasoner = RulesReasoner()
incs = {s: svc.ingest(s) for s in "ABCDEFGH"}
S = {s: scores.incident_scores(i, load_scenario(s), list(incs.values())) for s, i in incs.items()}

print("SLI / SLO / budget / burn (Appendix C)")
a = S["A"]["budget"]
check(a["burn_rate"] == 142.0 and a["pages"], f"A burn {a['burn_rate']}x pages")
check(abs(a["budget_consumed_in_window"] - 0.0164) < 0.0005, f"A consumed {a['budget_consumed_in_window']:.4f} of the 30-day budget (~1.64%)")
check(abs(a["sli"] - 0.858) < 1e-6 and a["slo"] == 0.999, "A SLI 85.8% vs SLO 99.9%")
check(not S["B"]["budget"]["pages"], "B (canary) does not page")

print("correlation (phi): the population that carries the failures")
top = lambda s: S[s]["correlation"]["factors"][0]
check(top("B")["factor"] == "canary route" and top("B")["phi"] > 0.7, f"B -> canary route phi {top('B')['phi']}")
check(top("C")["factor"] == "mesh rate-limited" and top("C")["phi"] > 0.7, f"C -> mesh rate-limited phi {top('C')['phi']}")
check(top("D")["factor"] == "retried attempt" and top("D")["phi"] > 0.7, f"D -> retried attempt phi {top('D')['phi']}")

print("cosine similarity: supporting signal for the rules' cause")
ca = S["A"]["cosine"]["candidates"]
check(ca[0]["chosen_by_rules"], f"A: the rules' cause {ca[0]['ref']} also has the highest cosine ({ca[0]['cosine']})")
check(all(r["decision"] and r["rule"] for r in S["A"]["decision_trace"]), "every decision-trace row names its rule")
check(S["E"]["missing_evidence"] or not incs["E"]["attribution"]["attributed"], "E: declined with missing evidence shown")

print("advanced (I-Q)")
i = scores.advanced_scores("I")
c0 = i["cosine"]["candidates"][0]
check(c0["relevance"] >= 3 and c0["change_onset_r"] > 0.9, f"I: top candidate {c0['ref']} onset r {c0['change_onset_r']}")
app = next(c for c in i["cosine"]["candidates"] if c["source"] == "gitops")
check(app["change_onset_r"] > 0.8 and app["relevance"] < c0["relevance"],
      f"I: app deploy {app['ref']} also correlates in time (r {app['change_onset_r']}) but the mechanism ranks it lower")
check(i["correlation"]["signals"][0]["pearson_r"] > 0.9, f"I: {i['correlation']['signals'][0]['signal']} r {i['correlation']['signals'][0]['pearson_r']}")
p = scores.advanced_scores("P")
check(p["verdict"] == "insufficient_evidence" and len(p["missing_evidence"]) >= 2, "P: missing evidence listed, abstains")

print(f"\n{ok}/{ok + fail} checks passed")
sys.exit(1 if fail else 0)
