"""Deterministic Reasoning adapter. No model, no key. Produces a clear, honest
narrative from the structured attribution. This is the fail-closed fallback and
the baseline the LLM adapter must beat."""
from __future__ import annotations

from typing import Any

from app.core.ports import ReasoningResult


class RulesReasoner:
    name = "rules"

    def narrate(self, *, attribution: dict[str, Any], indicator: dict[str, Any],
                blast: dict[str, Any], evidence_ids: set[str],
                raw_log_sample: str = "") -> ReasoningResult:
        if not attribution.get("attributed"):
            return ReasoningResult(
                narrative=(
                    f"No specific cause could be attributed: {attribution.get('decline_reason','insufficient evidence')}. "
                    f"The user-visible error rate is {indicator.get('user_error_rate',0):.3%} "
                    f"(burn {indicator.get('burn_rate',0)}x). Routing to manual review; "
                    f"missing: {', '.join(attribution.get('missing_evidence') or []) or 'a specific object/field/change'}."
                ),
                confidence="unknown", abstain=True, adapter=self.name,
            )
        narrative = (
            f"The user-visible indicator is {indicator.get('user_error_rate',0):.3%} "
            f"(burn {indicator.get('burn_rate',0)}x, {'paging' if indicator.get('pages') else 'below page threshold'}). "
            f"The mesh mechanism is {attribution.get('mechanism','an upstream failure')}. "
            f"This attributes to {attribution.get('object_kind')}/{attribution.get('object_name')}, "
            f"field {attribution.get('field')}, changed {attribution.get('previous_value')}→"
            f"{attribution.get('current_value')} in commit {attribution.get('change_event')} "
            f"by {attribution.get('author')}. Severity {blast.get('severity')}: {blast.get('severity_reason')}. "
            f"Evidence: {len(evidence_ids)} linked record(s)."
        )
        return ReasoningResult(narrative=narrative, confidence=attribution.get("confidence", "high"),
                               adapter=self.name)
