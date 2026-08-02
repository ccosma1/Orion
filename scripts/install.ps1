# Install Orion — ONE Desktop shortcut only
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$AppName = "Orion"

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Orion Lumen - Clarity before capital" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

try {
  $pyVer = & python --version 2>&1
  Write-Host "[OK] $pyVer" -ForegroundColor Green
} catch {
  Write-Host "[X] Python not found. Install Python 3.11+ from https://www.python.org/downloads/" -ForegroundColor Red
  exit 1
}

$venvPy = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
  Write-Host "[..] Creating virtual environment..." -ForegroundColor Yellow
  python -m venv (Join-Path $Root ".venv")
}
Write-Host "[..] Installing packages..." -ForegroundColor Yellow
& $venvPy -m pip install -q --upgrade pip
& $venvPy -m pip install -q -r (Join-Path $Root "requirements.txt")
Write-Host "[OK] Dependencies ready" -ForegroundColor Green

$envFile = Join-Path $Root ".env"
if (-not (Test-Path $envFile)) {
  Copy-Item (Join-Path $Root ".env.example") $envFile
  Write-Host "[OK] Created .env config" -ForegroundColor Green
}

$env:PYTHONPATH = $Root
& $venvPy -c "from app.db import init_db; init_db(); print('DB ready')"
Write-Host "[OK] Database ready" -ForegroundColor Green

# Prefer orion.ico (fresh name busts Windows icon cache after rebrand)
$iconPath = Join-Path $Root "assets\orion.ico"
$iconFallback = Join-Path $Root "assets\app.ico"
$iconOk = $false
try {
  & $venvPy (Join-Path $Root "scripts\make_icon.py") | Out-Null
  if (Test-Path $iconPath) {
    $iconOk = $true
    Write-Host "[OK] Orion constellation icon created" -ForegroundColor Green
  } elseif (Test-Path $iconFallback) {
    $iconPath = $iconFallback
    $iconOk = $true
    Write-Host "[OK] App icon ready (fallback)" -ForegroundColor Green
  }
} catch {
  Write-Host "[!] Could not generate custom icon; using default." -ForegroundColor Yellow
}

$desktop = [Environment]::GetFolderPath("Desktop")
$startMenu = Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs\$AppName"
New-Item -ItemType Directory -Force -Path $startMenu | Out-Null

$vbs = Join-Path $Root "scripts\start-app.vbs"
$desktopLnk = Join-Path $desktop "$AppName.lnk"
$startLnk = Join-Path $startMenu "$AppName.lnk"

# Remove legacy / extra shortcuts (old name, Stop icons)
$legacy = @(
  (Join-Path $desktop "Grok Crypto Trader.lnk"),
  (Join-Path $desktop "Stop Grok Crypto Trader.lnk"),
  (Join-Path $desktop "Stop Orion.lnk"),
  (Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs\Grok Crypto Trader\Grok Crypto Trader.lnk"),
  (Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs\Grok Crypto Trader\Stop Grok Crypto Trader.lnk"),
  (Join-Path $startMenu "Stop Orion.lnk")
)
foreach ($old in $legacy) {
  if (Test-Path $old) {
    Remove-Item $old -Force -ErrorAction SilentlyContinue
    Write-Host "[OK] Removed old shortcut: $(Split-Path $old -Leaf)" -ForegroundColor Yellow
  }
}

function New-AppShortcut {
  param(
    [string]$Path,
    [string]$Target,
    [string]$Arguments,
    [string]$WorkDir,
    [string]$Description,
    [string]$Icon
  )
  $w = New-Object -ComObject WScript.Shell
  $s = $w.CreateShortcut($Path)
  $s.TargetPath = $Target
  if ($Arguments) { $s.Arguments = $Arguments }
  $s.WorkingDirectory = $WorkDir
  $s.Description = $Description
  $s.WindowStyle = 7
  if ($Icon -and (Test-Path $Icon)) {
    $s.IconLocation = "$Icon,0"
  }
  $s.Save()
}

$iconArg = ""
if ($iconOk) { $iconArg = $iconPath }

# Force-recreate desktop shortcut so Windows does not keep a stale cached icon
if (Test-Path $desktopLnk) {
  Remove-Item $desktopLnk -Force -ErrorAction SilentlyContinue
}
if (Test-Path $startLnk) {
  Remove-Item $startLnk -Force -ErrorAction SilentlyContinue
}

New-AppShortcut -Path $desktopLnk -Target "wscript.exe" -Arguments "`"$vbs`"" -WorkDir $Root `
  -Description "Open Orion Lumen - Clarity before capital" `
  -Icon $iconArg

New-AppShortcut -Path $startLnk -Target "wscript.exe" -Arguments "`"$vbs`"" -WorkDir $Root `
  -Description "Open Orion Lumen - Clarity before capital" `
  -Icon $iconArg

# Nudge Windows to refresh shell icons (no explorer restart)
try {
  $ie4 = Join-Path $env:SystemRoot "System32\ie4uinit.exe"
  if (Test-Path $ie4) { & $ie4 -show | Out-Null }
} catch {}

Write-Host ""
Write-Host "[OK] ONE Desktop shortcut:  $AppName" -ForegroundColor Green
Write-Host "     Icon: $iconArg" -ForegroundColor Gray
Write-Host "     (constellation mark - if icon looks old, press F5 on Desktop)" -ForegroundColor Gray
Write-Host ""
Write-Host "Install complete!" -ForegroundColor Cyan
Write-Host "Double-click  $AppName  on your Desktop." -ForegroundColor White
Write-Host ""

if (-not $env:GCT_SILENT_INSTALL) {
  $wshell = New-Object -ComObject Wscript.Shell
  $ans = $wshell.Popup("Install finished!`n`nOpen Orion Lumen now?", 12, "Orion Lumen", 36)
  if ($ans -eq 6) {
    Start-Process -FilePath "wscript.exe" -ArgumentList "`"$vbs`""
  }
}
