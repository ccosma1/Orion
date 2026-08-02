# Orion — run due paper DCA once (for Task Scheduler unattended paper runs)
# Schedule example (while PC is on):
#   schtasks /Create /TN "OrionDCA" /TR "powershell -NoProfile -ExecutionPolicy Bypass -File `"...\scripts\run_dca_due.ps1`"" /SC HOURLY
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:PYTHONPATH = $Root
$py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

# Prefer API if Orion is already running
try {
  $r = Invoke-RestMethod -Method POST -Uri "http://127.0.0.1:8787/api/dca/run" -TimeoutSec 8
  Write-Host "DCA via running app:" ($r | ConvertTo-Json -Compress)
  exit 0
} catch {
  # Fall through to offline runner
}

& $py -c @"
from app.db import init_db
from app.dca_bot import run_due_dca_bots
init_db()
print(run_due_dca_bots())
"@
