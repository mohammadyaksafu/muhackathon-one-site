# CHA-BAGAN mesh lab — config repo

This repo is the **source of truth** for a small, real service mesh running next to
CHA-BAGAN OPS AI (http://165.99.219.251:8096 → **Live Lab**).

```
this repo (DestinationRule) --GitOps sync, 10 s--> Envoy sidecar --> ledger-service
payments-api traffic (≈120 req/s) ------------------^
```

## Break it, watch the agent fix it

```bash
git clone https://github.com/mohammadyaksafu/cha-bagan-mesh-lab.git
cd cha-bagan-mesh-lab
./scripts/break.sh            # maxConnections 200 -> 20, pushed to main     (Windows: .\scripts\break.ps1)
```

Within about a minute:

1. the GitOps sync applies the change and Envoy starts rejecting calls with **503 UO** (pool overflow) — about 45% of requests fail;
2. the platform's detector sees the user-visible error rate burn the error budget and opens **INC-LAB-n**;
3. the bounded agent investigates on live data (Envoy stats, access log, this repo's history), attributes the
   failure to **your commit**, and proposes a field-level revert;
4. you click **Approve** (you changed it less than 30 minutes ago, so a human must approve) — the platform opens a
   **pull request here** that sets `maxConnections` back and merges it;
5. the sync applies the revert, errors stop, and the platform verifies recovery on the same error rate.

`./scripts/break.sh 20 --bot` commits as `ci-bot-chaos` instead: with autonomy **L3** the safety chain lets the
agent dry-run and merge its own revert with no click.

`./scripts/restore.sh` puts it back by hand.
