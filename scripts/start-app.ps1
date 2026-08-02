# Grok Crypto Trader - desktop popup window launcher
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$LogDir = Join-Path $Root "data"
$LogFile = Join-Path $LogDir "app.log"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

function Write-Status([string]$msg) {
  $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $msg"
  Add-Content -Path $LogFile -Value $line -ErrorAction SilentlyContinue
  Write-Host $msg
}

function Ensure-Venv {
  if (-not (Test-Path $VenvPython)) {
    Write-Status "First run: creating Python environment..."
    python -m venv (Join-Path $Root ".venv")
    if (-not (Test-Path $VenvPython)) {
      throw "Python venv failed. Install Python 3.11+ from python.org and re-run INSTALL.bat."
    }
  }
  Write-Status "Checking dependencies..."
  & $VenvPython -m pip install -q -r (Join-Path $Root "requirements.txt")
}

function Ensure-Env {
  $envFile = Join-Path $Root ".env"
  $example = Join-Path $Root ".env.example"
  if (-not (Test-Path $envFile)) {
    if (Test-Path $example) {
      Copy-Item $example $envFile
      Write-Status "Created .env - add XAI_API_KEY later for full Grok."
    }
  }
}

try {
  Ensure-Venv
  Ensure-Env
  $env:PYTHONPATH = $Root
  Write-Status "Opening Grok Crypto Trader desktop window..."
  # Desktop window (pywebview). Stop from inside the app or close the window.
  & $VenvPython -m app.desktop
} catch {
  $err = $_.Exception.Message
  Write-Status "ERROR: $err"
  $nl = [Environment]::NewLine
  $msg = "Could not start Grok Crypto Trader." + $nl + $nl + $err + $nl + $nl + "See: $LogFile"
  try {
    $wshell = New-Object -ComObject Wscript.Shell
    [void]$wshell.Popup($msg, 0, "Grok Crypto Trader", 16)
  } catch {}
  exit 1
}
