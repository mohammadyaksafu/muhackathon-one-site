# Put the pool back by hand (normally the agent's revert does this).
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$F = "mesh/destinationrules/ledger-service.yaml"
git pull --rebase --quiet
(Get-Content $F -Raw) -replace '(maxConnections: )\d+', '${1}200' | Set-Content $F -NoNewline -Encoding utf8
git add $F
git commit --quiet -m "restore ledger pool: maxConnections 200"
git push --quiet
Write-Output "pushed $(git rev-parse --short HEAD): maxConnections 200"
