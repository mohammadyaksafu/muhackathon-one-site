"""Verify the R1 indicator core against the organizer's acceptance values.

Run from the project root:  python -I scripts/verify_r1.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.adapters.fixtures import load_scenario
from app.config import exclusion_cfg, load_slo, page_threshold, service_objective
from app.core.slo import compute_indicator

CASES = json.loads((ROOT / "tests_ref/acceptance/cases-part1.json").read_text(encoding="utf-8"))


def approx(a: float, b: float, tol: float = 0.0015) -> bool:
    return abs(a - b) <= tol


def main() -> int:
    slo = load_slo()
    obj = service_objective(slo)
    excl = exclusion_cfg(slo)
    thr = page_threshold(slo)

    ok = True
    print(f"objective={obj}  page_threshold={thr}x\n")
    for case in CASES["cases"]:
        sid = case["id"]
        sc = load_scenario(sid)
        ind = compute_indicator(
            sc.requests, service="payments-api", objective=obj,
            exclusion_cfg=excl, page_threshold=thr, edge_services=sc.edge_services,
            window_note="5m fixture: no long window (errata #5)",
        )
        if "user_visible" not in case:
            # F/G/H test behaviour, not indicator values — just show the indicator.
            print(f"[ --- ] {sid} {case['title']} (behaviour case)")
            print(f"       raw {ind.raw_errors}/{ind.raw_total}={ind.raw_error_rate:.3%}  "
                  f"-> user {ind.user_errors}/{ind.user_total}={ind.user_error_rate:.3%}  "
                  f"burn={ind.burn_rate}x  pages={ind.pages}")
            continue
        exp = case["user_visible"]
        checks = {
            "raw_total": (ind.raw_total, case["requests"]),
            "raw_errors": (ind.raw_errors, case["raw_errors"]),
            "user_total": (ind.user_total, exp["total"]),
            "user_errors": (ind.user_errors, exp["errors"]),
        }
        line_ok = all(g == w for g, w in checks.values())
        rate_ok = approx(ind.user_error_rate, exp["error_rate"])
        burn_ok = approx(ind.burn_rate, exp["burn_rate"], tol=0.5)
        passed = line_ok and rate_ok and burn_ok
        ok = ok and passed
        flag = "PASS" if passed else "FAIL"
        excl_str = ", ".join(f"{e.id}={e.removed}" for e in ind.exclusions if e.removed)
        print(f"[{flag}] {sid} {case['title']}")
        print(f"       raw {ind.raw_errors}/{ind.raw_total}={ind.raw_error_rate:.3%}  "
              f"-> user {ind.user_errors}/{ind.user_total}={ind.user_error_rate:.3%}  "
              f"burn={ind.burn_rate}x  pages={ind.pages}")
        if excl_str:
            print(f"       excluded: {excl_str}")
        if not passed:
            print(f"       EXPECTED total={exp['total']} errors={exp['errors']} "
                  f"rate={exp['error_rate']} burn={exp['burn_rate']}")
    print("\n" + ("ALL R1 CHECKS PASS" if ok else "SOME CHECKS FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
