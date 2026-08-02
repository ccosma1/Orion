# Build share folder + ZIP under Desktop\projects
# NEVER copies .env, data/, .venv, or secrets.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Desktop = [Environment]::GetFolderPath("Desktop")
$Projects = Join-Path $Desktop "projects"
if (-not (Test-Path $Projects)) { New-Item -ItemType Directory -Force -Path $Projects | Out-Null }
$ShareName = "Orion-SHARE"
$ShareDir = Join-Path $Projects $ShareName
$ZipPath = Join-Path $Projects "Orion-for-friends.zip"

foreach ($old in @("GrokCryptoTrader-SHARE", "GrokCryptoTrader-for-friends.zip")) {
  $p = Join-Path $Projects $old
  if (Test-Path $p) { Remove-Item $p -Recurse -Force -ErrorAction SilentlyContinue }
}

Write-Host "Packaging Orion Lumen share kit..." -ForegroundColor Cyan

if (Test-Path $ShareDir) { Remove-Item $ShareDir -Recurse -Force }
New-Item -ItemType Directory -Path $ShareDir | Out-Null

$skipNames = @(
  ".venv", "venv", "data", ".git", "__pycache__", ".pytest_cache", "node_modules"
)

function Copy-Tree($src, $dst) {
  New-Item -ItemType Directory -Force -Path $dst | Out-Null
  Get-ChildItem $src -Force | ForEach-Object {
    $name = $_.Name
    if ($name -in $skipNames) { return }
    if ($name -eq ".env") { return }
    if ($name -like ".env.*" -and $name -ne ".env.example") { return }
    if ($_.Extension -in @(".pyc", ".db", ".sqlite", ".log")) { return }
    $target = Join-Path $dst $name
    if ($_.PSIsContainer) {
      if ($name.StartsWith(".") -and $name -ne ".github") { return }
      Copy-Tree $_.FullName $target
    } else {
      Copy-Item $_.FullName $target -Force
    }
  }
}

Copy-Tree $Root $ShareDir

# Scrub any leaked secrets
Get-ChildItem $ShareDir -Recurse -Force -ErrorAction SilentlyContinue |
  Where-Object { $_.Name -eq ".env" -or ($_.Name -like ".env.*" -and $_.Name -ne ".env.example") } |
  ForEach-Object {
    Remove-Item $_.FullName -Force
    Write-Host "[scrub] removed $($_.Name)" -ForegroundColor Yellow
  }

@(
  "INSTALL.bat", "START.bat", "README.md", "HOW-TO-USE.txt",
  "requirements.txt", ".env.example", "run.ps1", "run.bat", "LICENSE"
) | ForEach-Object {
  $s = Join-Path $Root $_
  if (Test-Path $s) { Copy-Item $s (Join-Path $ShareDir $_) -Force }
}

$startHere = @"
ORION LUMEN - SHARE PACK
========================
Clarity before capital.

MISSION
  See full wallet truth, Grok ideas, and risk before any capital moves.
  You stay in control.

WHAT THIS IS
  Desktop practice trading desk:
  - Connect Demo / MetaMask / xPortal / exchanges
  - Grok (or free rules) finds ideas
  - YOU approve every trade
  - Multi-chain watch (MultiversX + linked BTC)

SAFETY
  - NEVER paste seed phrases or wallet passwords
  - PAPER mode by default
  - This pack does NOT include .env or API keys

INSTALL (Windows)
  1. Unzip anywhere
  2. Double-click INSTALL.bat (Python 3.11+)
  3. Desktop shortcut: Orion

USE
  1. Open Orion Lumen
  2. Connect Demo
  3. Best ideas -> Start (paper)
  4. Wallet for full value / export
  5. Stop inside the app

OPTIONAL GROK
  console.x.ai -> XAI_API_KEY in Settings or .env
"@
Set-Content -Path (Join-Path $ShareDir "START-HERE.txt") -Value $startHere -Encoding UTF8

if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
Compress-Archive -Path $ShareDir -DestinationPath $ZipPath -Force

$envLeak = Get-ChildItem $ShareDir -Recurse -Force -Filter ".env" -ErrorAction SilentlyContinue
if ($envLeak) {
  Write-Host "ERROR: .env still in share pack" -ForegroundColor Red
  exit 1
}

Write-Host ""
Write-Host "Share folder: $ShareDir" -ForegroundColor Green
Write-Host "WhatsApp ZIP: $ZipPath" -ForegroundColor Green
Write-Host "Verified: no .env / no data DB in pack" -ForegroundColor Gray
Write-Host ""
