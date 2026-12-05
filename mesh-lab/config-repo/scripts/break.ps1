# Break the mesh for real (Windows PowerShell): lower the pool and push to main.
#   .\scripts\break.ps1            maxConnections -> 20, committed as you
#   .\scripts\break.ps1 10         another value
#   .\scripts\break.ps1 20 -Bot    committed as ci-bot-chaos (a bot change)
param([int]$N = 20, [switch]$Bot)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$F = "mesh/destinationrules/ledger-service.yaml"
git pull --rebase --quiet
(Get-Content $F -Raw) -replace '(maxConnections: )\d+', "`${1}$N" | Set-Content $F -NoNewline -Encoding utf8
git add $F
if ($Bot) {
  git -c user.name="ci-bot-chaos" -c user.email="ci-bot-chaos@users.noreply.github.com" commit --quiet -m "tune ledger pool: maxConnections $N"
} else {
  git commit --quiet -m "tune ledger pool: maxConnections $N"
}
git push --quiet
Write-Output "pushed $(git rev-parse --short HEAD): maxConnections $N. The GitOps sync applies it within ~10 s."
