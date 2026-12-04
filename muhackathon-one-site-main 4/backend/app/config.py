"""Configuration loading. Values live here, never as constants in the core."""
from __future__ import annotations

from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore
except Exception:  # pragma: no cover
    yaml = None

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"


def _load_yaml(path: Path) -> dict[str, Any]:
    if yaml is None:
        raise RuntimeError(
            "PyYAML is required to read config. Install with: pip install pyyaml"
        )
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def load_slo(path: Path | None = None) -> dict[str, Any]:
    return _load_yaml(path or CONFIG_DIR / "slo.yaml")


def load_agent(path: Path | None = None) -> dict[str, Any]:
    return _load_yaml(path or CONFIG_DIR / "agent.yaml")


def service_objective(slo: dict, service: str = "payments-api") -> float:
    return float(slo["services"][service]["objective"])


def exclusion_cfg(slo: dict) -> list[dict]:
    return slo.get("exclusions", [])


def page_threshold(slo: dict) -> float:
    """Tier-1 burn factor is the page threshold (Section 5 ladder)."""
    ladder = slo.get("burn_rate_ladder", [])
    return float(next((t["factor"] for t in ladder if t.get("tier") == 1), 14.4))
