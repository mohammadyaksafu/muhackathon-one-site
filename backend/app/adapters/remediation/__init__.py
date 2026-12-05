"""Remediation adapters behind one port (Section 19 Ports & Adapters, R5/R11).

  simulated - records the action and flips the fixture's recovery flag (default)
  git_pr    - a real Git saga on a local mirror of the mesh-config repository:
              branch -> field-level revert commit -> merge; compensation reverts
              the merge. Uses `git` through subprocess with fixed arguments.

The worker is the only caller; both adapters are idempotent per idempotency key.
"""
from __future__ import annotations

from app.core.ports import RemediationPort

ADAPTERS = ("simulated", "git_pr")


def get_remediator(name: str) -> RemediationPort:
    if name == "github_lab":   # live lab only: chosen per incident, not from the console switch
        from .github_lab import GitHubLabRemediator
        return GitHubLabRemediator()
    if name == "git_pr":
        from .git_pr import GitPRRemediator
        return GitPRRemediator()
    from .simulated import SimulatedRemediator
    return SimulatedRemediator()
