"""Desktop notifications (Windows toast when available)."""

from __future__ import annotations

import subprocess
import sys
from typing import Any


def _powershell_toast(title: str, body: str) -> bool:
    """Best-effort Windows balloon / toast via PowerShell."""
    if sys.platform != "win32":
        return False
    # Escape for single-quoted PowerShell strings
    t = title.replace("'", "''")[:80]
    b = body.replace("'", "''")[:200]
    script = f"""
Add-Type -AssemblyName System.Windows.Forms
$n = New-Object System.Windows.Forms.NotifyIcon
$n.Icon = [System.Drawing.SystemIcons]::Information
$n.BalloonTipTitle = '{t}'
$n.BalloonTipText = '{b}'
$n.Visible = $true
$n.ShowBalloonTip(5000)
Start-Sleep -Milliseconds 600
$n.Dispose()
"""
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    except Exception:
        return False


def notify(title: str, body: str = "", *, level: str = "info") -> dict[str, Any]:
    """Fire OS notification + always log via alerts table when possible."""
    shown = _powershell_toast(title, body or title)
    try:
        from app.alerts import add_alert

        kind = "warn" if level in ("warn", "error", "err") else "info"
        if level == "success":
            kind = "success"
        add_alert(kind, title, body)
    except Exception:
        pass
    return {"ok": True, "desktop": shown, "title": title}
