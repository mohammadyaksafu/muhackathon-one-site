"""Live mesh lab (app/lab.py): detect on Envoy counters, attribute to the real commit from the
repo history, act through a GitHub PR, verify on fresh traffic. GitHub, Envoy and the
access log are faked here; the code paths are the ones the VPS runs."""
import json
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from app import lab
from app.adapters.remediation import github_lab

FILE = """apiVersion: networking.istio.io/v1beta1
kind: DestinationRule
metadata:
  name: ledger-service
spec:
  host: ledger-service.lab.svc.cluster.local
  trafficPolicy:
    connectionPool:
      tcp:
        maxConnections: {n}
      http:
        http1MaxPendingRequests: 10
"""


class FakeGH:
    """An in-memory GitHub repo with path history, branches, PRs and squash merges."""
    repo, configured = "someone/mesh-lab", True

    def __init__(self):
        self.history: list[dict] = []        # newest first, like the API
        self.texts: dict[str, str] = {}
        self.branches: dict[str, str] = {}
        self.prs: list[dict] = []

    def commit(self, text: str, author: str, minutes_ago: float, msg: str, branch: str = "main") -> str:
        sha = f"{len(self.texts) + 1:02d}" + "ab" * 19
        parent = self.branches.get(branch)
        self.texts[sha] = text
        self.branches[branch] = sha
        if branch == "main":
            at = (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
            self.history.insert(0, {"sha": sha, "html_url": f"https://github.com/{self.repo}/commit/{sha}",
                                    "parents": [{"sha": parent}] if parent else [],
                                    "commit": {"author": {"name": author}, "committer": {"date": at}, "message": msg}})
        return sha

    def commits(self, path, branch="main", n=10):
        return self.history[:n]

    def text_at(self, path, ref):
        return self.texts.get(self.branches.get(ref, ref))

    def file(self, path, ref="main"):
        sha = self.branches[ref]
        return self.texts[sha], "blob-" + sha

    def branch(self, name, from_branch="main"):
        self.branches.setdefault(name, self.branches[from_branch])

    def put(self, path, text, blob_sha, branch, message, author=None):
        assert blob_sha == "blob-" + self.branches[branch]
        sha = self.commit(text, (author or {}).get("name", "cha-bagan-ops"), 0, message, branch=branch)
        return {"commit": {"sha": sha, "html_url": f"https://github.com/{self.repo}/commit/{sha}"}}

    def open_pr(self, head, title, body, base="main"):
        for p in self.prs:
            if p["head"] == head:
                return p
        self.prs.append({"number": len(self.prs) + 1, "head": head, "title": title, "body": body,
                         "html_url": f"https://github.com/{self.repo}/pull/{len(self.prs) + 1}", "merged": False})
        return self.prs[-1]

    def call(self, method, path, body=None, raw=False):
        if method == "DELETE" and path.startswith("/git/refs/heads/"):
            self.branches.pop(path[len("/git/refs/heads/"):], None)

    def merge(self, number, title):
        pr = self.prs[number - 1]
        if not pr["merged"]:
            sha = self.commit(self.texts[self.branches[pr["head"]]], "cha-bagan-ops", 0, title)
            pr.update(merged=True, merge_commit_sha=sha)
        return {"merged": True, "sha": pr["merge_commit_sha"]}


class Clock:
    def __init__(self, t):
        self.t = t

    def time(self):
        return self.t

    def sleep(self, s):
        pass


@pytest.fixture()
def rig(client, monkeypatch, tmp_path):
    from app.api.main import svc
    gh = FakeGH()
    gh.commit(FILE.format(n=200), "platform-team", 120, "ledger pool for month-end")
    monkeypatch.setattr(github_lab, "GitHub", lambda *a, **k: gh)
    monkeypatch.setattr(lab, "GitHub", lambda *a, **k: gh)
    clock = Clock(time.time() - 200)
    monkeypatch.setattr(lab, "time", clock)
    log = tmp_path / "access.log"
    log.write_text("")
    monkeypatch.setattr(lab, "ACCESS_LOG", str(log))
    c = {"total": 0.0, "err": 0.0, "cxo": 0.0, "rpo": 0.0, "active": 70.0, "cx_open": 0.0, "rq_pending_open": 0.0}
    monkeypatch.setattr(lab, "envoy_counters", lambda: dict(c))
    monkeypatch.setattr(lab, "ledger_ready", lambda: 1)
    sync = {"limits": {"maxConnections": 200, "http1MaxPendingRequests": 10}, "synced_at": clock.t, "history": []}
    monkeypatch.setattr(lab, "sync_state", lambda: sync)
    for k in ("lab_state", "lab_samples", "lab_rev_cache", "agent_actions"):
        svc.store.set_kv(k, {})

    def step(total: int, err: int):
        """15 s of traffic: counters move and the access log gets the matching lines."""
        clock.t += 15
        c["total"] += total
        c["err"] += err
        c["rpo"] += err
        ts = datetime.now(timezone.utc) - timedelta(seconds=max(0, time.time() - clock.t))
        with log.open("a") as f:
            for i in range(total // 10):
                bad = i < err // 10
                f.write(json.dumps({"start_time": (ts - timedelta(seconds=i * 15 / (total // 10))).isoformat().replace("+00:00", "Z"),
                                    "method": "GET", "path": "/v1/payments/charge",
                                    "response_code": 503 if bad else 200, "response_flags": "UO" if bad else "-",
                                    "duration_ms": 0 if bad else 201, "request_id": f"r{clock.t}-{i}",
                                    "upstream_cluster": lab.CLUSTER}) + "\n")
        return lab.tick(svc)

    def wait_agent():
        for t in threading.enumerate():
            if t.name.startswith("lab-agent-"):
                t.join(60)

    return {"svc": svc, "gh": gh, "clock": clock, "sync": sync, "step": step, "wait": wait_agent}


def _break_and_detect(rig, author: str):
    gh, step = rig["gh"], rig["step"]
    for _ in range(3):
        assert step(1800, 0)["lab"] in ("healthy", "warming up")
    gh.commit(FILE.format(n=20), author, 0.5, "tune ledger pool: maxConnections 20")
    rig["sync"].update(limits={"maxConnections": 20, "http1MaxPendingRequests": 10}, synced_at=rig["clock"].t)
    r = step(1800, 800)
    assert r["lab"] == "healthy"            # one bad interval is not enough
    r = step(1800, 820)
    assert r["lab"] == "incident opened", r
    rig["wait"]()
    return rig["svc"].get(r["incident"])


def _recover(rig, iid):
    svc, step = rig["svc"], rig["step"]
    assert svc.get(iid)["status"] == "VERIFYING"
    rig["sync"].update(limits={"maxConnections": 200, "http1MaxPendingRequests": 10}, synced_at=rig["clock"].t)
    for _ in range(6):
        step(1800, 0)
        if svc.get(iid)["status"] == "RESOLVED":
            break
    inc = svc.get(iid)
    assert inc["status"] == "RESOLVED", inc["status"]
    assert inc["recovery"]["verified"] and inc["recovery"]["method"].startswith("live:")
    assert (svc.store.get_kv("lab_state") or {}).get("open") is None
    return inc


def test_human_change_detected_attributed_approved_reverted_by_pr_and_verified(rig):
    svc, gh = rig["svc"], rig["gh"]
    svc.store.set_kv("agent_autonomy", {"level": "L2"})
    inc = _break_and_detect(rig, "mohammad")
    att = inc["attribution"]
    assert att["attributed"] and att["field"].endswith("maxConnections")
    assert (att["previous_value"], att["current_value"]) == ("200", "20")
    assert att["change_event"] == gh.history[0]["sha"][:12]
    assert inc["indicator"]["pages"] and inc["status"] == "AWAITING_APPROVAL"
    assert any(g["guard"] == "human_recency" and not g["passed"] for g in inc["plan"]["guard_trail"])
    traj = svc.store.get_trajectory(inc["lab"]["trajectory"])
    assert traj["status"] == "done" and traj["disposition"] == "awaiting_approval"
    assert not gh.prs                                       # nothing happens without a human

    svc.approve(inc["id"], "sre")
    svc.execute(inc["id"], "lab-test-1", actor="sre")
    pr = gh.prs[0]
    assert pr["merged"] and "maxConnections" in pr["title"]
    main = gh.file("x")[0]
    assert "maxConnections: 200" in main and main.replace("200", "20") == FILE.format(n=20)   # field-level only
    _recover(rig, inc["id"])


def test_bot_change_at_L3_is_fixed_by_the_agent_without_a_click(rig):
    svc, gh = rig["svc"], rig["gh"]
    svc.store.set_kv("agent_autonomy", {"level": "L3"})
    inc = _break_and_detect(rig, "ci-bot-chaos")
    traj = svc.store.get_trajectory(inc["lab"]["trajectory"])
    assert traj["disposition"] == "executed_L3", traj.get("stopped_reason")
    assert gh.prs and gh.prs[0]["merged"]
    _recover(rig, inc["id"])
    svc.store.set_kv("agent_autonomy", {"level": "L1"})


def test_set_field_changes_one_value_and_refuses_unsafe_input():
    new, old = github_lab.set_field(FILE.format(n=20), "trafficPolicy.connectionPool.tcp.maxConnections", "200")
    assert old == "20" and new == FILE.format(n=200)
    with pytest.raises(ValueError):
        github_lab.set_field(FILE, "x.maxConnections", "1; rm -rf /")


def test_console_pool_card_commits_as_the_operator_or_as_a_bot(rig, admin, viewer, client):
    gh = rig["gh"]
    r = client.post("/lab/pool", json={"value": 20, "bot": False}, headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["before"] == 200 and gh.history[0]["commit"]["author"]["name"] == "admin"
    assert "maxConnections: 20" in gh.file("x")[0]
    assert client.post("/lab/pool", json={"value": 20}, headers=admin).json()["changed"] is False
    r = client.post("/lab/pool", json={"value": 10, "bot": True}, headers=admin)
    assert gh.history[0]["commit"]["author"]["name"] == "ci-bot-chaos" and r.json()["bot"] is True
    assert client.post("/lab/pool", json={"value": 7}, headers=admin).status_code == 422
    assert client.post("/lab/pool", json={"value": 20}, headers=viewer).status_code == 403
    client.post("/lab/pool", json={"value": 200}, headers=admin)
    assert "maxConnections: 200" in gh.file("x")[0]
