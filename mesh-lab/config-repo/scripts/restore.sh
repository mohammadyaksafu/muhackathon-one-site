#!/usr/bin/env bash
# Put the pool back by hand (normally the agent's revert does this).
set -euo pipefail
cd "$(dirname "$0")/.."
git pull --rebase --quiet
F=mesh/destinationrules/ledger-service.yaml
sed -i.bak -E "s/(maxConnections: )[0-9]+/\1200/" "$F" && rm -f "$F.bak"
git add "$F"
git commit --quiet -m "restore ledger pool: maxConnections 200" || { echo "already 200"; exit 0; }
git push --quiet
echo "pushed $(git rev-parse --short HEAD): maxConnections 200"
