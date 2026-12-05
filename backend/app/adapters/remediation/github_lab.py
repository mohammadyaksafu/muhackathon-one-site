"""Remediation through a real GitHub pull request on the live lab's config repo.

The live lab (docker-compose.lab.yml) syncs a DestinationRule from a GitHub repo into
an Envoy sidecar. When the platform rolls back an attributed field it:

  1. reads the file on main and checks the field still holds the bad value;
  2. creates branch `cha-bagan/<incident>-<key>` and commits a FIELD-LEVEL revert
     (only that one value changes, the rest of the file is untouched);
  3. opens a pull request that cites the incident, the evidence and the cause commit;
  4. merges it (squash). The GitOps sync applies main within ~10 s.

Compensation (saga) opens and merges a second PR that puts the value back.
Idempotent per key: a retried row finds its branch/PR and finishes it instead of
opening another. The token is a fine-grained token scoped to that one repo
(Contents + Pull requests: read/write), read from MESH_LAB_TOKEN; it is never logged.
"""
from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Optional

API = os.environ.get("GITHUB_API", "https://api.github.com")
_SAFE_VALUE = re.compile(r"^[0-9]{1,6}$")


class GitHubError(RuntimeError):
    pass


class GitHub:
    """The few GitHub REST calls the lab needs (stdlib only)."""

    def __init__(self, repo: Optional[str] = None, token: Optional[str] = None, api: str = API):
        self.repo = repo if repo is not None else os.environ.get("MESH_LAB_REPO", "")
        self.token = token if token is not None else os.environ.get("MESH_LAB_TOKEN", "")
        self.api = api

    @property
    def configured(self) -> bool:
        return bool(self.repo and self.token)

    def call(self, method: str, path: str, body: Any = None, raw: bool = False) -> Any:
        if not self.configured:
            raise GitHubError("MESH_LAB_REPO / MESH_LAB_TOKEN are not set")
        req = urllib.request.Request(
            f"{self.api}/repos/{self.repo}{path}", method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self.token}", "User-Agent": "cha-bagan-ops",
                     "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            raise GitHubError(f"GitHub {method} {path.split('?')[0]} -> {e.code}: {detail}") from None
        if raw:
            return data.decode()
        return json.loads(data) if data else {}

    # -- reads
    def commits(self, path: str, branch: str = "main", n: int = 10) -> list[dict]:
        return self.call("GET", f"/commits?path={path}&sha={branch}&per_page={n}")

    def file(self, path: str, ref: str = "main") -> tuple[str, str]:
        """(text, blob sha) of a file at a ref."""
        d = self.call("GET", f"/contents/{path}?ref={ref}")
        return base64.b64decode(d["content"]).decode(), d["sha"]

    def text_at(self, path: str, ref: str) -> Optional[str]:
        try:
            return self.call("GET", f"/contents/{path}?ref={ref}", raw=True)
        except GitHubError as e:
            if "-> 404" in str(e):
                return None
            raise

    # -- writes
    def branch(self, name: str, from_branch: str = "main") -> None:
        try:
            self.call("GET", f"/git/ref/heads/{name}")
            return                                   # exists: a retried row
        except GitHubError as e:
            if "-> 404" not in str(e):
                raise
        sha = self.call("GET", f"/git/ref/heads/{from_branch}")["object"]["sha"]
        self.call("POST", "/git/refs", {"ref": f"refs/heads/{name}", "sha": sha})

    def put(self, path: str, text: str, blob_sha: str, branch: str, message: str,
            author: Optional[dict] = None) -> dict:
        body = {"message": message, "branch": branch, "sha": blob_sha,
                "content": base64.b64encode(text.encode()).decode()}
        if author:
            body["author"] = body["committer"] = author
        return self.call("PUT", f"/contents/{path}", body)

    def open_pr(self, head: str, title: str, body: str, base: str = "main") -> dict:
        owner = self.repo.split("/")[0]
        found = self.call("GET", f"/pulls?state=all&head={owner}:{head}")
        if found:
            return found[0]
        return self.call("POST", "/pulls", {"title": title, "head": head, "base": base, "body": body})

    def merge(self, number: int, title: str) -> dict:
        pr = self.call("GET", f"/pulls/{number}")
        if pr.get("merged"):
            return {"merged": True, "sha": pr.get("merge_commit_sha")}
        return self.call("PUT", f"/pulls/{number}/merge", {"merge_method": "squash", "commit_title": title})


def set_field(text: str, field: str, value: str) -> tuple[str, Optional[str]]:
    """Set one YAML scalar by its last path segment (maxConnections, ...), keeping every
    other byte. Returns (new text, old value) or (text, None) when the key is absent."""
    key = field.rsplit(".", 1)[-1]
    if not re.fullmatch(r"[A-Za-z0-9]{1,64}", key):
        raise ValueError(f"unsafe field {field!r}")
    if not _SAFE_VALUE.match(value):
        raise ValueError(f"refusing to write {value!r}: only small integers are expected here")
    m = re.search(rf"^(\s*{key}:\s*)(\S+)", text, re.M)
    if not m:
        return text, None
    return text[:m.start(2)] + value + text[m.end(2):], m.group(2)


class GitHubLabRemediator:
    name = "github_lab"

    def __init__(self, gh: Optional[GitHub] = None):
        self.gh = gh or GitHub()
        self.path = os.environ.get("MESH_LAB_PATH", "mesh/destinationrules/ledger-service.yaml")

    def _change(self, *, incident: dict, key: str, field: str, want: str, expect: Optional[str],
                title: str, body: str, kind: str) -> dict[str, Any]:
        gh = self.gh
        text, blob = gh.file(self.path)
        new, cur = set_field(text, field, want)
        if cur is None:
            return {"adapter": self.name, "applied": False, "recovered": False,
                    "detail": f"{field} not found in {self.path} on main; nothing changed"}
        if cur == want:
            return {"adapter": self.name, "applied": True, "recovered": None, "already": True,
                    "detail": f"{field} is already {want} on main (someone fixed it first); no PR needed"}
        if expect is not None and cur != expect:
            return {"adapter": self.name, "applied": False, "recovered": False,
                    "detail": f"{field} on main is {cur}, not the attributed {expect}: the file moved on, "
                              "a human must decide (no blind overwrite)"}
        slug = re.sub(r"[^A-Za-z0-9-]", "-", f"{incident['id']}-{kind}-{key[-8:]}").lower()
        br = f"cha-bagan/{slug}"
        gh.branch(br)
        btext, bblob = gh.file(self.path, br)
        bnew, bcur = set_field(btext, field, want)
        if bcur != want:
            gh.put(self.path, bnew, bblob, br, title)
        pr = gh.open_pr(br, title, body)
        m = gh.merge(pr["number"], f"{title} (#{pr['number']})")
        try:                                    # tidy: the merged branch is no longer needed
            gh.call("DELETE", f"/git/refs/heads/{br}")
        except Exception:
            pass
        return {"adapter": self.name, "applied": True, "recovered": None,
                "pr_number": pr["number"], "pr_url": pr.get("html_url"), "branch": br,
                "merge_sha": m.get("sha"), "repo": gh.repo, "path": self.path, "field": field,
                "from": cur, "to": want,
                "detail": f"PR #{pr['number']} merged on {gh.repo}: {field} {cur} -> {want}; "
                          "the GitOps sync applies main within ~10 s"}

    def apply(self, *, incident: dict[str, Any], action: dict[str, Any], idempotency_key: str,
              cause: Optional[dict] = None) -> dict[str, Any]:
        att = incident.get("attribution") or {}
        if action.get("action") != "roll_back" or not att.get("attributed"):
            return {"adapter": self.name, "applied": False, "recovered": False,
                    "detail": f"{action.get('action')} is not a field rollback; the lab only reverts Git changes"}
        field, prev, bad = att["field"], str(att["previous_value"]), str(att["current_value"])
        ev = ", ".join(e["ref"] for e in att.get("evidence") or [])[:300]
        ind = incident.get("indicator") or {}
        body = (f"**{incident['id']}** — automatic field-level revert by CHA-BAGAN OPS AI\n\n"
                f"- Cause: commit `{att.get('change_event')}` by {att.get('author')} set `{field}` {prev} → {bad}\n"
                f"- Mechanism: {att.get('mechanism')}\n"
                f"- User-visible error rate {float(ind.get('user_error_rate') or 0):.2%}, burn {ind.get('burn_rate')}x\n"
                f"- Evidence: {ev}\n"
                f"- Only `{field}` changes; every other line is untouched.\n\n"
                f"Idempotency key `{idempotency_key}`. Compensation: the platform can revert this PR.")
        return self._change(incident=incident, key=idempotency_key, field=field, want=prev, expect=bad,
                            title=f"revert {field.rsplit('.', 1)[-1]} {bad} -> {prev} ({incident['id']})",
                            body=body, kind="revert")

    def compensate(self, *, incident: dict[str, Any], remediation: dict[str, Any]) -> dict[str, Any]:
        if not remediation.get("pr_number"):
            return {"adapter": self.name, "compensated": False, "detail": "no PR was merged; nothing to undo"}
        res = self._change(incident=incident, key=remediation.get("merge_sha") or "x", field=remediation["field"],
                           want=str(remediation["from"]), expect=str(remediation["to"]),
                           title=f"undo {incident['id']} revert (saga compensation)",
                           body=f"Compensates PR #{remediation['pr_number']} for {incident['id']}.", kind="undo")
        return {**res, "compensated": bool(res.get("applied")),
                "detail": "compensated: " + res.get("detail", "")}
