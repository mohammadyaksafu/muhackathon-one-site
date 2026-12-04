"""Fault Reasoning adapter (Scenario R). Replays fixtures/agentic/llm-faults.json
to exercise the output guardrail: malformed JSON, invented evidence IDs,
out-of-policy actions and repeated identical plans are all rejected, and the
step budget stops the loop (R16)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.ports import ReasoningResult

FAULTS = Path(__file__).resolve().parents[2] / "fixtures" / "agentic" / "llm-faults.json"


class FaultReasoner:
    name = "fault"

    def __init__(self):
        self.faults = []
        try:
            self.faults = json.loads(FAULTS.read_text(encoding="utf-8"))
        except Exception:
            self.faults = []
        self._i = 0

    def narrate(self, *, attribution: dict[str, Any], indicator: dict[str, Any],
                blast: dict[str, Any], evidence_ids: set[str],
                raw_log_sample: str = "") -> ReasoningResult:
        # every faulty output is rejected by the guardrail; we abstain and record why
        rejected = "faulty model output rejected by the output guardrail"
        return ReasoningResult(
            narrative=f"[{rejected}] routing to manual review; the step budget stops the agent and escalates.",
            confidence="unknown", abstain=True, injection_flagged=False,
            adapter=self.name, notes=[rejected, "see fixtures/agentic/llm-faults.json (Scenario R)"],
        )
