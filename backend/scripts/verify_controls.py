"""Human controls, failure drills and budgets: the rest of R1, R6, R15, R16 and Section 14C.

  R1   objective changed live -> indicator, budget, burn and ladder recomputed from the same stored
       data, on another API instance too (no restart, no re-ingest)
  R6   remediation that fails to restore the indicator: 1st re-plans, 2nd ESCALATES with an
       evidence bundle (no loop); a remediation call that errors escalates after max attempts
  R15  approval timeout escalates (never auto-approves); take over -> agent at L0; resume keeps the
       escalating reason; reopen RESOLVED -> ATTRIBUTING keeps the original closure
  R16  token budget and platform-wide hourly action budget stop the agent and escalate
  14C  two query paths with automatic failover; fail closed when the audit trail is unreachable
  arch the domain core imports no adapter / framework (import-linter contracts)

    python -I scripts/verify_controls.py     (exit code 1 if any check fails)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="cha-controls-"))
os.environ["CHA_DB"] = str(TMP / "controls.db")
os.environ["CHA_MESH_REPO"] = str(TMP / "mesh-repo")
os.environ["CHA_OTLP_EXPORT"] = "0"
os.environ["CHA_PROM_URL"] = "http://127.0.0.1:9"     # nothing listens: the primary path is down
os.environ.pop("CHA_REASONING", None)
os.environ.pop("CHA_REMEDIATION", None)
sys.path.insert(0, str(ROOT))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from app.adapters.store import Store  # noqa: E402
from app.agent import BoundedAgent  # noqa: E402
from app.config import load_agent  # noqa: E402
from app.service import Conflict, IncidentService  # noqa: E402

results: list[tuple[str, str, bool, str]] = []


def check(group: str, what: str, ok, detail: str = "") -> None:
    results.append((group, what, bool(ok), detail))


def svc() -> IncidentService:
    s = IncidentService(store=Store(os.environ["CHA_DB"]), worker_mode="inline")
    s.reasoner = __import__("app.adapters.reasoning.rules", fromlist=["RulesReasoner"]).RulesReasoner()
    return s


def events(s, iid):
    return [h["event_type"] for h in s.history(iid)]


def r1_live_objective() -> None:
    a, b = svc(), svc()                     # two API instances on one shared store
    a.store.reset()
    a.ingest("A"); a.ingest("B")
    before = {i: a.get(i)["indicator"] for i in ("INC-A", "INC-B")}
    res = a.set_objective(0.99, actor="admin")
    after_b = b.get("INC-B")["indicator"]   # read through the OTHER instance
    check("R1", "objective 99.9% -> 99% recomputes burn from the same stored data (no re-ingest)",
          after_b["objective"] == 0.99 and abs(after_b["burn_rate"] - before["INC-B"]["burn_rate"] / 10) < 0.01,
          f"INC-B burn {before['INC-B']['burn_rate']}x -> {after_b['burn_rate']}x")
    check("R1", "ladder (tier) decisions move with it",
          [t["fires"] for t in after_b["tiers"]] == [False, False, False, False]
          and any(t["fires"] for t in a.get("INC-A")["indicator"]["tiers"]),
          f"INC-A tiers firing: {[t['tier'] for t in a.get('INC-A')['indicator']['tiers'] if t['fires']]}")
    check("R1", "the other API instance sees the new objective without a restart",
          b.slo["services"]["payments-api"]["objective"] == 0.99, str(len(res["recomputed"])) + " incidents recomputed")
    check("R1", "what-if at another objective writes nothing",
          a.indicator_for(a.get("INC-A"), 0.9999)["objective"] == 0.9999 and a.get("INC-A")["indicator"]["objective"] == 0.99)
    a.clear_objective("admin")
    check("R1", "clearing the override restores config/slo.yaml", a.get("INC-B")["indicator"]["objective"] == 0.999)
    try:
        a.set_objective(1.5, "admin"); ok = False
    except Conflict:
        ok = True
    check("R1", "an invalid objective is refused", ok)


def r6_failed_remediation() -> None:
    s = svc(); s.store.reset()
    s.ingest("A")
    s.inject_fault("INC-A", "no_recovery", "admin")
    s.approve("INC-A", "sre"); s.execute("INC-A", "k-fail-1", "sre")
    first = s.verify("INC-A")
    check("R6", "1st failed recovery: back to planning, needs a new approval (reason recorded)",
          first["status"] == "AWAITING_APPROVAL" and "recovery_failed" in events(s, "INC-A"), first["status"])
    s.approve("INC-A", "sre"); s.execute("INC-A", "k-fail-2", "sre")
    second = s.verify("INC-A")
    esc = (second.get("escalations") or [{}])[-1]
    check("R6", "2nd failed recovery ESCALATES (no loop)", second["status"] == "ESCALATED", esc.get("reason", ""))
    bundle = esc.get("evidence_bundle") or {}
    check("R6", "escalation carries the evidence bundle (cause, evidence refs, attempts)",
          bundle.get("evidence") and len(bundle.get("attempts") or []) >= 2 and bundle["cause"].get("object_name"),
          f"{len(bundle.get('evidence') or [])} refs, {len(bundle.get('attempts') or [])} attempts")
    try:
        s.close("INC-A", "sre"); closed = True
    except Exception:
        closed = False
    check("R6", "the unrecovered incident cannot be closed", not closed)
    # the remediation call itself errors -> retried up to max_attempts, then escalated
    s.store.reset(); s.ingest("A")
    s.inject_fault("INC-A", "remediation_error", "admin")
    s.approve("INC-A", "sre"); s.execute("INC-A", "k-err-1", "sre")
    from app.worker import Worker
    for _ in range(5):
        Worker(s, "verify").run_once()
    inc = s.get("INC-A")
    check("R6", "a remediation call that keeps failing escalates after max attempts",
          inc["status"] == "ESCALATED" and events(s, "INC-A").count("action_retry") >= 1,
          f"{events(s, 'INC-A').count('action_retry')} retries, then {inc['status']}")


def r15_controls() -> None:
    s = svc(); s.store.reset()
    s.ingest("A")
    ap = s.get("INC-A")["approval"]
    check("R15", "an approval request carries a deadline and on_timeout=escalate",
          ap and ap["on_timeout"] == "escalate" and ap["deadline"], ap and ap["deadline"])
    later = datetime.fromisoformat(ap["deadline"]) + timedelta(seconds=1)
    timed = s.sweep_approvals(now=later)
    inc = s.get("INC-A")
    check("R15", "an unanswered approval ESCALATES at the deadline (never auto-approves)",
          timed == ["INC-A"] and inc["status"] == "ESCALATED" and "EXECUTING" not in [inc["status"]],
          (inc.get("escalations") or [{}])[-1].get("reason", ""))
    try:
        s.approve("INC-A", "sre"); late = True
    except Exception:
        late = False
    check("R15", "a late approval is refused", not late)
    res = s.resume("INC-A", "sre", "ledger team confirmed")
    check("R15", "resume: ESCALATED -> PLANNING -> AWAITING_APPROVAL, escalating reason preserved",
          res["status"] == "AWAITING_APPROVAL" and "timed out" in res["resumed"][-1]["escalation_reason"])
    tk = s.take_over("INC-A", "admin", "I will handle this")
    check("R15", "take over at any step: human owns it, agent dropped to L0 for this incident",
          tk["status"] == "ESCALATED" and tk["autonomy_override"] == "L0" and "human_takeover" in events(s, "INC-A"))
    s.resume("INC-A", "admin")
    s.approve("INC-A", "sre"); s.execute("INC-A", "k-reopen", "sre"); s.verify("INC-A"); s.close("INC-A", "sre")
    closure = s.get("INC-A")["closure"]
    ro = s.reopen("INC-A", "sre", "503s came back")
    check("R15", "reopen: RESOLVED -> ATTRIBUTING, original closure + reason preserved",
          ro["status"] == "ATTRIBUTING" and ro["reopens"][-1]["original_closure"] == closure)
    back = s.resume("INC-A", "sre")
    check("R15", "a reopened incident re-attributes and waits for approval", back["status"] == "AWAITING_APPROVAL")
    try:
        s.reopen("INC-A", "sre", "again"); bad = True
    except Exception:
        bad = False
    check("R15", "only a RESOLVED incident can be reopened", not bad)


def r16_budgets() -> None:
    cfg = dict(load_agent())
    cfg["budgets"] = {**cfg.get("budgets", {}), "max_tokens": 50}
    t = BoundedAgent(cfg, autonomy="L1").run("A").to_dict()
    check("R16", "token budget breach stops the agent and escalates",
          t["disposition"] == "escalated" and "token budget" in t["stopped_reason"], t["stopped_reason"][:90])
    cfg = dict(load_agent())
    used = {"n": 3}
    t = BoundedAgent(cfg, autonomy="L3", actions_last_hour=lambda: used["n"]).run("B").to_dict()
    check("R16", "hourly action budget (platform-wide) stops an L3 execution and escalates",
          t["disposition"] == "escalated" and "hourly action budget" in t["stopped_reason"]
          and not any(st["tool"] == "apply_simulated_action" and not st["args"].get("dry_run") for st in t["steps"]),
          t["stopped_reason"][:90])
    done = []
    t = BoundedAgent(cfg, autonomy="L3", actions_last_hour=lambda: 0, on_action=done.append).run("B").to_dict()
    check("R16", "under budget the same L3 action executes and is counted", t["disposition"] == "executed_L3" and done == ["agent-B-" + t["proposal"]["action"]])
    check("R16", "token use is recorded on every trajectory", t["tokens"] > 0, f"{t['tokens']} tokens")


def c14_paths_fail_closed() -> None:
    from app.query_paths import QueryPaths
    s = svc(); s.store.reset()
    qp = QueryPaths(s.store)
    r = qp.query("metrics")
    check("14C", "primary path down -> the backup answers automatically (failover recorded)",
          r["used"] == "backup" and r["failover"] and qp._state()["failovers"] >= 1, r["primary"].get("error", ""))
    r2 = qp.query("metrics")
    check("14C", "bounded self-polling: a failed primary is skipped during the cool-down", "cool-down" in r2["primary"].get("error", ""))
    s.ingest("A"); s.approve("INC-A", "sre")
    s.store.set_kv("audit_drill", {"down": True})
    try:
        s.execute("INC-A", "k-fc", "sre"); refused = False
    except Conflict as e:
        refused = "fail closed" in e.code
    check("14C", "audit trail unreachable -> remediation refused (fail closed)", refused)
    check("14C", "analysis stays readable in that mode", s.get("INC-A")["status"] == "EXECUTING")
    s.store.set_kv("audit_drill", {"down": False})
    check("14C", "restored -> the action runs", s.execute("INC-A", "k-fc", "sre")["status"] == "VERIFYING")


def architecture() -> None:
    exe = shutil.which("lint-imports")
    if not exe:
        check("arch", "import-linter installed (pip install import-linter)", False, "lint-imports not found")
        return
    p = subprocess.run([exe], cwd=ROOT, capture_output=True, text=True)
    check("arch", "domain core is pure / layers respected (import-linter contracts)",
          p.returncode == 0 and "0 broken" in p.stdout, p.stdout.strip().splitlines()[-1] if p.stdout else p.stderr[-120:])


for fn in (r1_live_objective, r6_failed_remediation, r15_controls, r16_budgets, c14_paths_fail_closed, architecture):
    try:
        fn()
    except Exception as e:  # a crash is a failed check, not a silent pass
        import traceback
        check(fn.__name__, "ran without error", False, f"{type(e).__name__}: {e} | {traceback.format_exc().splitlines()[-3]}")

group = None
for g, what, ok, detail in results:
    if g != group:
        print(f"== {g}")
        group = g
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  — {detail}" if detail else ""))
passed = sum(ok for *_, ok, _ in results)
print(f"\n{passed}/{len(results)} checks pass")
sys.exit(0 if passed == len(results) else 1)
