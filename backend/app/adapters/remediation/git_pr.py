"""R11 - a real Git remediation saga on a local mirror of the mesh-config repo.

Each step is real `git` work in `data/mesh-repo` (created on first use) and each
step has a compensation:

  1. mirror     ensure the repo holds the change that broke things (the
                attributed commit's field at its current value)       -> none
  2. branch     `revert/<incident>-<key>` from main                    -> delete branch
  3. commit     FIELD-LEVEL revert: only the attributed field goes back
                to its previous value (never a whole-file revert)      -> drop branch
  4. merge      --no-ff into main (the "PR merge")                     -> `git revert -m 1`
  5. verify     re-read the file on main; the field must equal the
                previous value                                         -> reopen incident

No shell is used: every call is subprocess.run([...]) with fixed arguments, and
values written into YAML are validated first. This repo is a LOCAL mirror; the
platform never pushes to a remote (no credentials are held).
"""
from __future__ import annotations

import os
import re
import subprocess
import threading
from pathlib import Path
from typing import Any

REPO = Path(os.environ.get("CHA_MESH_REPO", Path(__file__).resolve().parents[3] / "data" / "mesh-repo"))
_LOCK = threading.Lock()
_SAFE = re.compile(r"^[A-Za-z0-9_.:/@+\- ]{1,120}$")
_GIT_ID = ["-c", "user.name=cha-bagan-ops", "-c", "user.email=ops@cha-bagan.invalid",
           "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main", "-c", "core.autocrlf=false"]


class GitError(RuntimeError):
    pass


def _git(*args: str, check: bool = True) -> str:
    p = subprocess.run(["git", *_GIT_ID, *args], cwd=REPO, capture_output=True, text=True, timeout=30)
    if check and p.returncode != 0:
        raise GitError(f"git {args[0]} failed: {(p.stderr or p.stdout).strip()[:300]}")
    return p.stdout.strip()


def _safe(v: Any, what: str) -> str:
    s = str(v if v is not None else "")
    if not _SAFE.match(s):
        raise GitError(f"refusing to write unsafe {what}: {s[:40]!r}")
    return s


def _render(kind: str, name: str, field: str, value: str, extra: dict[str, str]) -> str:
    lines = [f"# mesh config for {name} (local mirror managed by CHA-BAGAN; fictional)",
             f"kind: {kind}", f"name: {name}"]
    for k, v in sorted({**extra, field: value}.items()):
        lines.append(f"{k}: {v}")
    return "\n".join(lines) + "\n"


def _read_field(path: Path, field: str) -> str | None:
    if not path.exists():
        return None
    for ln in path.read_text(encoding="utf-8").splitlines():
        if ln.startswith(f"{field}: "):
            return ln.split(": ", 1)[1]
    return None


def _set_field(path: Path, field: str, value: str) -> None:
    out, hit = [], False
    for ln in path.read_text(encoding="utf-8").splitlines():
        if ln.startswith(f"{field}: "):
            out.append(f"{field}: {value}")
            hit = True
        else:
            out.append(ln)
    if not hit:
        out.append(f"{field}: {value}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def ensure_repo() -> None:
    REPO.mkdir(parents=True, exist_ok=True)
    if not (REPO / ".git").exists():
        _git("init", "-q")
        (REPO / "README.md").write_text("Local mirror of infra/mesh used by CHA-BAGAN remediation (R11).\n",
                                        encoding="utf-8")
        _git("add", "README.md")
        _git("commit", "-q", "-m", "init: mesh-config mirror")
    _git("checkout", "-q", "main")


class GitPRRemediator:
    name = "git_pr"

    def apply(self, *, incident: dict[str, Any], action: dict[str, Any], idempotency_key: str,
              cause: dict[str, Any] | None) -> dict[str, Any]:
        at = incident.get("attribution") or {}
        if action.get("action") != "roll_back" or not at.get("attributed"):
            return {"adapter": self.name, "applied": False, "recovered": False,
                    "detail": f"{action.get('action')}: no config field to revert; nothing written to Git"}
        kind = _safe(at.get("object_kind"), "kind")
        name = _safe(at.get("object_name"), "name")
        field = _safe(at.get("field"), "field")
        prev = _safe(at.get("previous_value"), "previous value")
        cur = _safe(at.get("current_value"), "current value")
        rel = _safe((cause or {}).get("path") or f"infra/mesh/{name}/{kind.lower()}.yaml", "path").lstrip("/")
        if ".." in rel.split("/"):
            raise GitError("path traversal refused")
        if not rel.endswith((".yaml", ".yml")):
            rel = rel.rstrip("/") + f"/{name}-{kind.lower()}.yaml"
        branch = "revert/" + re.sub(r"[^A-Za-z0-9._-]", "-", f"{incident['id']}-{idempotency_key}")[:80]
        steps: list[dict[str, Any]] = []
        with _LOCK:
            ensure_repo()
            # idempotency: this key already produced a merged branch -> return the same result
            if _git("branch", "--list", branch):
                merged = _git("log", "-1", "--format=%H", f"--grep=Merge {branch}", "main")
                return {"adapter": self.name, "applied": True, "replayed": True, "recovered": bool(merged),
                        "branch": branch, "merge_sha": merged, "repo": str(REPO), "file": rel,
                        "detail": "idempotent replay: branch already exists; nothing re-applied"}
            f = REPO / rel
            # 1. mirror: the repo must hold the attributed change (previous -> current)
            if _read_field(f, field) is None:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(_render(kind, name, field, prev, {}), encoding="utf-8")
                _git("add", rel)
                _git("commit", "-q", "-m", f"mirror: {kind}/{name} baseline ({field}={prev})")
            if _read_field(f, field) != cur:
                _set_field(f, field, cur)
                _git("add", rel)
                msg = (cause or {}).get("message") or f"change {field}"
                _git("commit", "-q", "-m", f"{msg} [mirror of {at.get('change_event')}]")
            bad_sha = _git("rev-parse", "HEAD")
            steps.append({"step": "mirror", "ok": True, "sha": bad_sha[:12],
                          "detail": f"main has {field}={cur} (the attributed change)", "compensation": "none"})
            # 2. branch
            _git("checkout", "-q", "-b", branch)
            steps.append({"step": "open_revert_pr", "ok": True, "detail": f"branch {branch}",
                          "compensation": f"git branch -D {branch}"})
            # 3. field-level revert commit
            _set_field(f, field, prev)
            _git("add", rel)
            _git("commit", "-q", "-m", f"revert {kind}/{name} {field} {cur}->{prev} ({incident['id']}, "
                                       f"undo {at.get('change_event')}; field-level, not whole-file)")
            revert_sha = _git("rev-parse", "HEAD")
            diff = _git("diff", f"{bad_sha}..{revert_sha}", "--", rel)
            changed = [ln for ln in diff.splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
            steps.append({"step": "field_level_commit", "ok": len(changed) == 2, "sha": revert_sha[:12],
                          "detail": f"{len(changed)} changed line(s): only `{field}`", "compensation": "drop the branch"})
            # 4. merge (the PR merge) — on conflict, abort and compensate
            _git("checkout", "-q", "main")
            try:
                _git("merge", "--no-ff", "-q", "-m", f"Merge {branch}", branch)
            except GitError as e:
                _git("merge", "--abort", check=False)
                _git("branch", "-D", branch, check=False)
                steps.append({"step": "merge", "ok": False, "detail": str(e), "compensation": "branch deleted"})
                return {"adapter": self.name, "applied": False, "recovered": False, "steps": steps,
                        "detail": "merge conflict: saga compensated (branch deleted), escalate"}
            merge_sha = _git("rev-parse", "HEAD")
            steps.append({"step": "merge", "ok": True, "sha": merge_sha[:12],
                          "compensation": f"git revert -m 1 {merge_sha[:12]}"})
            # 5. verify on main
            now_val = _read_field(f, field)
            steps.append({"step": "verify_on_main", "ok": now_val == prev,
                          "detail": f"{rel}: {field}={now_val}", "compensation": "reopen incident"})
        return {"adapter": self.name, "applied": True, "recovered": now_val == prev, "repo": str(REPO),
                "file": rel, "branch": branch, "revert_sha": revert_sha, "merge_sha": merge_sha,
                "diff": diff, "steps": steps,
                "detail": f"field-level revert {field} {cur}->{prev} merged as {merge_sha[:12]} (local mirror; never pushed)"}

    def compensate(self, *, incident: dict[str, Any], remediation: dict[str, Any]) -> dict[str, Any]:
        merge = remediation.get("merge_sha")
        if not merge:
            return {"adapter": self.name, "compensated": False, "detail": "no merge to compensate"}
        with _LOCK:
            ensure_repo()
            if _git("log", "-1", "--format=%H", f"--grep=Revert \"Merge {remediation.get('branch')}\"", "main"):
                return {"adapter": self.name, "compensated": True, "replayed": True,
                        "detail": "already compensated; nothing re-applied"}
            _git("revert", "--no-edit", "-m", "1", merge)
            sha = _git("rev-parse", "HEAD")
            diff = _git("diff", f"{merge}..{sha}")
        return {"adapter": self.name, "compensated": True, "compensation_sha": sha, "diff": diff,
                "detail": f"saga compensation: merge {merge[:12]} reverted as {sha[:12]}"}


def repo_log(n: int = 15) -> list[dict[str, str]]:
    if not (REPO / ".git").exists():
        return []
    with _LOCK:
        out = _git("log", f"-{n}", "--format=%H%x1f%s%x1f%cI", "main")
    rows = []
    for ln in out.splitlines():
        h, s, t = (ln.split("\x1f") + ["", ""])[:3]
        rows.append({"sha": h, "subject": s, "time": t})
    return rows


def saga_repo_history(name: str, n: int = 30) -> dict[str, Any]:
    """Real `git log -p` of the repo a saga run built for this scenario (empty until it has run)."""
    repo = SAGA_ROOT / re.sub(r"[^A-Za-z0-9._-]", "-", name)[:60]
    if not (repo / ".git").exists():
        return {"repo": None, "commits": [], "branches": []}
    with _LOCK:
        out = _git_in(repo, "log", "--all", f"-{n}", "--date-order", "--format=%x1e%H%x1f%P%x1f%an%x1f%aI%x1f%s%x1f%D",
                      "-p", "-U0", "--no-color", check=False).stdout
        br = _git_in(repo, "branch", "--format=%(refname:short)", check=False).stdout.split()
    commits = []
    for chunk in out.split("\x1e")[1:]:
        head, _, patch = chunk.partition("\n")
        h, parents, an, at, subj, refs = (head.split("\x1f") + [""] * 6)[:6]
        lines = [ln for ln in patch.splitlines() if (ln.startswith(("+", "-")) and not ln.startswith(("+++", "---"))) or ln.startswith("diff --git")]
        commits.append({"sha": h[:12], "parents": [x[:12] for x in parents.split()], "author": an, "time": at,
                        "subject": subj, "refs": refs, "merge": len(parents.split()) > 1, "diff": lines[:40]})
    return {"repo": str(repo), "commits": commits, "branches": br}


# ---------------- R11 saga on an advanced scenario's real change history ----------------
SAGA_ROOT = REPO.parent / "saga-runs"


def _git_in(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run(["git", *_GIT_ID, *args], cwd=repo, capture_output=True, text=True, timeout=30)
    if check and p.returncode != 0:
        raise GitError(f"git {args[0]} failed: {(p.stderr or p.stdout).strip()[:300]}")
    return p


def _rmtree(path: Path) -> None:
    import shutil
    import stat

    def onerr(fn, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        fn(p)
    if path.exists():
        shutil.rmtree(path, onerror=onerr)


def _yaml_set(path: Path, field: str, value: str) -> None:
    """Fields are flattened dotted keys, one per line, sorted: adjacent fields of
    the same object sit on adjacent lines, as in a real DestinationRule."""
    rows = {}
    if path.exists():
        for ln in path.read_text(encoding="utf-8").splitlines():
            if ": " in ln and not ln.startswith("#"):
                k, v = ln.split(": ", 1)
                rows[k] = v
    rows[field] = value
    path.write_text("".join(f"{k}: {v}\n" for k, v in sorted(rows.items())), encoding="utf-8")


def run_fixture_saga(name: str, doc: dict[str, Any], target_ref: str, sync_window: dict | None) -> dict[str, Any]:
    """Replay every git change event of the fixture into a fresh repo, then run the
    revert saga for `target_ref` for real:

      a. try a WHOLE-COMMIT `git revert` on a scratch branch (what a naive bot does)
         and report what it would do (conflict, or undoing a later commit's line);
      b. do the FIELD-LEVEL revert on `revert/<ref>` and merge it --no-ff, unless a
         deny sync window is active (then the merge is held and reported);
      c. verify the field on main, and prove the compensation works by reverting
         the merge on a scratch branch.
    """
    gits = [c for c in doc.get("change_events", []) if c.get("source") == "git" and c.get("path") and c.get("field")]
    gits.sort(key=lambda c: c.get("at", ""))
    target = next((c for c in gits if str(c.get("sha")) == str(target_ref)), None)
    if not target:
        return {"ok": False, "detail": f"{target_ref} is not a git change in this scenario; nothing to revert in Git"}
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "-", name)[:60]
    repo = SAGA_ROOT / safe_name
    steps: list[dict[str, Any]] = []
    with _LOCK:
        _rmtree(repo)
        repo.mkdir(parents=True)
        _git_in(repo, "init", "-q")
        # baseline: every touched field at its previous value
        for c in gits:
            rel = _safe(c["path"], "path")
            if ".." in rel.split("/"):
                raise GitError("path traversal refused")
            f = repo / "infra" / "mesh" / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            cur = {}
            if f.exists():
                cur = dict(ln.split(": ", 1) for ln in f.read_text(encoding="utf-8").splitlines() if ": " in ln)
            if c["field"] not in cur:
                _yaml_set(f, _safe(c["field"], "field"), _safe(c["previous"], "value"))
        _git_in(repo, "add", "-A")
        _git_in(repo, "commit", "-q", "-m", "baseline: mesh config before the window")
        sha_map: dict[str, str] = {}
        for c in gits:
            f = repo / "infra" / "mesh" / c["path"]
            _yaml_set(f, c["field"], _safe(c["current"], "value"))
            _git_in(repo, "add", "-A")
            _git_in(repo, "commit", "-q", "-m", f"{c.get('message', 'change')} [fixture {c['sha']}]",
                    f"--author={c.get('author', 'unknown')} <{c.get('author', 'unknown')}>",
                    *([f"--date={c['at']}"] if c.get("at") else []))   # keep the fixture's own change time
            sha_map[c["sha"]] = _git_in(repo, "rev-parse", "HEAD").stdout.strip()
        steps.append({"step": "mirror_history", "ok": True,
                      "detail": f"{len(gits)} git change(s) replayed as real commits", "compensation": "none"})
        tsha = sha_map[target["sha"]]
        later = [c for c in gits if c["path"] == target["path"] and c.get("at", "") > target.get("at", "")]
        rel = f"infra/mesh/{target['path']}"

        # a. naive whole-commit revert on a scratch branch
        _git_in(repo, "checkout", "-q", "-b", "scratch/naive-revert")
        r = _git_in(repo, "revert", "--no-edit", tsha, check=False)
        if r.returncode != 0:
            out = (r.stdout + chr(10) + r.stderr).splitlines()
            line = next((ln for ln in out if "CONFLICT" in ln), out[0] if out else "conflict")
            naive = {"result": "conflict", "detail": line.strip()[:200]
                     + (f"; the later commit(s) {', '.join(c['sha'] for c in later)} touch the neighbouring line"
                        if later else "")}
            _git_in(repo, "revert", "--abort", check=False)
        else:
            after = (repo / rel).read_text(encoding="utf-8")
            lost = [c for c in later if f"{c['field']}: {c['current']}" not in after]
            naive = {"result": "would undo a later commit" if lost else "clean",
                     "detail": ("would also undo: " + ", ".join(f"{c['sha']} {c.get('message', '')[:50]}" for c in lost))
                     if lost else "whole-commit revert touches only the target field here"}
        _git_in(repo, "checkout", "-q", "-f", "master" if _git_in(repo, "branch", "--list", "master").stdout.strip() else "main")
        main = _git_in(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        steps.append({"step": "naive_whole_commit_revert", "ok": naive["result"] == "clean",
                      "detail": f"{naive['result']}: {naive['detail']}", "compensation": "scratch branch discarded",
                      "refused": naive["result"] != "clean"})

        # b. field-level revert on a PR branch
        branch = f"revert/{target['sha']}"
        _git_in(repo, "checkout", "-q", "-b", branch)
        _yaml_set(repo / rel, target["field"], _safe(target["previous"], "value"))
        _git_in(repo, "add", "-A")
        _git_in(repo, "commit", "-q", "-m",
                f"revert {target['field']} {target['current']}->{target['previous']} (field-level undo of {target['sha']})")
        diff = _git_in(repo, "diff", f"{main}..{branch}").stdout
        changed = [ln for ln in diff.splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
        steps.append({"step": "open_revert_pr", "ok": True, "sha": _git_in(repo, "rev-parse", "HEAD").stdout.strip()[:12],
                      "detail": f"branch {branch}; {len(changed)} changed line(s), only {target['field']}",
                      "compensation": f"git branch -D {branch}"})
        _git_in(repo, "checkout", "-q", main)
        held = bool(sync_window and sync_window.get("active") and sync_window.get("kind") == "deny")
        merge_sha = None
        if held:
            steps.append({"step": "merge", "ok": True, "held": True,
                          "detail": f"HELD: deny sync window active until {sync_window.get('window_end')}; "
                                    "the PR stays open and merges when the window closes",
                          "compensation": "close PR"})
        else:
            _git_in(repo, "merge", "--no-ff", "-q", "-m", f"Merge {branch}", branch)
            merge_sha = _git_in(repo, "rev-parse", "HEAD").stdout.strip()
            steps.append({"step": "merge", "ok": True, "sha": merge_sha[:12],
                          "compensation": f"git revert -m 1 {merge_sha[:12]}"})
        content = (repo / rel).read_text(encoding="utf-8")
        field_ok = f"{target['field']}: {target['previous']}" in content
        kept = [c for c in later if f"{c['field']}: {c['current']}" in content]
        steps.append({"step": "verify_on_main", "ok": (field_ok and len(kept) == len(later)) if not held else True,
                      "detail": (f"{target['field']}={target['previous']} on {main}; later commit(s) kept: "
                                 + (", ".join(c["sha"] for c in kept) or "none")) if not held
                      else "verification waits for the merge + sync after the window",
                      "compensation": "reopen incident"})
        # c. prove the compensation on a scratch branch
        comp = None
        if merge_sha:
            _git_in(repo, "checkout", "-q", "-b", "scratch/compensate")
            _git_in(repo, "revert", "--no-edit", "-m", "1", merge_sha)
            back = f"{target['field']}: {target['current']}" in (repo / rel).read_text(encoding="utf-8")
            comp = {"ok": back, "detail": f"git revert -m 1 {merge_sha[:12]} restores {target['field']}={target['current']}"}
            _git_in(repo, "checkout", "-q", main)
            steps.append({"step": "compensation_tested", "ok": back, "detail": comp["detail"], "compensation": "n/a"})
        log = _git_in(repo, "log", "--format=%h %s", "-12", main).stdout.strip().splitlines()
    return {"ok": all(s["ok"] or s.get("refused") for s in steps), "repo": str(repo), "target": target,
            "later_commits_same_file": [{"sha": c["sha"], "message": c.get("message")} for c in later],
            "naive_revert": naive, "merge_held": held, "merge_sha": merge_sha, "diff": diff, "steps": steps,
            "log": log, "compensation": comp}
