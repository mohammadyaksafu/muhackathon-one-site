"""Planner adapters for the bounded agent (R15): who chooses the next typed tool.

  rules  - app.agent.RulesPlanner, deterministic (default, fallback, test oracle)
  llm    - LLMPlanner here: OpenAI or Anthropic tool calling over the allowlisted tools

The guardrails stay in app.agent: a planner only proposes the next call.
"""
from __future__ import annotations

import os
from typing import Any, Optional


def make_planner(choice: str = "auto") -> tuple[Optional[Any], Optional[str]]:
    """Return (planner, note). planner None means the rules planner; note says why."""
    choice = (choice or "auto").lower()
    if choice == "rules":
        return None, None
    if choice == "auto" and (os.environ.get("CHA_REASONING") or "rules").lower() == "rules":
        return None, "reasoning adapter is rules (CHA_REASONING), so the rules planner runs"
    try:
        from app.adapters.planner.llm import LLMPlanner
        return LLMPlanner(), None
    except Exception as e:   # missing key or package: run with rules and say so
        return None, f"LLM planner unavailable ({e}); the rules planner runs"
