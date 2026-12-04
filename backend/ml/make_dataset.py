"""Build the labelled M2 dataset with a TEMPLATE-LEVEL split.

Each template is assigned to train or test as a whole, so test phrasings are
never seen in training (a line-level split would leak and inflate accuracy).
Lines are rendered in several log formats so format is not a shortcut.
"""
from __future__ import annotations

import json
import random

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from templates import T  # noqa: E402

SVCS = ["payments-api", "ledger-service", "inventory-service", "kyc-service", "fx-rates-service", "checkout", "orders"]
FORMATS = [
    lambda m, r: m,
    lambda m, r: f"2026-12-03T02:{r.randint(0,59):02d}:{r.randint(0,59):02d}Z ERROR {m}",
    lambda m, r: json.dumps({"level": r.choice(["error", "warn"]), "msg": m, "service": r.choice(SVCS)}),
    lambda m, r: f"[{r.choice(SVCS)}] {r.choice(['E', 'W'])} {m}",
    lambda m, r: f"level=error ts=2026-12-03T02:0{r.randint(0,9)}:00Z caller=client.go:{r.randint(10,400)} msg=\"{m}\"",
]


def fill(t: str, r: random.Random) -> str:
    return (t.replace("{up}", r.choice(SVCS)).replace("{svc}", r.choice(SVCS))
             .replace("{pod}", f"{r.choice(SVCS)}-{r.randint(1000,9999)}-{r.choice('abcdxyz')}{r.randint(10,99)}")
             .replace("{ip}", f"10.{r.randint(0,255)}.{r.randint(0,255)}.{r.randint(1,254)}")
             .replace("{n}", str(r.randint(2, 5000))).replace("{ms}", str(r.randint(50, 30000))))


def build(seed: int = 7, per_template: int = 12, test_frac: float = 0.3):
    r = random.Random(seed)
    train, test = [], []
    for label, temps in T.items():
        idx = list(range(len(temps)))
        r.shuffle(idx)
        k = max(1, round(len(temps) * test_frac))
        test_ids = set(idx[:k])
        for i, t in enumerate(temps):
            dest = test if i in test_ids else train
            for _ in range(per_template):
                dest.append({"text": FORMATS[r.randrange(len(FORMATS))](fill(t, r), r), "label": label, "template": f"{label}#{i}"})
    return train, test


if __name__ == "__main__":
    tr, te = build()
    print(len(tr), "train", len(te), "test")
