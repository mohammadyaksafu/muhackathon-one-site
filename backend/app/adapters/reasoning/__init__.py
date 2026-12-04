"""Reasoning adapters behind one port: llm | rules | fault (Section 19, R15/R16).

Selection comes from config/agent.yaml (reasoning.adapter) or the CHA_REASONING
environment variable. The LLM adapter fails closed to rules on any error so the
workflow stays usable (Section 7 / 14C circuit breaker).
"""
from __future__ import annotations

import os
from typing import Any

from app.core.ports import ReasoningPort


def get_reasoner(agent_cfg: dict[str, Any] | None = None, force: str | None = None) -> ReasoningPort:
    cfg = (agent_cfg or {}).get("reasoning", {}) if agent_cfg else {}
    choice = force or os.environ.get("CHA_REASONING") or cfg.get("adapter", "rules")

    if choice == "llm":
        from .llm import LLMReasoner
        from .rules import RulesReasoner
        try:
            return LLMReasoner(cfg.get("llm", {}), fallback=RulesReasoner())
        except Exception:
            return RulesReasoner()
    if choice == "fault":
        from .fault import FaultReasoner
        return FaultReasoner()
    from .rules import RulesReasoner
    return RulesReasoner()
