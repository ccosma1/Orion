$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv")) {
  python -m venv .venv
}

& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

if (-not (Test-Path ".env")) {
  Copy-Item ".env.example" ".env"
  Write-Host "Created .env from .env.example — add XAI_API_KEY for full Grok strategies." -ForegroundColor Yellow
}

$env:PYTHONPATH = $PSScriptRoot
& .\.venv\Scripts\python.exe -c "from app.db import init_db; init_db(); print('DB ready')"

$port = 8787
if (Test-Path ".env") {
  Get-Content ".env" | ForEach-Object {
    if ($_ -match '^\s*PORT\s*=\s*(\d+)') { $port = [int]$Matches[1] }
  }
}

Write-Host "Starting Grok Crypto Trader on http://127.0.0.1:$port" -ForegroundColor Cyan
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port $port --reload
