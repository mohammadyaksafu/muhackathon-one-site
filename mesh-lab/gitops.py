"""GitOps sync (the lab's Argo CD): Git is the source of truth for the mesh.

Every INTERVAL seconds it reads the DestinationRule from the GitHub repo's main branch.
When the commit changes, it renders the Envoy cluster (connection-pool limits) and moves
it into Envoy's watched directory, which Envoy hot-reloads. State goes to STATE_FILE for
the platform. Without a token it keeps the last good config and says why.
"""
import json
import os
import time
import urllib.error
import urllib.request

import yaml

REPO = os.environ.get("MESH_LAB_REPO", "")
TOKEN = os.environ.get("MESH_LAB_TOKEN", "")
PATH = os.environ.get("MESH_LAB_PATH", "mesh/destinationrules/ledger-service.yaml")
BRANCH = os.environ.get("MESH_LAB_BRANCH", "main")
INTERVAL = float(os.environ.get("SYNC_INTERVAL", "10"))
DYN = os.environ.get("ENVOY_DYN_DIR", "/etc/envoy/dyn")
STATE_FILE = os.environ.get("STATE_FILE", "/lab/state/sync.json")
ACCESS_LOG = os.environ.get("ACCESS_LOG", "/var/log/envoy/access.log")
CLUSTER = "outbound|8080||ledger-service.lab.svc.cluster.local"
DEFAULT = {"maxConnections": 200, "http1MaxPendingRequests": 10}

CDS = """resources:
- "@type": type.googleapis.com/envoy.config.cluster.v3.Cluster
  name: "{cluster}"
  connect_timeout: 1s
  type: STRICT_DNS
  lb_policy: ROUND_ROBIN
  circuit_breakers:
    thresholds:
    - priority: DEFAULT
      max_connections: {max_connections}
      max_pending_requests: {max_pending}
      max_requests: 1000
      max_retries: 3
  load_assignment:
    cluster_name: "{cluster}"
    endpoints:
    - lb_endpoints:
      - endpoint:
          address:
            socket_address: {{address: ledger, port_value: 8080}}
"""


def gh(url: str, raw: bool = False):
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {TOKEN}", "User-Agent": "cha-bagan-gitops",
        "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = r.read()
    return data.decode() if raw else json.loads(data)


def render(limits: dict) -> None:
    os.makedirs(DYN, exist_ok=True)
    tmp = os.path.join(DYN, ".cds.yaml.tmp")
    with open(tmp, "w") as f:
        f.write(CDS.format(cluster=CLUSTER, max_connections=int(limits["maxConnections"]),
                           max_pending=int(limits["http1MaxPendingRequests"])))
    os.replace(tmp, os.path.join(DYN, "cds.yaml"))      # a move into the watched dir: Envoy reloads


def limits_of(doc: dict) -> dict:
    pool = ((doc.get("spec") or {}).get("trafficPolicy") or {}).get("connectionPool") or {}
    return {"maxConnections": int((pool.get("tcp") or {}).get("maxConnections", DEFAULT["maxConnections"])),
            "http1MaxPendingRequests": int((pool.get("http") or {}).get("http1MaxPendingRequests",
                                                                      DEFAULT["http1MaxPendingRequests"]))}


def save(state: dict) -> None:
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)


def main() -> None:
    state = {"repo": REPO, "path": PATH, "branch": BRANCH, "synced_sha": None, "limits": DEFAULT,
             "ok": False, "error": None, "history": []}
    try:
        state.update({k: v for k, v in json.load(open(STATE_FILE)).items() if k in state})
    except Exception:
        pass
    render(state["limits"])
    while True:
        state["checked_at"] = time.time()
        if not (REPO and TOKEN):
            state.update(ok=False, error="MESH_LAB_REPO / MESH_LAB_TOKEN not set: keeping the last good config")
        else:
            try:
                head = gh(f"https://api.github.com/repos/{REPO}/commits?path={PATH}&sha={BRANCH}&per_page=1")
                sha = head[0]["sha"] if head else None
                if sha and sha != state["synced_sha"]:
                    limits = limits_of(yaml.safe_load(gh(f"https://api.github.com/repos/{REPO}/contents/{PATH}?ref={sha}", raw=True)))
                    render(limits)
                    state["history"] = ([{"sha": sha, "at": time.time(), "limits": limits,
                                          "message": head[0]["commit"]["message"][:120]}] + state["history"])[:20]
                    state.update(synced_sha=sha, synced_at=time.time(), limits=limits)
                    print(f"synced {sha[:7]}: {limits}", flush=True)
                state.update(ok=True, error=None)
            except Exception as e:                     # GitHub down: keep serving the last good config
                state.update(ok=False, error=f"{type(e).__name__}: {str(e)[:200]}")
        try:                                           # cap the access log (~40 min of lab traffic)
            if os.path.getsize(ACCESS_LOG) > 80 * 1024 * 1024:
                open(ACCESS_LOG, "w").close()
        except OSError:
            pass
        save(state)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
