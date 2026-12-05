"""Fixture adapter: replays Appendix A compact scenarios into domain records.

This is the driven adapter behind the telemetry ports for Part I. It turns the
shipped compact form (columns + rows) into named-field domain objects with
absolute timestamps (Appendix A.2).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app.core.models import ConfigRevision, RequestObs

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "fixtures"
# Live-lab scenarios (LAB-n) are built from real telemetry by app/lab.py and saved next to the store.
import os as _os
LAB_DIR = Path(_os.environ.get("CHA_LAB_DIR") or Path(_os.environ.get("CHA_DB") or FIXTURES_DIR.parent / "data" / "x").parent / "lab")


class Scenario:
    """A loaded Part I scenario (raw dicts kept for metrics/logs/spans/context)."""

    def __init__(self, raw: dict[str, Any]):
        self.raw = raw
        self.id: str = raw.get("scenario", "?")
        self.title: str = raw.get("title", "")
        self.window: dict = raw["window"]
        self.context: dict = raw.get("context", {})
        self.metric_series: list[dict] = raw.get("metric_series", [])
        self.log_lines: list[dict] = raw.get("log_lines", [])
        self.trace_spans: list[dict] = raw.get("trace_spans", [])
        self.errata: Any = raw.get("errata")

        start = datetime.fromisoformat(self.window["start"])
        cols = raw["request_observations"]["columns"]
        self.requests: list[RequestObs] = []
        for n, row in enumerate(raw["request_observations"]["rows"], start=1):
            d = dict(zip(cols, row))
            self.requests.append(
                RequestObs(
                    id=f"REQ-{n:05d}",
                    timestamp=(start + timedelta(seconds=d["timestamp"])).isoformat(),
                    route=d["route"],
                    service=d["service"],
                    outcome=d["outcome"],
                    attempt_number=int(d["attempt_number"]),
                    is_canary=bool(d["is_canary"]),
                    mesh_rejected=bool(d["mesh_rejected"]),
                    latency_ms=int(d["latency_ms"]),
                )
            )
        self.config_revisions: list[ConfigRevision] = [
            ConfigRevision(**{k: c[k] for k in ConfigRevision.__annotations__})
            for c in raw.get("config_revisions", [])
        ]

    @property
    def edge_services(self) -> set[str]:
        return {s["id"] for s in self.context.get("services", []) if s.get("edge_path")}

    @property
    def controllers(self) -> list[dict]:
        return self.context.get("controllers", [])

    def window_end(self) -> datetime:
        return datetime.fromisoformat(self.window["end"])


def load_scenario(sid: str, corrected: bool = False) -> Scenario:
    folder = FIXTURES_DIR / "corrected" if corrected else FIXTURES_DIR
    if sid.startswith("LAB-") and sid[4:].isdigit():
        folder = LAB_DIR
    path = folder / f"scenario-{sid}.compact.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    return Scenario(raw)
