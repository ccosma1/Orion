# Stop Grok Crypto Trader server on port 8787
$ErrorActionPreference = "SilentlyContinue"
$Port = 8787
$conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if (-not $conns) {
  Write-Host "Grok Crypto Trader is not running."
  exit 0
}
$pids = $conns | Select-Object -ExpandProperty OwningProcess -Unique
foreach ($procId in $pids) {
  try {
    $p = Get-Process -Id $procId -ErrorAction Stop
    Write-Host "Stopping PID $procId ($($p.ProcessName))..."
    Stop-Process -Id $procId -Force
  } catch {}
}
Write-Host "Stopped."
