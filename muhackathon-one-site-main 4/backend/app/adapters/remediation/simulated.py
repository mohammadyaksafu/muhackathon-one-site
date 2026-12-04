"""Simulated remediation: nothing leaves the process. The fixture's recovery is
modelled as 'rolling back the attributed field restores the previous value'."""
from __future__ import annotations

from typing import Any


class SimulatedRemediator:
    name = "simulated"

    def apply(self, *, incident: dict[str, Any], action: dict[str, Any], idempotency_key: str,
              cause: dict[str, Any] | None) -> dict[str, Any]:
        recovered = action.get("action") == "roll_back"
        return {"adapter": self.name, "applied": True, "simulated": True, "recovered": recovered,
                "detail": f"{action.get('action')} on {action.get('target')} [SIMULATED]"}

    def compensate(self, *, incident: dict[str, Any], remediation: dict[str, Any]) -> dict[str, Any]:
        return {"adapter": self.name, "compensated": True, "simulated": True,
                "detail": "simulated action withdrawn [SIMULATED]"}
