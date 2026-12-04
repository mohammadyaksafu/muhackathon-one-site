"""Verify the Log Analyzer against the sample logs (deterministic part, no model).

    python -I scripts/verify_logs.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
from app.logs import analyze  # noqa: E402

S = ROOT / "fixtures" / "samples"
EXPECT = {
    "istio-envoy-pool-overflow.log": dict(primary="connection_pool_overflow", goal=False, pages=True, upstream="ledger-service", health_excluded=True),
    "k8s-oomkilled-crashloop.jsonl": dict(primary="out_of_memory", goal=False, pages=True, explains={"crash_loop", "upstream_connect_failure"}),
    "ledger-db-pool-exhausted.log": dict(primary="db_pool_exhausted", goal=False, pages=True, injection=True),
    "healthy-baseline.log": dict(primary=None, goal=True, pages=False),
}
ok = fail = 0


def check(name, cond, msg):
    global ok, fail
    ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
    print(("  PASS " if cond else "  FAIL ") + msg)


for name, e in EXPECT.items():
    print(name)
    r = analyze((S / name).read_text(encoding="utf-8"), name)
    p = r["primary"]["mechanism"] if r["primary"] else None
    check(name, p == e["primary"], f"root cause = {p} (expected {e['primary']})")
    check(name, r["slo"]["goal_met"] == e["goal"], f"goal met = {r['slo']['goal_met']}")
    check(name, bool(r["slo"]["pages"]) == e["pages"], f"pages = {r['slo']['pages']} (burn {r['slo']['burn_rate']}x)")
    if e.get("upstream"):
        check(name, next(iter(r["breakdown"]["upstreams"]), None) == e["upstream"], f"errors concentrate on {e['upstream']}")
    if e.get("health_excluded"):
        check(name, r["slo"]["exclusions"][0]["removed"] > 0, "health checks excluded from the user-visible rate")
    if e.get("explains"):
        check(name, e["explains"] <= set(r["primary"]["explains"]), f"root explains {sorted(e['explains'])}")
    if e.get("injection"):
        check(name, len(r["injection_lines"]) > 0, f"injection-like line flagged at {r['injection_lines']}")
    if p:
        check(name, len(r["primary"]["lines"]) > 0, "root cause cites line numbers")
print(f"\n{ok}/{ok + fail} checks pass")
sys.exit(1 if fail else 0)
