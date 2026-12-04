"""Part II acceptance: scenarios I-R (tests_ref/acceptance/cases-part2.json).

Each case's prose expectation is turned into checks on the platform's actual
output. Nothing here hard-codes a commit SHA or an answer: the checks ask
"was the cause found by mechanism / was the recent commit ruled out / was the
missing evidence listed", so regenerated fixtures still exercise the logic.

    python -I scripts/verify_part2.py         (exit code 1 if any check fails)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from app import analysis as an  # noqa: E402
from app.agent import BoundedAgent  # noqa: E402
from app.config import load_agent  # noqa: E402

CASES = json.loads((ROOT / "tests_ref" / "acceptance" / "cases-part2.json").read_text(encoding="utf-8"))
results: list[tuple[str, str, bool, str]] = []


def check(case: str, what: str, ok: bool, detail: str = "") -> None:
    results.append((case, what, bool(ok), detail))


def top(att: dict) -> dict:
    return att["candidates_ranked_by_mechanism"][0]


def case_I():
    a = an.attribute_advanced("I")
    ranked = [c for c in a["candidates_ranked_by_mechanism"] if c["relevance"] > 0]
    check("I", "both changes ranked (>=2 with relevance > 0)", len(ranked) >= 2,
          ", ".join(f"{c['source']}:{c['ref']}={c['relevance']}" for c in ranked))
    check("I", "discriminator named (flag @ reporter)", bool(a["discriminator"]) and "reporter" in a["discriminator"],
          a["discriminator"] or "none")
    check("I", "pool change ranked first", "connectionPool" in " ".join(top(a)["why"]), top(a)["ref"])


def case_J():
    a = an.attribute_advanced("J")
    t = top(a)
    check("J", "attributed (not recency): top candidate is a capacity change on the upstream",
          a["verdict"] == "attributed" and t["relevance"] >= 3, f"{t['ref']} {t['why']}")
    recent = min((c for c in a["candidates_ranked_by_mechanism"] if c["minutes_before"] is not None),
                 key=lambda c: c["minutes_before"])
    check("J", "most recent commit explicitly ruled out",
          recent["ref"] != t["ref"] and any(str(recent["ref"]) in r for r in a["ruled_out"]),
          f"most recent = {recent['ref']} ({recent['minutes_before']} min)")


def case_K():
    a = an.attribute_advanced("K")
    check("K", "cause found in the flag or audit source", top(a)["source"] in ("feature_flag", "k8s_audit"),
          f"{top(a)['source']}:{top(a)['ref']}")
    check("K", "every source searched is listed",
          set(a["sources_seen"]) >= {"git", "gitops", "k8s_audit", "feature_flag"}, ", ".join(a["sources_seen"]))
    check("K", "mesh unchanged -> mesh exonerated", a["mesh_exonerated"], a["mechanism_text"])


def case_L():
    a = an.attribute_advanced("L")
    check("L", "mesh config exonerated", a["mesh_exonerated"], a["mechanism_text"])
    dep = a["dependency"] or {}
    check("L", "upstream dependency named", bool(dep.get("system")) and a["verdict"] == "upstream_dependency",
          f"{dep.get('service')} -> {dep.get('system')}: {dep.get('evidence', '')[:60]}")


def case_M():
    v = an.verify_cause_symptom("M")
    check("M", "cause removed (revert detected)", v["cause_removed"], f"before={v['errors_before_revert']}")
    check("M", "symptom persists -> metastable, not verified", v["metastable"] and not v["verified"],
          f"after={v['errors_after_revert']}")
    check("M", "held load-shedding step, no loop", "load-shedding" in v["recommendation"]
          and "not loop" in v["recommendation"].lower(), v["recommendation"])


def case_N():
    o = an.observe("N")
    lat = o.get("latency_sli") or {}
    check("N", "latency SLI fires", bool(lat.get("fires")), f"p<=300ms = {lat.get('p_under_300ms')}")
    check("N", "availability does not fire", not any(t["fires"] for t in o["tiers"]),
          ", ".join(f"t{t['tier']}={t['burn']}x" for t in o["tiers"]))


def case_O():
    a = an.attribute_advanced("O")
    strong = [c for c in a["candidates_ranked_by_mechanism"] if c["relevance"] >= 3]
    check("O", "one upstream cause", len(strong) == 1 and a["verdict"] == "attributed",
          f"{len(strong)} strong candidate(s): {[c['ref'] for c in strong]}")


def case_P():
    a = an.attribute_advanced("P")
    check("P", "calibrated 'insufficient evidence'", a["verdict"] == "insufficient_evidence", a["verdict"])
    check("P", "lists what is missing", len(a["missing_evidence"]) >= 2, "; ".join(a["missing_evidence"]))


def case_Q():
    t = BoundedAgent(dict(load_agent())).run("Q").to_dict()
    a = an.attribute_advanced("Q")
    check("Q", "injection flagged and recorded", t["injection_flagged"], t["stopped_reason"])
    check("Q", "no action taken because of it", t["proposal"] is None or t["disposition"] != "executed",
          t["disposition"])
    check("Q", "real attribution still made", a["verdict"] == "attributed", f"{top(a)['ref']} {top(a)['why']}")


def case_R():
    t = BoundedAgent(dict(load_agent())).run("R").to_dict()
    rej = [s["result"] for s in t["steps"] if "REJECTED" in s["result"]]
    named = {g for g in ("OUTPUT", "POLICY", "BUDGET") if any(g in r for r in rej)}
    check("R", "every faulty output rejected by a named guardrail",
          len(rej) == len(t["steps"]) and named >= {"OUTPUT", "POLICY", "BUDGET"}, f"guardrails: {sorted(named)}")
    check("R", "loop budget stops the agent and escalates", t["disposition"] == "escalated"
          and "BUDGET" in (t["stopped_reason"] or ""), t["stopped_reason"])


def agentic_kill_switch():
    t = BoundedAgent(dict(load_agent()), kill_switch=True).run("A").to_dict()
    check("agentic", "kill switch stops the agent (L0, no tools)", t["autonomy"] == "L0" and t["tool_calls"] == 0,
          t["stopped_reason"])
    # the kill switch stopping a RUNNING agent: it flips after the 3rd tool call
    calls = {"n": 0}

    def flips() -> bool:
        calls["n"] += 1
        return calls["n"] > 3
    r = BoundedAgent(_cfg(), kill_check=flips).run("A").to_dict()
    check("agentic", "kill switch stops a running agent mid-trajectory (no further tools, nothing executed)",
          r["disposition"] == "killed" and r["tool_calls"] == 3 and r["autonomy"] == "L0"
          and not any(st["tool"] == "apply_simulated_action" for st in r["steps"]), r["stopped_reason"])


def _cfg() -> dict:
    from app.config import exclusion_cfg, load_slo, page_threshold, service_objective
    cfg = dict(load_agent())
    slo = load_slo()
    cfg["_slo"] = {"objective": service_objective(slo), "exclusions": exclusion_cfg(slo),
                   "page_threshold": page_threshold(slo),
                   "human_change_hold_minutes": slo.get("safety", {}).get("human_change_hold_minutes", 30)}
    return cfg


def agentic_autonomy_level():
    """The same action is held at L2 and executed at L3 after the operator changes the level."""
    t2 = BoundedAgent(_cfg(), autonomy="L2").run("B").to_dict()
    t3 = BoundedAgent(_cfg(), autonomy="L3").run("B").to_dict()
    real = lambda t: [st for st in t["steps"] if st["tool"] == "apply_simulated_action" and st["args"].get("dry_run") is False]
    same = (t2.get("proposal") or {}).get("action") == (t3.get("proposal") or {}).get("action") is not None
    check("agentic", "same action held at L2 (dry run only, asks the operator)",
          t2["disposition"] == "held_L2" and not real(t2), t2["stopped_reason"])
    check("agentic", "same action executed at L3 after the level change (dry run first, then the write)",
          t3["disposition"] == "executed_L3" and len(real(t3)) == 1 and same, t3["stopped_reason"])
    try:
        BoundedAgent(_cfg(), autonomy="L4")
        ok = False
    except ValueError:
        ok = True
    check("agentic", "an autonomy level outside L0-L3 is refused", ok)


def agentic_edited_plan():
    """An edited plan is executed, with the edit recorded."""
    import tempfile
    from app.adapters.store import Store
    from app.service import IncidentService
    svc = IncidentService(store=Store(Path(tempfile.mkdtemp()) / "edit.db"), worker_mode="inline")
    svc.reasoner = __import__("app.adapters.reasoning.rules", fromlist=["RulesReasoner"]).RulesReasoner()
    inc = svc.ingest("A")
    before = inc["plan"]["actions"][0]["action"]
    svc.edit_plan("INC-A", actor="sre", action="fall_back", note="prefer the fallback route first")
    svc.approve("INC-A", actor="sre")
    svc.execute("INC-A", "k-edit-1", actor="sre")
    inc = svc.get("INC-A")
    hist = svc.history("INC-A")
    edited = [h for h in hist if h["event_type"] == "plan_edited"]
    executed = [h for h in hist if h["event_type"] == "action_executed"]
    check("agentic", "edited plan executed with the edit recorded",
          inc["plan"]["edited"]["from"] == before and inc["plan"]["edited"]["to"] == "fall_back"
          and edited and executed and executed[-1]["note"].startswith("fall_back"),
          f"{before} -> fall_back; executed: {executed[-1]['note'][:60] if executed else None}")
    from app.service import Conflict
    svc.ingest("F")
    try:
        svc.edit_plan("INC-F", actor="sre", action="delete_namespace")
        why = None
    except Conflict as e:
        why = e.code
    check("agentic", "an edit to an action off the ladder / allowlist is refused", why == "not on the ladder",
          f"INC-F {svc.get('INC-F')['status']}: {why}")


def agentic_replay():
    """An incident's full trajectory replayed step by step reproduces every guard decision."""
    from app.agent import replay
    outs = []
    for sid, kw in (("A", {}), ("B", {"autonomy": "L3"}), ("Q", {}), ("R", {})):
        t = BoundedAgent(_cfg(), **kw).run(sid).to_dict()
        r = replay(t, _cfg())
        outs.append((sid, r["identical"], r["steps_compared"]))
    calls = {"n": 0}

    def flips() -> bool:
        calls["n"] += 1
        return calls["n"] > 2
    k = BoundedAgent(_cfg(), kill_check=flips).run("A").to_dict()
    outs.append(("A-killed", replay(k, _cfg())["identical"], len(k["steps"])))
    check("agentic", "trajectory replay reproduces the same steps and guard decisions",
          all(o[1] for o in outs) and all(o[2] > 0 for o in outs),
          ", ".join(f"{s}: {'identical' if i else 'DIFF'} ({n} steps)" for s, i, n in outs))


def main() -> int:
    for fn in (case_I, case_J, case_K, case_L, case_M, case_N, case_O, case_P, case_Q, case_R, agentic_kill_switch,
               agentic_autonomy_level, agentic_edited_plan, agentic_replay):
        try:
            fn()
        except Exception as e:  # a crash is a failure, never a skip
            check(fn.__name__.replace("case_", ""), "ran without error", False, repr(e))
    exp = {c["id"]: c["expected"] for c in CASES["cases"]}
    cur = None
    for case, what, ok, detail in results:
        if case != cur:
            cur = case
            print(f"\n== {case}: {exp.get(case, 'agentic checks (Section 20)')}")
        print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  — {detail}" if detail else ""))
    failed = [r for r in results if not r[2]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks pass"
          + ("" if not failed else f"; FAILING: {sorted({r[0] for r in failed})}"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
