"""Swap-live adapter selection (Section 19, p.42).

The choice per port is stored in the shared store (kv 'adapters'), so every API
instance and the worker pick it up on their next request without a restart.
Defaults come from configuration (env / config/agent.yaml).
"""
from __future__ import annotations

import os
from typing import Any

from app.adapters.reasoning import get_reasoner
from app.adapters.remediation import ADAPTERS as REMEDIATION_ADAPTERS, get_remediator

PORTS: dict[str, tuple[str, ...]] = {
    "reasoning": ("llm", "rules", "fault"),
    "remediation": REMEDIATION_ADAPTERS,
}


def defaults(agent_cfg: dict[str, Any] | None) -> dict[str, str]:
    cfg = agent_cfg or {}
    return {
        "reasoning": os.environ.get("CHA_REASONING") or (cfg.get("reasoning") or {}).get("adapter", "rules"),
        "remediation": os.environ.get("CHA_REMEDIATION") or (cfg.get("remediation") or {}).get("adapter", "simulated"),
    }


class AdapterRegistry:
    def __init__(self, store, agent_cfg: dict[str, Any] | None):
        self.store = store
        self.agent_cfg = agent_cfg or {}
        self._cache: dict[tuple[str, str], Any] = {}

    def selection(self) -> dict[str, str]:
        sel = defaults(self.agent_cfg)
        sel.update({k: v for k, v in (self.store.get_kv("adapters") or {}).items() if k in PORTS})
        return sel

    def set(self, port: str, choice: str) -> dict[str, str]:
        if port not in PORTS:
            raise KeyError(port)
        if choice not in PORTS[port]:
            raise ValueError(f"adapter '{choice}' is not one of {list(PORTS[port])} for port '{port}'")
        cur = dict(self.store.get_kv("adapters") or {})
        cur[port] = choice
        self.store.set_kv("adapters", cur)
        return self.selection()

    def _get(self, port: str, factory):
        choice = self.selection()[port]
        key = (port, choice)
        if key not in self._cache:
            self._cache[key] = factory(choice)
        return self._cache[key]

    def reasoner(self):
        def make(choice: str):
            cfg = dict(self.agent_cfg)
            cfg["reasoning"] = {**(cfg.get("reasoning") or {}), "adapter": choice}
            return get_reasoner(cfg, force=choice)
        return self._get("reasoning", make)

    def remediator(self):
        return self._get("remediation", get_remediator)

    def describe(self) -> dict[str, Any]:
        sel = self.selection()
        return {"ports": {p: {"selected": sel[p], "options": list(opts),
                              "active_name": getattr(self.reasoner() if p == "reasoning" else self.remediator(), "name", sel[p])}
                          for p, opts in PORTS.items()},
                "note": "stored in the shared store: every API instance and the worker switch on their next request, no restart"}
